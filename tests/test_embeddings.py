from datetime import date
from unittest.mock import MagicMock, patch

import numpy as np
import pytest
from google.api_core.exceptions import BadRequest
from google.cloud import bigquery

from src.embeddings.bigquery import (
    DEFAULT_EMBEDDINGS_MAX_BYTES_BILLED,
    EMBEDDINGS_TABLE_SCHEMA,
    build_pending_contracts_query,
    create_vector_index,
    ensure_embeddings_table,
    get_embeddings_max_bytes_billed,
    upsert_embeddings_batch,
)
from src.embeddings.model import (
    _MODEL_CACHE,
    EMBEDDING_DIMENSION,
    PASSAGE_PREFIX,
    QUERY_PREFIX,
    embed_passages,
    embed_query,
    format_passage,
    format_query,
    get_embedding_model,
)
from src.embeddings.pipeline import run_embeddings_pipeline


def test_format_passage_and_query_apply_e5_prefixes():
    assert format_passage("  Contrato   de   obra  ") == f"{PASSAGE_PREFIX}Contrato de obra"
    assert format_passage(f"{PASSAGE_PREFIX}Ya prefijado") == f"{PASSAGE_PREFIX}Ya prefijado"
    assert format_query("  alimentación   escolar ") == f"{QUERY_PREFIX}alimentación escolar"
    assert format_query(f"{QUERY_PREFIX}vías") == f"{QUERY_PREFIX}vías"


@pytest.mark.parametrize("bad_input", ["", "   \n\t  "])
def test_format_rejects_empty_text(bad_input):
    with pytest.raises(ValueError, match="empty"):
        format_passage(bad_input)
    with pytest.raises(ValueError, match="empty"):
        format_query(bad_input)


def test_embed_passages_batches_prefixes_and_preserves_order():
    mock_model = MagicMock()
    # Second string is shorter, so length-sorting passes it first to model.embed.
    mock_model.embed.return_value = iter(
        [
            np.zeros(EMBEDDING_DIMENSION, dtype=np.float32),
            np.ones(EMBEDDING_DIMENSION, dtype=np.float32),
        ]
    )

    vectors = embed_passages(["Primer contrato largo", "Corto"], model=mock_model, batch_size=16)

    mock_model.embed.assert_called_once_with(
        ["passage: Corto", "passage: Primer contrato largo"],
        batch_size=16,
    )
    assert len(vectors) == 2
    assert len(vectors[0]) == EMBEDDING_DIMENSION
    assert isinstance(vectors[0], list)
    assert isinstance(vectors[0][0], float)
    assert vectors[0][0] == 1.0
    assert vectors[1][0] == 0.0


def test_embed_passages_empty_input_skips_model():
    mock_model = MagicMock()
    assert embed_passages([], model=mock_model) == []
    mock_model.embed.assert_not_called()


def test_embed_query_prefixes_and_returns_384_floats():
    mock_model = MagicMock()
    mock_model.embed.return_value = iter([np.full(EMBEDDING_DIMENSION, 0.25, dtype=np.float32)])

    vec = embed_query("dotación hospitalaria", model=mock_model)

    mock_model.embed.assert_called_once_with(["query: dotación hospitalaria"], batch_size=1)
    assert len(vec) == EMBEDDING_DIMENSION
    assert all(isinstance(v, float) for v in vec)


def test_embed_rejects_wrong_dimension():
    mock_model = MagicMock()
    mock_model.embed.return_value = iter([np.ones(128, dtype=np.float32)])

    with pytest.raises(ValueError, match="384-dim"):
        embed_query("texto", model=mock_model)


def test_ensure_embeddings_table_creates_partitioned_clustered_table():
    mock_client = MagicMock()
    mock_client.project = "lupacop-data"

    ensure_embeddings_table(mock_client, dataset_id="gold", table_name="contract_embeddings", location="us-central1")

    mock_client.create_dataset.assert_called_once()
    mock_client.create_table.assert_called_once()
    table_arg = mock_client.create_table.call_args.args[0]
    assert isinstance(table_arg, bigquery.Table)
    assert table_arg.project == "lupacop-data"
    assert table_arg.dataset_id == "gold"
    assert table_arg.table_id == "contract_embeddings"
    assert table_arg.schema == EMBEDDINGS_TABLE_SCHEMA
    assert table_arg.time_partitioning.type_ == bigquery.TimePartitioningType.MONTH
    assert table_arg.time_partitioning.field == "signing_date"
    assert table_arg.clustering_fields == ["department"]


def test_build_pending_contracts_query_includes_anti_join_and_filters():
    sql = build_pending_contracts_query(
        project_id="lupacop-data",
        since_year=2026,
        limit=500,
    )
    assert "`lupacop-data.gold.contracts` AS c" in sql
    assert "LEFT JOIN `lupacop-data.gold.contract_embeddings` AS e" in sql
    assert "e.record_id IS NULL OR c.ingested_at > e.embedded_at" in sql
    assert "c.search_text IS NOT NULL" in sql
    assert "c.signing_year >= 2026" in sql
    assert "LIMIT 500" in sql


def test_upsert_embeddings_batch_loads_staging_merges_and_cleans_up():
    mock_client = MagicMock()
    load_job = MagicMock()
    query_job = MagicMock()
    mock_client.load_table_from_json.return_value = load_job
    mock_client.query.return_value = query_job

    rows = [
        {
            "record_id": "CO1.PCCNTR.1",
            "embedding": [0.1] * EMBEDDING_DIMENSION,
            "embedding_model": "intfloat/multilingual-e5-small",
            "embedded_at": "2026-12-07T20:00:00+00:00",
            "signing_date": "2026-06-01",
            "department": "ANTIOQUIA",
        }
    ]
    count = upsert_embeddings_batch(mock_client, rows, project_id="lupacop-data")

    assert count == 1
    mock_client.create_table.assert_called_once()
    mock_client.load_table_from_json.assert_called_once()
    merge_sql = mock_client.query.call_args.args[0]
    assert "MERGE `lupacop-data.gold.contract_embeddings` AS target" in merge_sql
    assert "ON target.record_id = source.record_id" in merge_sql
    mock_client.delete_table.assert_called_once()
    assert mock_client.delete_table.call_args.kwargs == {"not_found_ok": True}


def test_create_vector_index_falls_back_if_storing_rejected():
    mock_client = MagicMock()
    status_job = MagicMock()
    status_job.result.return_value = [{"index_name": "idx_contract_embeddings_ivf", "index_status": "ACTIVE"}]
    plain_job = MagicMock()

    mock_client.query.side_effect = [
        BadRequest("STORING not supported"),
        plain_job,
        status_job,
    ]

    result = create_vector_index(mock_client, project_id="lupacop-data")

    assert result["used_storing"] is False
    assert result["indexes"] == [{"index_name": "idx_contract_embeddings_ivf", "index_status": "ACTIVE"}]
    assert mock_client.query.call_count == 3


def test_run_embeddings_pipeline_skips_when_no_pending_rows():
    mock_client = MagicMock()
    mock_client.project = "lupacop-data"
    query_job = MagicMock()
    query_job.result.return_value = iter([])
    mock_client.query.return_value = query_job

    with (
        patch("src.embeddings.pipeline.get_bq_client", return_value=mock_client),
        patch("src.embeddings.pipeline.get_embedding_model") as mock_get_model,
    ):
        summary = run_embeddings_pipeline(since_year=2026, limit=100)

    assert summary["rows_embedded"] == 0
    mock_get_model.assert_not_called()
    mock_client.load_table_from_json.assert_not_called()


def test_run_embeddings_pipeline_chunks_and_upserts():
    mock_client = MagicMock()
    mock_client.project = "lupacop-data"
    pending_rows = [
        {
            "record_id": "R1",
            "search_text": "Contrato uno",
            "signing_date": date(2026, 5, 10),
            "department": "ANTIOQUIA",
        },
        {
            "record_id": "R2",
            "search_text": "Contrato dos",
            "signing_date": date(2026, 5, 11),
            "department": "VALLE DEL CAUCA",
        },
    ]
    pending_job = MagicMock()
    pending_job.result.return_value = iter(pending_rows)
    merge_job = MagicMock()
    mock_client.query.side_effect = [pending_job, merge_job]
    mock_client.load_table_from_json.return_value = MagicMock()

    mock_model = MagicMock()
    mock_model.embed.return_value = iter(
        [
            np.ones(EMBEDDING_DIMENSION, dtype=np.float32),
            np.ones(EMBEDDING_DIMENSION, dtype=np.float32) * 0.5,
        ]
    )

    with (
        patch("src.embeddings.pipeline.get_bq_client", return_value=mock_client),
        patch("src.embeddings.pipeline.get_embedding_model", return_value=mock_model),
    ):
        summary = run_embeddings_pipeline(since_year=2026, bq_chunk_size=10, batch_size=2)

    assert summary["rows_embedded"] == 2
    loaded_rows = mock_client.load_table_from_json.call_args.args[0]
    assert len(loaded_rows) == 2
    assert loaded_rows[0]["record_id"] == "R1"
    assert loaded_rows[0]["signing_date"] == "2026-05-10"
    assert len(loaded_rows[0]["embedding"]) == EMBEDDING_DIMENSION


def test_get_embedding_model_ignores_empty_cache_env(monkeypatch):
    monkeypatch.setenv("FASTEMBED_CACHE_PATH", "")
    _MODEL_CACHE.clear()
    with patch("src.embeddings.model.TextEmbedding") as mock_cls:
        get_embedding_model(model_name="BAAI/bge-small-en-v1.5")
    mock_cls.assert_called_once_with(model_name="BAAI/bge-small-en-v1.5", cache_dir=None)
    _MODEL_CACHE.clear()


def test_embeddings_max_bytes_billed_defaults_env_and_validation(monkeypatch):
    monkeypatch.delenv("EMBEDDINGS_MAX_BYTES_BILLED", raising=False)
    assert get_embeddings_max_bytes_billed() == DEFAULT_EMBEDDINGS_MAX_BYTES_BILLED

    monkeypatch.setenv("EMBEDDINGS_MAX_BYTES_BILLED", "1073741824")
    assert get_embeddings_max_bytes_billed() == 1073741824
    assert get_embeddings_max_bytes_billed(2048) == 2048

    with pytest.raises(ValueError, match="positive"):
        get_embeddings_max_bytes_billed(0)

    monkeypatch.setenv("EMBEDDINGS_MAX_BYTES_BILLED", "-5")
    with pytest.raises(ValueError, match="positive"):
        get_embeddings_max_bytes_billed()


def test_embeddings_queries_enforce_maximum_bytes_billed():
    mock_client = MagicMock()
    mock_client.project = "lupacop-data"
    pending_job = MagicMock()
    pending_job.result.return_value = iter(
        [
            {
                "record_id": "R1",
                "search_text": "Contrato uno",
                "signing_date": date(2026, 5, 10),
                "department": "ANTIOQUIA",
            }
        ]
    )
    merge_job = MagicMock()
    mock_client.query.side_effect = [pending_job, merge_job]
    mock_client.load_table_from_json.return_value = MagicMock()

    mock_model = MagicMock()
    mock_model.embed.return_value = iter([np.ones(EMBEDDING_DIMENSION, dtype=np.float32)])

    with (
        patch("src.embeddings.pipeline.get_bq_client", return_value=mock_client),
        patch("src.embeddings.pipeline.get_embedding_model", return_value=mock_model),
    ):
        run_embeddings_pipeline(max_bytes_billed=4_294_967_296)

    assert mock_client.query.call_count == 2
    for call in mock_client.query.call_args_list:
        job_config = call.kwargs["job_config"]
        assert isinstance(job_config, bigquery.QueryJobConfig)
        assert job_config.maximum_bytes_billed == 4_294_967_296
