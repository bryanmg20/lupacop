from datetime import date
from unittest.mock import MagicMock, patch

import numpy as np
import pytest
from google.api_core.exceptions import BadRequest
from google.cloud import bigquery

from src.embeddings.bigquery import (
    DEFAULT_EMBEDDINGS_MAX_BYTES_BILLED,
    EMBEDDINGS_TABLE_SCHEMA,
    append_embeddings_batch,
    build_contracts_by_ids_query,
    build_pending_contracts_query,
    build_pending_ids_query,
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
    assert "e.record_id IS NULL" in sql
    assert "c.ingested_at > e.embedded_at" not in sql
    assert "c.search_text IS NOT NULL" in sql
    assert "c.signing_year >= 2026" in sql
    assert "LIMIT 500" in sql


def test_build_pending_ids_query_skips_search_text_and_supports_include_updated():
    sql_default = build_pending_ids_query(
        project_id="lupacop-data",
        since_year=2026,
        limit=5000,
    )
    assert "c.record_id" in sql_default
    assert "c.signing_date" in sql_default
    assert "search_text" not in sql_default
    assert "e.record_id IS NULL" in sql_default
    assert "ingested_at" not in sql_default
    assert "c.signing_year >= 2026" in sql_default
    assert "LIMIT 5000" in sql_default

    sql_updated = build_pending_ids_query(
        project_id="lupacop-data",
        include_updated=True,
    )
    assert "e.record_id IS NULL OR c.ingested_at > e.embedded_at" in sql_updated


def test_build_contracts_by_ids_query_prunes_monthly_partitions_and_nulls():
    sql = build_contracts_by_ids_query(
        project_id="lupacop-data",
        signing_dates=[date(2026, 12, 10), "2026-12-01", None],
    )
    assert "record_id IN UNNEST(@record_ids)" in sql
    assert "search_text IS NOT NULL" in sql
    assert "signing_date >= DATE '2026-12-01' AND signing_date < DATE '2027-01-01'" in sql
    assert "signing_date IS NULL" in sql


def test_append_embeddings_batch_loads_directly_with_write_append():
    mock_client = MagicMock()
    load_job = MagicMock()
    mock_client.load_table_from_json.return_value = load_job

    rows = [
        {
            "record_id": "CO1.PCCNTR.1",
            "embedding": [0.1] * EMBEDDING_DIMENSION,
            "embedding_model": "intfloat/multilingual-e5-small",
            "embedded_at": "2026-12-11T10:00:00+00:00",
            "signing_date": "2026-12-10",
            "department": "ANTIOQUIA",
        }
    ]
    count = append_embeddings_batch(mock_client, rows, project_id="lupacop-data")

    assert count == 1
    mock_client.query.assert_not_called()
    mock_client.create_table.assert_not_called()
    mock_client.load_table_from_json.assert_called_once()
    assert mock_client.load_table_from_json.call_args.args[1] == "lupacop-data.gold.contract_embeddings"
    job_config = mock_client.load_table_from_json.call_args.kwargs["job_config"]
    assert job_config.write_disposition == bigquery.WriteDisposition.WRITE_APPEND


def test_upsert_embeddings_batch_loads_staging_merges_with_partition_pruning_and_cleans_up():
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
    assert "target.record_id = source.record_id" in merge_sql
    assert "target.signing_date >= DATE '2026-06-01' AND target.signing_date < DATE '2026-07-01'" in merge_sql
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
    id_job = MagicMock()
    id_job.result.return_value = []
    mock_client.query.return_value = id_job

    with (
        patch("src.embeddings.pipeline.get_bq_client", return_value=mock_client),
        patch("src.embeddings.pipeline.get_embedding_model") as mock_get_model,
    ):
        summary = run_embeddings_pipeline(since_year=2026, limit=100)

    assert summary["rows_embedded"] == 0
    assert mock_client.query.call_count == 1
    mock_get_model.assert_not_called()
    mock_client.load_table_from_json.assert_not_called()


def test_run_embeddings_pipeline_uses_two_step_lookup_and_write_append_by_default():
    mock_client = MagicMock()
    mock_client.project = "lupacop-data"
    pending_ids = [
        {"record_id": "R1", "signing_date": date(2026, 5, 10)},
        {"record_id": "R2", "signing_date": date(2026, 5, 11)},
    ]
    detail_rows = [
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
    id_job = MagicMock()
    id_job.result.return_value = pending_ids
    details_job = MagicMock()
    details_job.result.return_value = detail_rows
    mock_client.query.side_effect = [id_job, details_job]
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
    # Only step-1 ID query and step-2 details query (no MERGE query!).
    assert mock_client.query.call_count == 2
    loaded_rows, target_table = mock_client.load_table_from_json.call_args.args
    assert target_table == "lupacop-data.gold.contract_embeddings"
    assert len(loaded_rows) == 2
    assert loaded_rows[0]["record_id"] == "R1"
    assert loaded_rows[0]["signing_date"] == "2026-05-10"
    assert len(loaded_rows[0]["embedding"]) == EMBEDDING_DIMENSION
    assert (
        mock_client.load_table_from_json.call_args.kwargs["job_config"].write_disposition
        == bigquery.WriteDisposition.WRITE_APPEND
    )


def test_run_embeddings_pipeline_include_updated_uses_merge_and_enforces_bytes_billed():
    mock_client = MagicMock()
    mock_client.project = "lupacop-data"
    id_job = MagicMock()
    id_job.result.return_value = [{"record_id": "R1", "signing_date": date(2026, 5, 10)}]
    details_job = MagicMock()
    details_job.result.return_value = [
        {
            "record_id": "R1",
            "search_text": "Contrato uno",
            "signing_date": date(2026, 5, 10),
            "department": "ANTIOQUIA",
        }
    ]
    merge_job = MagicMock()
    mock_client.query.side_effect = [id_job, details_job, merge_job]
    mock_client.load_table_from_json.return_value = MagicMock()

    mock_model = MagicMock()
    mock_model.embed.return_value = iter([np.ones(EMBEDDING_DIMENSION, dtype=np.float32)])

    with (
        patch("src.embeddings.pipeline.get_bq_client", return_value=mock_client),
        patch("src.embeddings.pipeline.get_embedding_model", return_value=mock_model),
    ):
        summary = run_embeddings_pipeline(max_bytes_billed=4_294_967_296, include_updated=True)

    assert summary["rows_embedded"] == 1
    assert mock_client.query.call_count == 3
    for call in mock_client.query.call_args_list:
        job_config = call.kwargs["job_config"]
        assert isinstance(job_config, bigquery.QueryJobConfig)
        assert job_config.maximum_bytes_billed == 4_294_967_296
    assert "MERGE `lupacop-data.gold.contract_embeddings` AS target" in mock_client.query.call_args_list[2].args[0]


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
