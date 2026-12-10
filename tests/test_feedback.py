"""Tests for POST /feedback endpoint and feedback persistence sinks."""

from __future__ import annotations

import uuid
from datetime import datetime, timezone
from unittest.mock import MagicMock

from fastapi.testclient import TestClient
from google.cloud import bigquery

from api.config import Settings
from api.main import create_app
from api.rate_limit import RateLimiter
from api.telemetry import (
    QUERY_FEEDBACK_SCHEMA,
    BigQueryFeedbackSink,
    FeedbackEvent,
    FeedbackSink,
    InMemoryFeedbackSink,
    NoOpFeedbackSink,
    build_feedback_sink,
    hash_visitor_id,
    record_feedback_safely,
    utc_now_iso,
)


def _test_settings(**overrides) -> Settings:
    defaults = {
        "gcp_project_id": "lupacop-data",
        "gcp_region": "us-central1",
        "gemini_model": "gemini-flash-lite-latest",
        "cors_origins": ["https://lupacop.com"],
        "rate_limit_requests": 10,
        "rate_limit_window_seconds": 60,
        "fastembed_cache_path": None,
        "preload_embedding_model": False,
    }
    defaults.update(overrides)
    return Settings(**defaults)


def test_post_feedback_persists_per_answer_and_general_votes() -> None:
    sink = InMemoryFeedbackSink()
    app = create_app(settings=_test_settings(), router=MagicMock(), feedback_sink=sink)
    visitor_token = "aaaaaaaa-bbbb-4ccc-8ddd-eeeeeeeeeeee"

    with TestClient(app) as client:
        r_up = client.post(
            "/feedback",
            json={"query_id": "qid-1", "vote": "up"},
            headers={"X-Visitor-Id": visitor_token, "X-Forwarded-For": "203.0.113.10"},
        )
        assert r_up.status_code == 201
        body_up = r_up.json()
        assert body_up["status"] == "recorded"
        assert str(uuid.UUID(body_up["feedback_id"])) == body_up["feedback_id"]
        assert body_up["query_id"] == "qid-1"
        assert body_up["vote"] == "up"

        r_down = client.post(
            "/feedback",
            json={"query_id": "qid-2", "vote": "down", "comment": "  Faltó el año 2026  "},
            headers={"X-Visitor-Id": visitor_token},
        )
        assert r_down.status_code == 201

        r_gen = client.post(
            "/feedback",
            json={"vote": "general", "comment": "  Muy buena herramienta para periodistas  "},
            headers={"X-Visitor-Id": visitor_token},
        )
        assert r_gen.status_code == 201
        assert r_gen.json()["query_id"] is None
        assert r_gen.json()["vote"] == "general"

    assert len(sink.events) == 3
    expected_hash = hash_visitor_id(visitor_token, salt="")
    assert sink.events[0].visitor_id_hash == expected_hash
    assert sink.events[1].comment == "Faltó el año 2026"
    assert sink.events[2].query_id is None
    assert sink.events[2].comment == "Muy buena herramienta para periodistas"
    assert visitor_token not in str(sink.events[0].to_row())
    assert "203.0.113.10" not in str(sink.events[0].to_row())


def test_post_feedback_validation_errors_422() -> None:
    app = create_app(settings=_test_settings(), router=MagicMock(), feedback_sink=InMemoryFeedbackSink())
    with TestClient(app) as client:
        # up/down without query_id
        assert client.post("/feedback", json={"vote": "up"}).status_code == 422
        assert client.post("/feedback", json={"vote": "down", "query_id": "   "}).status_code == 422

        # general without comment or < 3 chars
        assert client.post("/feedback", json={"vote": "general"}).status_code == 422
        assert client.post("/feedback", json={"vote": "general", "comment": "ok"}).status_code == 422

        # comment exceeding 500 chars
        assert (
            client.post(
                "/feedback",
                json={"query_id": "qid-1", "vote": "down", "comment": "x" * 501},
            ).status_code
            == 422
        )

        # invalid vote
        assert client.post("/feedback", json={"query_id": "qid-1", "vote": "sideways"}).status_code == 422


def test_post_feedback_rate_limiting_429() -> None:
    sink = InMemoryFeedbackSink()
    limiter = RateLimiter(max_requests=2, window_seconds=60)
    app = create_app(
        settings=_test_settings(),
        router=MagicMock(),
        feedback_sink=sink,
        feedback_rate_limiter=limiter,
    )
    headers = {"X-Forwarded-For": "203.0.113.88"}
    with TestClient(app) as client:
        assert client.post("/feedback", json={"query_id": "q1", "vote": "up"}, headers=headers).status_code == 201
        assert client.post("/feedback", json={"query_id": "q2", "vote": "down"}, headers=headers).status_code == 201
        blocked = client.post("/feedback", json={"query_id": "q3", "vote": "up"}, headers=headers)
        assert blocked.status_code == 429
        assert "Retry-After" in blocked.headers
        assert blocked.headers["X-RateLimit-Scope"] == "burst"

    assert len(sink.events) == 2


def test_post_feedback_fails_open_when_sink_raises() -> None:
    class _BrokenFeedbackSink(FeedbackSink):
        def record(self, event: FeedbackEvent) -> None:
            raise RuntimeError("bigquery down")

    app = create_app(settings=_test_settings(), router=MagicMock(), feedback_sink=_BrokenFeedbackSink())
    with TestClient(app) as client:
        res = client.post("/feedback", json={"query_id": "qid-safe", "vote": "up"})
        assert res.status_code == 201
        assert res.json()["status"] == "recorded"

    # Also verify direct safe wrapper swallows exceptions cleanly
    record_feedback_safely(
        _BrokenFeedbackSink(),
        FeedbackEvent(
            feedback_id="fb-1",
            query_id="qid-1",
            visitor_id_hash=None,
            vote="up",
            comment=None,
            created_at=utc_now_iso(lambda: datetime(2026, 12, 10, 19, 0, tzinfo=timezone.utc)),
        ),
    )


def test_bigquery_feedback_sink_creates_table_and_streams_rows() -> None:
    mock_bq = MagicMock()
    mock_bq.insert_rows_json.return_value = []
    sink = BigQueryFeedbackSink(
        project_id="lupacop-data",
        dataset_id="raw",
        table_id="query_feedback",
        bq_client=mock_bq,
        auto_create_table=True,
    )
    event = FeedbackEvent(
        feedback_id="fb-1",
        query_id="qid-1",
        visitor_id_hash="hash-abc",
        vote="down",
        comment="Falta detalle",
        created_at="2026-12-10T19:00:00Z",
    )
    sink.record(event)

    assert mock_bq.create_table.call_count == 1
    created_table = mock_bq.create_table.call_args.args[0]
    assert isinstance(created_table, bigquery.Table)
    assert created_table.time_partitioning.field == "created_at"
    assert created_table.clustering_fields == ["vote", "query_id"]
    assert mock_bq.create_table.call_args.kwargs["exists_ok"] is True

    expected_keys = {field.name for field in QUERY_FEEDBACK_SCHEMA}
    row = event.to_row()
    assert set(row.keys()) == expected_keys
    assert mock_bq.insert_rows_json.call_args.args == ("lupacop-data.raw.query_feedback", [row])


def test_build_feedback_sink_and_settings_from_env(monkeypatch) -> None:
    assert isinstance(build_feedback_sink(Settings(telemetry_enabled=False)), NoOpFeedbackSink)
    assert isinstance(build_feedback_sink(Settings(telemetry_backend="noop")), NoOpFeedbackSink)
    assert isinstance(build_feedback_sink(Settings(telemetry_backend="memory")), InMemoryFeedbackSink)
    assert isinstance(
        build_feedback_sink(Settings(telemetry_backend="bigquery"), bq_client=MagicMock()),
        BigQueryFeedbackSink,
    )

    monkeypatch.setenv("TELEMETRY_FEEDBACK_TABLE", "feedback_v2")
    monkeypatch.setenv("FEEDBACK_RATE_LIMIT_REQUESTS", "12")
    settings = Settings.from_env()
    assert settings.telemetry_feedback_table == "feedback_v2"
    assert settings.feedback_rate_limit_requests == 12
