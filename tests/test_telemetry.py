"""Unit tests for anonymous query telemetry and returning-visitor hashing."""

from __future__ import annotations

from datetime import datetime, timezone
from unittest.mock import MagicMock

from google.cloud import bigquery

from api.config import Settings
from api.telemetry import (
    QUERY_LOGS_SCHEMA,
    BigQueryQueryLogSink,
    InMemoryQueryLogSink,
    NoOpQueryLogSink,
    QueryLogEvent,
    QueryLogSink,
    build_query_log_sink,
    generate_query_id,
    hash_visitor_id,
    record_event_safely,
    utc_now_iso,
)


def _sample_event(**overrides) -> QueryLogEvent:
    defaults = {
        "query_id": generate_query_id(),
        "visitor_id_hash": hash_visitor_id("visitor-123", salt="secret-salt"),
        "question": "¿Top departamentos 2026?",
        "route": "sql",
        "row_count": 5,
        "cached": False,
        "latency_ms": 140,
        "status": "ok",
        "error_code": None,
        "created_at": utc_now_iso(lambda: datetime(2026, 12, 10, 19, 0, tzinfo=timezone.utc)),
    }
    defaults.update(overrides)
    return QueryLogEvent(**defaults)


def test_hash_visitor_id_is_deterministic_salted_and_non_reversible() -> None:
    assert hash_visitor_id(None) is None
    assert hash_visitor_id("   ") is None

    raw = "550e8400-e29b-41d4-a716-446655440000"
    h1 = hash_visitor_id(raw, salt="salt-a")
    h2 = hash_visitor_id(f"  {raw}  ", salt="salt-a")
    h3 = hash_visitor_id(raw, salt="salt-b")

    assert h1 is not None
    assert h1 == h2
    assert h1 != h3
    assert raw not in h1
    assert len(h1) == 64


def test_query_log_event_row_contains_expected_fields_and_no_pii() -> None:
    event = _sample_event()
    row = event.to_row()

    expected_keys = {field.name for field in QUERY_LOGS_SCHEMA}
    assert set(row.keys()) == expected_keys
    assert "ip" not in row
    assert "client_ip" not in row
    assert "visitor_id" not in row
    assert row["status"] == "ok"
    assert row["created_at"] == "2026-12-10T19:00:00Z"


def test_in_memory_and_noop_sinks() -> None:
    noop = NoOpQueryLogSink()
    noop.record(_sample_event())

    mem = InMemoryQueryLogSink(max_entries=2)
    e1 = _sample_event(question="p1")
    e2 = _sample_event(question="p2")
    e3 = _sample_event(question="p3")
    mem.record(e1)
    mem.record(e2)
    mem.record(e3)

    assert [e.question for e in mem.events] == ["p2", "p3"]


def test_bigquery_query_log_sink_creates_table_and_streams_rows() -> None:
    mock_bq = MagicMock()
    mock_bq.insert_rows_json.return_value = []

    sink = BigQueryQueryLogSink(
        project_id="lupacop-data",
        dataset_id="raw",
        table_id="query_logs",
        bq_client=mock_bq,
        auto_create_table=True,
    )

    e1 = _sample_event(question="primera")
    e2 = _sample_event(question="segunda")
    sink.record(e1)
    sink.record(e2)

    assert mock_bq.create_table.call_count == 1
    created_table = mock_bq.create_table.call_args.args[0]
    assert isinstance(created_table, bigquery.Table)
    assert created_table.time_partitioning.field == "created_at"
    assert created_table.clustering_fields == ["status", "visitor_id_hash"]
    assert mock_bq.create_table.call_args.kwargs["exists_ok"] is True

    assert mock_bq.insert_rows_json.call_count == 2
    assert mock_bq.insert_rows_json.call_args_list[0].args[0] == "lupacop-data.raw.query_logs"
    assert mock_bq.insert_rows_json.call_args_list[0].args[1] == [e1.to_row()]


def test_record_event_safely_swallows_sink_and_bigquery_errors() -> None:
    class _BrokenSink(QueryLogSink):
        def record(self, event: QueryLogEvent) -> None:
            raise RuntimeError("telemetry outage")

    record_event_safely(_BrokenSink(), _sample_event())

    mock_bq = MagicMock()
    mock_bq.insert_rows_json.return_value = [{"index": 0, "errors": ["bad row"]}]
    sink = BigQueryQueryLogSink(
        project_id="lupacop-data",
        bq_client=mock_bq,
        auto_create_table=False,
    )
    record_event_safely(sink, _sample_event())
    assert mock_bq.insert_rows_json.call_count == 1


def test_build_query_log_sink_and_settings_from_env(monkeypatch) -> None:
    assert isinstance(build_query_log_sink(Settings(telemetry_enabled=False)), NoOpQueryLogSink)
    assert isinstance(build_query_log_sink(Settings(telemetry_backend="noop")), NoOpQueryLogSink)
    assert isinstance(build_query_log_sink(Settings(telemetry_backend="memory")), InMemoryQueryLogSink)
    assert isinstance(
        build_query_log_sink(Settings(telemetry_backend="bigquery"), bq_client=MagicMock()),
        BigQueryQueryLogSink,
    )

    monkeypatch.setenv("TELEMETRY_ENABLED", "false")
    monkeypatch.setenv("TELEMETRY_BACKEND", "bigquery")
    monkeypatch.setenv("TELEMETRY_BQ_DATASET", "analytics")
    monkeypatch.setenv("TELEMETRY_BQ_TABLE", "logs_v2")
    monkeypatch.setenv("TELEMETRY_VISITOR_SALT", "salt-value")

    settings = Settings.from_env()
    assert settings.telemetry_enabled is False
    assert settings.telemetry_backend == "bigquery"
    assert settings.telemetry_bq_dataset == "analytics"
    assert settings.telemetry_bq_table == "logs_v2"
    assert settings.telemetry_visitor_salt == "salt-value"
