from unittest.mock import MagicMock

import pytest
from google.cloud import bigquery

from src.extract import ExtractionError
from src.raw.runs import (
    INGESTION_RUNS_SCHEMA,
    IngestionRunTracker,
    ensure_ingestion_runs_table,
)


def test_ingestion_runs_schema_columns():
    cols = {field.name: (field.field_type, field.mode) for field in INGESTION_RUNS_SCHEMA}
    assert cols == {
        "run_id": ("STRING", "REQUIRED"),
        "source": ("STRING", "REQUIRED"),
        "mode": ("STRING", "REQUIRED"),
        "started_at": ("TIMESTAMP", "REQUIRED"),
        "finished_at": ("TIMESTAMP", "NULLABLE"),
        "status": ("STRING", "REQUIRED"),
        "error": ("STRING", "NULLABLE"),
        "rows_fetched": ("INT64", "REQUIRED"),
        "rows_loaded": ("INT64", "REQUIRED"),
    }


def test_ensure_ingestion_runs_table_creates_partitioned_table():
    mock_client = MagicMock()
    mock_client.project = "lupacop-data"

    ensure_ingestion_runs_table(mock_client, dataset_id="raw", location="us-central1")

    mock_client.create_dataset.assert_called_once()
    mock_client.create_table.assert_called_once()

    table_arg = mock_client.create_table.call_args.args[0]
    assert isinstance(table_arg, bigquery.Table)
    assert table_arg.project == "lupacop-data"
    assert table_arg.dataset_id == "raw"
    assert table_arg.table_id == "ingestion_runs"
    assert table_arg.schema == INGESTION_RUNS_SCHEMA
    assert table_arg.time_partitioning.type_ == bigquery.TimePartitioningType.DAY
    assert table_arg.time_partitioning.field == "started_at"
    assert table_arg.clustering_fields == ["source", "status"]
    assert mock_client.create_table.call_args.kwargs == {"exists_ok": True}


def test_tracker_rejects_invalid_mode():
    mock_client = MagicMock()
    with pytest.raises(ValueError, match="Invalid mode"):
        IngestionRunTracker(mock_client, source="contracts", mode="full")


def test_tracker_records_succeeded_run():
    mock_client = MagicMock()
    mock_client.project = "lupacop-data"

    with IngestionRunTracker(mock_client, source="contracts", mode="initial", run_id="run-123") as run:
        run.add_counts(fetched=5000, loaded=5000)
        run.add_counts(fetched=120, loaded=120)

    mock_client.load_table_from_json.assert_called_once()
    rows, table_id = mock_client.load_table_from_json.call_args.args
    assert table_id == "lupacop-data.raw.ingestion_runs"
    assert len(rows) == 1
    row = rows[0]
    assert row["run_id"] == "run-123"
    assert row["source"] == "contracts"
    assert row["mode"] == "initial"
    assert row["status"] == "succeeded"
    assert row["error"] is None
    assert row["rows_fetched"] == 5120
    assert row["rows_loaded"] == 5120
    assert row["started_at"] is not None
    assert row["finished_at"] is not None
    mock_client.load_table_from_json.return_value.result.assert_called_once()


def test_tracker_records_failed_run_on_extraction_error():
    mock_client = MagicMock()
    mock_client.project = "lupacop-data"

    with pytest.raises(ExtractionError, match="HTTP 503"):
        with IngestionRunTracker(mock_client, source="contracts", mode="incremental", run_id="run-456") as run:
            run.add_counts(fetched=500, loaded=0)
            raise ExtractionError("HTTP 503 from SECOP II API")

    mock_client.load_table_from_json.assert_called_once()
    rows, table_id = mock_client.load_table_from_json.call_args.args
    assert table_id == "lupacop-data.raw.ingestion_runs"
    row = rows[0]
    assert row["run_id"] == "run-456"
    assert row["status"] == "failed"
    assert "ExtractionError: HTTP 503" in row["error"]
    assert row["rows_fetched"] == 500
    assert row["rows_loaded"] == 0
    assert row["finished_at"] is not None
