import json
from datetime import date
from unittest.mock import MagicMock, patch

import pytest
from google.api_core.exceptions import NotFound

from src.raw.state import (
    checkpoint_blob_path,
    clear_checkpoint,
    get_gcs_client,
    get_incremental_watermarks,
    load_checkpoint,
    save_checkpoint,
)


def test_get_gcs_client_uses_env_project(monkeypatch):
    monkeypatch.setenv("GCP_PROJECT_ID", "lupacop-data")
    with patch("src.raw.state.storage.Client") as mock_client_cls:
        get_gcs_client()
        mock_client_cls.assert_called_once_with(project="lupacop-data")


def test_get_gcs_client_raises_without_project(monkeypatch):
    monkeypatch.delenv("GCP_PROJECT_ID", raising=False)
    with pytest.raises(ValueError, match="GCP_PROJECT_ID"):
        get_gcs_client()


def test_checkpoint_blob_path():
    assert checkpoint_blob_path("contracts") == "checkpoints/contracts.json"


def test_checkpoint_blob_path_rejects_invalid_source():
    with pytest.raises(ValueError, match="Invalid source"):
        checkpoint_blob_path("../evil")


def test_load_checkpoint_returns_last_row_id():
    mock_client = MagicMock()
    mock_blob = mock_client.bucket.return_value.blob.return_value
    mock_blob.download_as_text.return_value = json.dumps(
        {"last_row_id": "row-abc", "updated_at": "2026-12-06T00:00:00Z"}
    )

    result = load_checkpoint(mock_client, "contracts", bucket_name="test-bucket")

    assert result == "row-abc"
    mock_client.bucket.assert_called_once_with("test-bucket")
    mock_client.bucket.return_value.blob.assert_called_once_with("checkpoints/contracts.json")


def test_load_checkpoint_returns_none_when_missing():
    mock_client = MagicMock()
    mock_blob = mock_client.bucket.return_value.blob.return_value
    mock_blob.download_as_text.side_effect = NotFound("not found")

    assert load_checkpoint(mock_client, "contracts", bucket_name="test-bucket") is None


def test_load_checkpoint_returns_none_when_corrupted():
    mock_client = MagicMock()
    mock_blob = mock_client.bucket.return_value.blob.return_value
    mock_blob.download_as_text.return_value = "{not valid json"

    assert load_checkpoint(mock_client, "contracts", bucket_name="test-bucket") is None


def test_save_checkpoint_uploads_json():
    mock_client = MagicMock()
    mock_blob = mock_client.bucket.return_value.blob.return_value

    save_checkpoint(mock_client, "contracts", "row-999", bucket_name="test-bucket")

    mock_blob.upload_from_string.assert_called_once()
    uploaded_str = mock_blob.upload_from_string.call_args.args[0]
    parsed = json.loads(uploaded_str)
    assert parsed["last_row_id"] == "row-999"
    assert "updated_at" in parsed
    assert mock_blob.upload_from_string.call_args.kwargs == {"content_type": "application/json"}


def test_save_checkpoint_raises_without_bucket(monkeypatch):
    monkeypatch.delenv("GCS_BUCKET", raising=False)
    mock_client = MagicMock()
    with pytest.raises(ValueError, match="GCS_BUCKET"):
        save_checkpoint(mock_client, "contracts", "row-1")


def test_clear_checkpoint_handles_missing_blob():
    mock_client = MagicMock()
    mock_blob = mock_client.bucket.return_value.blob.return_value
    mock_blob.delete.side_effect = NotFound("not found")

    clear_checkpoint(mock_client, "contracts", bucket_name="test-bucket")
    mock_blob.delete.assert_called_once()


def test_get_incremental_watermarks_applies_lookback():
    mock_client = MagicMock()
    mock_client.project = "lupacop-data"
    mock_client.query.return_value.result.return_value = [
        {"max_update_date": date(2026, 12, 6), "max_signing_date": date(2026, 12, 1)}
    ]

    since_update, since_signing = get_incremental_watermarks(mock_client, "contracts", dataset_id="raw")

    assert since_update == date(2026, 12, 3)
    assert since_signing == date(2026, 11, 28)
    query_sql = mock_client.query.call_args.args[0]
    assert "`lupacop-data.raw.contracts`" in query_sql
    assert "$.ultima_actualizacion" in query_sql
    assert "$.fecha_de_firma" in query_sql


def test_get_incremental_watermarks_raises_on_empty_table():
    mock_client = MagicMock()
    mock_client.project = "lupacop-data"
    mock_client.query.return_value.result.return_value = [{"max_update_date": None, "max_signing_date": None}]

    with pytest.raises(ValueError, match="--mode initial"):
        get_incremental_watermarks(mock_client, "contracts", dataset_id="raw")


def test_get_incremental_watermarks_rejects_bad_identifier():
    mock_client = MagicMock()
    mock_client.project = "lupacop-data"
    with pytest.raises(ValueError, match="Invalid table_name"):
        get_incremental_watermarks(mock_client, "contracts; DROP TABLE x")
