from unittest.mock import MagicMock, patch

import pytest
from google.cloud import bigquery

from src.raw.bigquery import (
    RAW_TABLE_SCHEMA,
    ensure_raw_dataset,
    ensure_raw_table,
    get_bq_client,
    setup_raw_contracts,
)


def test_get_bq_client_uses_env_project(monkeypatch):
    monkeypatch.setenv("GCP_PROJECT_ID", "lupacop-data")
    with patch("src.raw.bigquery.bigquery.Client") as mock_client_cls:
        get_bq_client()
        mock_client_cls.assert_called_once_with(project="lupacop-data")


def test_get_bq_client_raises_without_project(monkeypatch):
    monkeypatch.delenv("GCP_PROJECT_ID", raising=False)
    with pytest.raises(ValueError, match="GCP_PROJECT_ID"):
        get_bq_client()


def test_ensure_raw_dataset_creates_in_region():
    mock_client = MagicMock()
    mock_client.project = "lupacop-data"

    ensure_raw_dataset(mock_client, dataset_id="raw", location="us-central1")

    mock_client.create_dataset.assert_called_once()
    dataset_arg = mock_client.create_dataset.call_args.args[0]
    assert isinstance(dataset_arg, bigquery.Dataset)
    assert dataset_arg.project == "lupacop-data"
    assert dataset_arg.dataset_id == "raw"
    assert dataset_arg.location == "us-central1"
    assert mock_client.create_dataset.call_args.kwargs == {"exists_ok": True}


@pytest.mark.parametrize("source_name", ["contracts", "processes", "amendments"])
def test_ensure_raw_table_is_source_agnostic_and_partitioned(source_name):
    mock_client = MagicMock()
    mock_client.project = "lupacop-data"

    ensure_raw_table(mock_client, table_name=source_name, dataset_id="raw", location="us-central1")

    mock_client.create_dataset.assert_called_once()
    mock_client.create_table.assert_called_once()

    table_arg = mock_client.create_table.call_args.args[0]
    assert isinstance(table_arg, bigquery.Table)
    assert table_arg.project == "lupacop-data"
    assert table_arg.dataset_id == "raw"
    assert table_arg.table_id == source_name
    assert table_arg.schema == RAW_TABLE_SCHEMA
    assert table_arg.time_partitioning.type_ == bigquery.TimePartitioningType.DAY
    assert table_arg.time_partitioning.field == "ingested_at"
    assert table_arg.clustering_fields == ["record_id"]
    assert mock_client.create_table.call_args.kwargs == {"exists_ok": True}


def test_raw_table_schema_columns():
    cols = {field.name: (field.field_type, field.mode) for field in RAW_TABLE_SCHEMA}
    assert cols == {
        "payload": ("JSON", "REQUIRED"),
        "record_id": ("STRING", "REQUIRED"),
        "socrata_id": ("STRING", "REQUIRED"),
        "content_hash": ("STRING", "REQUIRED"),
        "ingested_at": ("TIMESTAMP", "REQUIRED"),
        "run_id": ("STRING", "REQUIRED"),
    }


def test_setup_raw_contracts_wires_client_and_table():
    mock_client = MagicMock()
    mock_client.project = "lupacop-data"
    with patch("src.raw.bigquery.bigquery.Client", return_value=mock_client):
        setup_raw_contracts(project_id="lupacop-data", dataset_id="raw", location="us-central1")

    table_arg = mock_client.create_table.call_args.args[0]
    assert table_arg.table_id == "contracts"
