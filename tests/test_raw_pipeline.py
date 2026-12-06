from datetime import date, datetime, timezone
from unittest.mock import MagicMock, patch

import pytest

from src.extract import ExtractionError
from src.raw.loader import build_raw_rows, compute_content_hash, load_raw_page
from src.raw.pipeline import run_raw_ingestion
from src.raw.sources import get_source


def test_compute_content_hash_is_deterministic_and_sensitive():
    row_a = {":id": "1", "id_contrato": "CO1.PCCNTR.1", "valor_del_contrato": "1000"}
    row_b = {"valor_del_contrato": "1000", ":id": "1", "id_contrato": "CO1.PCCNTR.1"}
    row_changed = {":id": "1", "id_contrato": "CO1.PCCNTR.1", "valor_del_contrato": "2000"}

    assert compute_content_hash(row_a) == compute_content_hash(row_b)
    assert compute_content_hash(row_a) != compute_content_hash(row_changed)


def test_build_raw_rows_keeps_all_columns_and_falls_back_on_missing_key():
    ts = datetime(2026, 12, 6, 12, 0, 0, tzinfo=timezone.utc)
    records = [
        {":id": "row-1", "id_contrato": "C-1", "objeto_del_contrato": "Servicios de nube"},
        {":id": "row-2", "objeto_del_contrato": "Sin id_contrato"},
    ]

    rows = build_raw_rows(records, record_id_col="id_contrato", run_id="run-1", ingested_at=ts)

    assert len(rows) == 2
    assert rows[0]["record_id"] == "C-1"
    assert rows[0]["socrata_id"] == "row-1"
    assert rows[0]["payload"]["objeto_del_contrato"] == "Servicios de nube"
    assert rows[0]["ingested_at"] == "2026-12-06T12:00:00+00:00"
    assert rows[0]["run_id"] == "run-1"
    # Fallback to socrata_id when record_id_col is absent
    assert rows[1]["record_id"] == "row-2"


def test_load_raw_page_skips_empty_and_appends_non_empty():
    mock_bq = MagicMock()
    mock_bq.project = "lupacop-data"

    assert load_raw_page(mock_bq, "contracts", [], dataset_id="raw") == 0
    mock_bq.load_table_from_json.assert_not_called()

    sample_rows = [{"record_id": "C-1"}]
    count = load_raw_page(mock_bq, "contracts", sample_rows, dataset_id="raw")
    assert count == 1
    mock_bq.load_table_from_json.assert_called_once()
    assert mock_bq.load_table_from_json.call_args.args[1] == "lupacop-data.raw.contracts"


def test_get_source_unknown_raises():
    with pytest.raises(ValueError, match="Unknown source"):
        get_source("nonexistent")


def test_run_raw_ingestion_initial_resumes_loads_and_clears_checkpoint(monkeypatch):
    monkeypatch.setenv("API_SECOPII", "https://example.test/resource/contracts.json")
    mock_bq = MagicMock()
    mock_bq.project = "lupacop-data"
    mock_gcs = MagicMock()

    page_1 = [
        {":id": "row-10", "id_contrato": "C-10", "descripcion_del_proceso": "Software"},
        {":id": "row-11", "id_contrato": "C-11", "descripcion_del_proceso": "Consultoria"},
    ]

    with (
        patch("src.raw.pipeline.load_checkpoint", return_value="row-09") as mock_load_cp,
        patch("src.raw.pipeline.save_checkpoint") as mock_save_cp,
        patch("src.raw.pipeline.clear_checkpoint") as mock_clear_cp,
        patch("src.raw.pipeline.extract_page", side_effect=[page_1, []]) as mock_extract,
    ):
        summary = run_raw_ingestion(
            source_name="contracts",
            mode="initial",
            page_size=2,
            bq_client=mock_bq,
            gcs_client=mock_gcs,
            dataset_id="raw",
            bucket_name="test-bucket",
        )

    assert summary["pages"] == 1
    assert summary["rows_fetched"] == 2
    assert summary["rows_loaded"] == 2
    assert summary["last_row_id"] == "row-11"
    mock_load_cp.assert_called_once_with(mock_gcs, "contracts", bucket_name="test-bucket")
    mock_save_cp.assert_called_once_with(mock_gcs, "contracts", "row-11", bucket_name="test-bucket")
    mock_clear_cp.assert_called_once_with(mock_gcs, "contracts", bucket_name="test-bucket")
    assert ":id > 'row-09'" in mock_extract.call_args_list[0].kwargs["where_clause"]
    assert ":id > 'row-11'" in mock_extract.call_args_list[1].kwargs["where_clause"]


def test_run_raw_ingestion_respects_max_pages_without_clearing_checkpoint(monkeypatch):
    monkeypatch.setenv("API_SECOPII", "https://example.test/resource/contracts.json")
    mock_bq = MagicMock()
    mock_bq.project = "lupacop-data"
    mock_gcs = MagicMock()

    page_1 = [{":id": "row-1", "id_contrato": "C-1"}]

    with (
        patch("src.raw.pipeline.load_checkpoint", return_value=None),
        patch("src.raw.pipeline.save_checkpoint") as mock_save_cp,
        patch("src.raw.pipeline.clear_checkpoint") as mock_clear_cp,
        patch("src.raw.pipeline.extract_page", return_value=page_1) as mock_extract,
    ):
        summary = run_raw_ingestion(
            source_name="contracts",
            mode="initial",
            page_size=1,
            max_pages=1,
            bq_client=mock_bq,
            gcs_client=mock_gcs,
            dataset_id="raw",
            bucket_name="test-bucket",
        )

    assert summary["pages"] == 1
    assert mock_extract.call_count == 1
    mock_save_cp.assert_called_once_with(mock_gcs, "contracts", "row-1", bucket_name="test-bucket")
    mock_clear_cp.assert_not_called()


def test_run_raw_ingestion_incremental_computes_watermarks_once(monkeypatch):
    monkeypatch.setenv("API_SECOPII", "https://example.test/resource/contracts.json")
    mock_bq = MagicMock()
    mock_bq.project = "lupacop-data"

    page_1 = [{":id": "row-50", "id_contrato": "C-50"}]

    with (
        patch(
            "src.raw.pipeline.get_incremental_watermarks",
            return_value=(date(2026, 12, 1), date(2026, 11, 28)),
        ) as mock_wm,
        patch("src.raw.pipeline.extract_page", side_effect=[page_1, []]) as mock_extract,
    ):
        summary = run_raw_ingestion(
            source_name="contracts",
            mode="incremental",
            bq_client=mock_bq,
            dataset_id="raw",
        )

    assert summary["rows_loaded"] == 1
    mock_wm.assert_called_once()
    assert "2026-12-01" in mock_extract.call_args_list[0].kwargs["where_clause"]
    assert "2026-11-28" in mock_extract.call_args_list[0].kwargs["where_clause"]


def test_run_raw_ingestion_records_failed_run_without_saving_checkpoint(monkeypatch):
    monkeypatch.setenv("API_SECOPII", "https://example.test/resource/contracts.json")
    mock_bq = MagicMock()
    mock_bq.project = "lupacop-data"
    mock_gcs = MagicMock()

    with (
        patch("src.raw.pipeline.load_checkpoint", return_value=None),
        patch("src.raw.pipeline.save_checkpoint") as mock_save_cp,
        patch("src.raw.pipeline.extract_page", side_effect=ExtractionError("HTTP 503")),
    ):
        with pytest.raises(ExtractionError, match="HTTP 503"):
            run_raw_ingestion(
                source_name="contracts",
                mode="initial",
                bq_client=mock_bq,
                gcs_client=mock_gcs,
                dataset_id="raw",
                bucket_name="test-bucket",
            )

    mock_save_cp.assert_not_called()
    # Final load_table_from_json call is the failed ingestion_runs audit row
    rows, table_id = mock_bq.load_table_from_json.call_args.args
    assert table_id == "lupacop-data.raw.ingestion_runs"
    assert rows[0]["status"] == "failed"
    assert "ExtractionError: HTTP 503" in rows[0]["error"]
