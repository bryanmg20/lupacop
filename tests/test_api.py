import uuid
from datetime import datetime, timezone
from unittest.mock import MagicMock, patch

from fastapi.testclient import TestClient

from api.cache import CacheEpochResolver, ResponseCache
from api.config import Settings
from api.main import create_app
from api.rate_limit import DailyQuotaManager, DailyQuotaStore, InMemoryDailyQuotaStore, RateLimiter
from api.telemetry import InMemoryQueryLogSink, QueryLogEvent, QueryLogSink, hash_visitor_id
from src.router.agent import GeminiUnavailableError
from src.router.schemas import AskResponse, ChartSeries, ChartSpec, ExecutionMetadata, SourceReference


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


def _sample_ask_response(question: str) -> AskResponse:
    return AskResponse(
        question=question,
        answer="Bogotá lidera la contratación pública en 2026.",
        sources=[
            SourceReference(
                record_id="CO1.PCCNTR.1",
                process_url="https://community.secop.gov.co/1",
                department="DISTRITO CAPITAL DE BOGOTA",
            )
        ],
        table=[
            {"department": "DISTRITO CAPITAL DE BOGOTA", "total_cop": 1.8e12},
            {"department": "ANTIOQUIA", "total_cop": 6.6e11},
        ],
        chart=ChartSpec(
            type="bar",
            title=question,
            x_axis="department",
            y_axis="total_cop",
            series=[ChartSeries(key="total_cop", label="Total cop")],
        ),
        metadata=ExecutionMetadata(
            route="sql",
            sql_queries=[
                "SELECT department, SUM(contract_value) AS total_cop FROM `lupacop-data`.gold.contracts LIMIT 100"
            ],
            bytes_billed=10_485_760,
            tool_calls=["run_analytics_sql"],
            latency_ms=120,
        ),
    )


def test_health_and_ask_with_ready_router():
    mock_router = MagicMock()
    mock_router.ask.return_value = _sample_ask_response("Top departamentos 2026")

    app = create_app(settings=_test_settings(), router=mock_router)
    with TestClient(app) as client:
        app.state.embedding_model = object()
        health = client.get("/health")
        assert health.status_code == 200
        body = health.json()
        assert body["status"] == "ok"
        assert body["model_loaded"] is True
        assert body["router_ready"] is True

        ask = client.post("/ask", json={"question": "Top departamentos 2026"})
        assert ask.status_code == 200
        data = ask.json()
        assert data["metadata"]["route"] == "sql"
        assert data["chart"]["type"] == "bar"
        assert data["sources"][0]["record_id"] == "CO1.PCCNTR.1"


def test_ask_validates_short_question_422():
    app = create_app(settings=_test_settings(), router=MagicMock())
    with TestClient(app) as client:
        res = client.post("/ask", json={"question": "hi"})
        assert res.status_code == 422


def test_ask_returns_503_when_router_unconfigured(monkeypatch):
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.delenv("GOOGLE_API_KEY", raising=False)
    monkeypatch.delenv("USE_VERTEX_AI", raising=False)

    app = create_app(settings=_test_settings())
    with patch("api.main.get_genai_client", side_effect=ValueError("GEMINI_API_KEY missing")):
        with TestClient(app) as client:
            health = client.get("/health")
            assert health.status_code == 200
            assert health.json()["status"] == "degraded"
            assert health.json()["router_ready"] is False

            ask = client.post("/ask", json={"question": "Contratos en Antioquia"})
            assert ask.status_code == 503


def test_ask_rate_limiting_returns_429():
    mock_router = MagicMock()
    mock_router.ask.return_value = _sample_ask_response("Pregunta válida")
    limiter = RateLimiter(max_requests=2, window_seconds=60)

    app = create_app(settings=_test_settings(), router=mock_router, rate_limiter=limiter)
    with TestClient(app) as client:
        headers = {"X-Forwarded-For": "203.0.113.10"}
        assert client.post("/ask", json={"question": "Pregunta 1"}, headers=headers).status_code == 200
        assert client.post("/ask", json={"question": "Pregunta 2"}, headers=headers).status_code == 200
        blocked = client.post("/ask", json={"question": "Pregunta 3"}, headers=headers)
        assert blocked.status_code == 429
        assert "Retry-After" in blocked.headers


def test_cors_headers_present():
    app = create_app(settings=_test_settings(cors_origins=["https://lupacop.com"]), router=MagicMock())
    with TestClient(app) as client:
        res = client.options(
            "/ask",
            headers={
                "Origin": "https://lupacop.com",
                "Access-Control-Request-Method": "POST",
            },
        )
        assert res.status_code == 200
        assert res.headers["access-control-allow-origin"] == "https://lupacop.com"


def test_health_returns_cached_contracts_count():
    mock_table = MagicMock()
    mock_table.num_rows = 312_450
    mock_bq = MagicMock()
    mock_bq.get_table.return_value = mock_table
    mock_router = MagicMock()
    mock_router.bq_client = mock_bq

    app = create_app(settings=_test_settings(), router=mock_router)
    with TestClient(app) as client:
        r1 = client.get("/health")
        r2 = client.get("/health")
        assert r1.status_code == 200
        assert r1.json()["contracts_count"] == 312_450
        assert r2.json()["contracts_count"] == 312_450
        assert mock_bq.get_table.call_count == 1


def test_ask_response_cache_hit_and_normalization():
    mock_router = MagicMock()
    mock_router.ask.return_value = _sample_ask_response("¿Top departamentos 2026?")

    app = create_app(settings=_test_settings(), router=mock_router)
    with TestClient(app) as client:
        first = client.post("/ask", json={"question": "¿Top departamentos 2026?"})
        assert first.status_code == 200
        first_body = first.json()
        assert first_body["metadata"]["cached"] is False
        assert first_body["metadata"]["cached_at"] is None
        assert first_body["metadata"]["bytes_billed"] == 10_485_760

        second = client.post("/ask", json={"question": "  top   departamentos 2026 "})
        assert second.status_code == 200
        second_body = second.json()
        assert mock_router.ask.call_count == 1
        assert second_body["metadata"]["cached"] is True
        assert second_body["metadata"]["cached_at"] is not None
        assert second_body["metadata"]["bytes_billed"] == 0
        assert second_body["metadata"]["latency_ms"] < 50


def test_ask_bypass_cache_refreshes_entry():
    mock_router = MagicMock()
    first_resp = _sample_ask_response("Contratos PAE")
    second_resp = _sample_ask_response("Contratos PAE").model_copy(update={"answer": "Versión actualizada."})
    mock_router.ask.side_effect = [first_resp, second_resp]

    app = create_app(settings=_test_settings(), router=mock_router)
    with TestClient(app) as client:
        r1 = client.post("/ask", json={"question": "Contratos PAE"})
        assert r1.status_code == 200
        assert r1.json()["answer"] == "Bogotá lidera la contratación pública en 2026."

        r2 = client.post("/ask", json={"question": "Contratos PAE", "bypass_cache": True})
        assert r2.status_code == 200
        assert r2.json()["answer"] == "Versión actualizada."
        assert r2.json()["metadata"]["cached"] is False
        assert mock_router.ask.call_count == 2

        r3 = client.post("/ask", json={"question": "Contratos PAE"})
        assert r3.status_code == 200
        assert r3.json()["answer"] == "Versión actualizada."
        assert r3.json()["metadata"]["cached"] is True
        assert mock_router.ask.call_count == 2


def test_ask_cache_invalidates_when_epoch_changes():
    mock_table_t1 = MagicMock()
    mock_table_t1.modified = datetime(2026, 12, 10, 5, 0, tzinfo=timezone.utc)
    mock_table_t2 = MagicMock()
    mock_table_t2.modified = datetime(2026, 12, 11, 5, 0, tzinfo=timezone.utc)

    mock_bq = MagicMock()
    mock_bq.get_table.side_effect = [mock_table_t1, mock_table_t2]

    mock_router = MagicMock()
    mock_router.bq_client = mock_bq
    mock_router.ask.side_effect = [
        _sample_ask_response("Resumen anual"),
        _sample_ask_response("Resumen anual").model_copy(update={"answer": "Con corte del 11 de diciembre."}),
    ]

    resolver = CacheEpochResolver(bq_client=mock_bq, project_id="lupacop-data", refresh_seconds=0)
    app = create_app(settings=_test_settings(), router=mock_router, epoch_resolver=resolver)
    with TestClient(app) as client:
        r1 = client.post("/ask", json={"question": "Resumen anual"})
        assert r1.status_code == 200
        assert r1.json()["metadata"]["cached"] is False

        r2 = client.post("/ask", json={"question": "Resumen anual"})
        assert r2.status_code == 200
        assert r2.json()["answer"] == "Con corte del 11 de diciembre."
        assert r2.json()["metadata"]["cached"] is False
        assert mock_router.ask.call_count == 2


def test_ask_fails_open_when_cache_raises():
    class _BrokenCache(ResponseCache):
        def get(self, key: str, *, epoch: str):
            raise RuntimeError("cache read failure")

        def set(self, key: str, response, *, epoch: str, ttl_seconds=None) -> str:
            raise RuntimeError("cache write failure")

    mock_router = MagicMock()
    mock_router.ask.return_value = _sample_ask_response("Contratos vigentes")

    app = create_app(settings=_test_settings(), router=mock_router, response_cache=_BrokenCache())
    with TestClient(app) as client:
        res = client.post("/ask", json={"question": "Contratos vigentes"})
        assert res.status_code == 200
        assert res.json()["metadata"]["cached"] is False
        assert mock_router.ask.call_count == 1


def test_ask_daily_per_ip_quota_and_headers():
    mock_router = MagicMock()
    mock_router.ask.side_effect = lambda q: _sample_ask_response(q)

    quota = DailyQuotaManager(
        store=InMemoryDailyQuotaStore(),
        ip_limit=2,
        global_limit=10,
        bytes_limit=100_000_000,
    )
    app = create_app(settings=_test_settings(), router=mock_router, daily_quota=quota)
    with TestClient(app) as client:
        headers = {"X-Forwarded-For": "203.0.113.77"}
        r1 = client.post("/ask", json={"question": "Pregunta diaria 1"}, headers=headers)
        assert r1.status_code == 200
        assert r1.headers["x-ratelimit-limit"] == "2"
        assert r1.headers["x-ratelimit-remaining"] == "1"
        assert int(r1.headers["x-ratelimit-reset"]) > 0

        r2 = client.post("/ask", json={"question": "Pregunta diaria 2"}, headers=headers)
        assert r2.status_code == 200
        assert r2.headers["x-ratelimit-remaining"] == "0"

        blocked = client.post("/ask", json={"question": "Pregunta diaria 3"}, headers=headers)
        assert blocked.status_code == 429
        assert blocked.headers["x-ratelimit-scope"] == "daily_ip"
        assert blocked.headers["x-ratelimit-remaining"] == "0"
        assert int(blocked.headers["retry-after"]) >= 1
        assert int(blocked.headers["x-ratelimit-reset"]) > 0


def test_ask_daily_global_limit_blocks_across_ips():
    mock_router = MagicMock()
    mock_router.ask.side_effect = lambda q: _sample_ask_response(q)

    quota = DailyQuotaManager(
        store=InMemoryDailyQuotaStore(),
        ip_limit=5,
        global_limit=2,
        bytes_limit=100_000_000,
    )
    app = create_app(settings=_test_settings(), router=mock_router, daily_quota=quota)
    with TestClient(app) as client:
        assert (
            client.post("/ask", json={"question": "Global 1"}, headers={"X-Forwarded-For": "203.0.113.1"}).status_code
            == 200
        )
        assert (
            client.post("/ask", json={"question": "Global 2"}, headers={"X-Forwarded-For": "203.0.113.2"}).status_code
            == 200
        )

        blocked = client.post("/ask", json={"question": "Global 3"}, headers={"X-Forwarded-For": "203.0.113.3"})
        assert blocked.status_code == 429
        assert blocked.headers["x-ratelimit-scope"] == "daily_global"


def test_ask_daily_bytes_budget_blocks_live_queries_but_serves_cache():
    mock_router = MagicMock()
    mock_router.ask.side_effect = lambda q: _sample_ask_response(q)  # bills 10_485_760 bytes

    quota = DailyQuotaManager(
        store=InMemoryDailyQuotaStore(),
        ip_limit=10,
        global_limit=100,
        bytes_limit=10_000_000,  # 10 MB -> first live query (10.48 MB) exhausts budget
    )
    app = create_app(settings=_test_settings(), router=mock_router, daily_quota=quota)
    with TestClient(app) as client:
        first = client.post(
            "/ask",
            json={"question": "¿Top departamentos 2026?"},
            headers={"X-Forwarded-For": "203.0.113.10"},
        )
        assert first.status_code == 200

        # New uncached query from another IP is blocked by daily_bytes.
        blocked = client.post(
            "/ask",
            json={"question": "Otra pregunta nueva"},
            headers={"X-Forwarded-For": "203.0.113.11"},
        )
        assert blocked.status_code == 429
        assert blocked.headers["x-ratelimit-scope"] == "daily_bytes"

        # Cached query continues to work at 0 bytes even while byte budget is exhausted.
        cached = client.post(
            "/ask",
            json={"question": "top departamentos 2026"},
            headers={"X-Forwarded-For": "203.0.113.12"},
        )
        assert cached.status_code == 200
        assert cached.json()["metadata"]["cached"] is True
        assert cached.json()["metadata"]["bytes_billed"] == 0
        assert mock_router.ask.call_count == 1


def test_ask_failed_router_releases_daily_quota_slot():
    mock_router = MagicMock()
    mock_router.ask.side_effect = [RuntimeError("boom"), _sample_ask_response("Pregunta recuperada")]

    quota = DailyQuotaManager(
        store=InMemoryDailyQuotaStore(),
        ip_limit=1,
        global_limit=10,
        bytes_limit=100_000_000,
    )
    app = create_app(settings=_test_settings(), router=mock_router, daily_quota=quota)
    with TestClient(app) as client:
        headers = {"X-Forwarded-For": "203.0.113.20"}
        failed = client.post("/ask", json={"question": "Pregunta que falla"}, headers=headers)
        assert failed.status_code == 500

        recovered = client.post("/ask", json={"question": "Pregunta recuperada"}, headers=headers)
        assert recovered.status_code == 200


def test_cors_exposes_quota_headers():
    mock_router = MagicMock()
    mock_router.ask.return_value = _sample_ask_response("Consulta CORS")
    app = create_app(settings=_test_settings(cors_origins=["https://lupacop.com"]), router=mock_router)
    with TestClient(app) as client:
        res = client.post(
            "/ask",
            json={"question": "Consulta CORS"},
            headers={"Origin": "https://lupacop.com"},
        )
        assert res.status_code == 200
        exposed = {
            h.strip().lower() for h in res.headers.get("access-control-expose-headers", "").split(",") if h.strip()
        }
        assert {
            "retry-after",
            "x-ratelimit-scope",
            "x-ratelimit-limit",
            "x-ratelimit-remaining",
            "x-ratelimit-reset",
        } <= exposed


def test_ask_fails_open_when_daily_quota_store_raises():
    class _BrokenQuotaStore(DailyQuotaStore):
        def try_consume_query(self, **kwargs):
            raise RuntimeError("firestore down")

        def record_bytes(self, **kwargs) -> int:
            raise RuntimeError("firestore down")

        def release_query(self, **kwargs) -> None:
            raise RuntimeError("firestore down")

    mock_router = MagicMock()
    mock_router.ask.return_value = _sample_ask_response("Consulta protegida")

    quota = DailyQuotaManager(store=_BrokenQuotaStore(), ip_limit=1, global_limit=1, bytes_limit=1)
    app = create_app(settings=_test_settings(), router=mock_router, daily_quota=quota)
    with TestClient(app) as client:
        res = client.post("/ask", json={"question": "Consulta protegida"})
        assert res.status_code == 200
        assert mock_router.ask.call_count == 1


def test_ask_records_anonymous_telemetry_and_distinct_query_ids():
    mock_router = MagicMock()
    mock_router.ask.return_value = _sample_ask_response("¿Top departamentos 2026?")
    sink = InMemoryQueryLogSink()

    app = create_app(settings=_test_settings(), router=mock_router, query_log_sink=sink)
    visitor_token = "11111111-2222-4333-8444-555555555555"
    with TestClient(app) as client:
        r1 = client.post(
            "/ask",
            json={"question": "¿Top departamentos 2026?"},
            headers={"X-Visitor-Id": visitor_token, "X-Forwarded-For": "203.0.113.55"},
        )
        assert r1.status_code == 200
        qid1 = r1.json()["metadata"]["query_id"]
        assert str(uuid.UUID(qid1)) == qid1

        r2 = client.post(
            "/ask",
            json={"question": "top departamentos 2026"},
            headers={"X-Visitor-Id": visitor_token, "X-Forwarded-For": "203.0.113.55"},
        )
        assert r2.status_code == 200
        qid2 = r2.json()["metadata"]["query_id"]
        assert str(uuid.UUID(qid2)) == qid2
        assert qid2 != qid1

    assert len(sink.events) == 2
    e1, e2 = sink.events
    expected_hash = hash_visitor_id(visitor_token, salt="")
    assert e1.query_id == qid1
    assert e1.visitor_id_hash == expected_hash
    assert e1.status == "ok"
    assert e1.cached is False
    assert e1.row_count == 2
    assert visitor_token not in str(e1.to_row())
    assert "203.0.113.55" not in str(e1.to_row())

    assert e2.query_id == qid2
    assert e2.visitor_id_hash == expected_hash
    assert e2.status == "ok"
    assert e2.cached is True
    assert e2.row_count == 2


def test_ask_records_rate_limited_and_error_telemetry_events():
    mock_router = MagicMock()
    mock_router.ask.side_effect = [ValueError("invalid"), RuntimeError("boom")]
    sink = InMemoryQueryLogSink()
    limiter = RateLimiter(max_requests=2, window_seconds=60)
    quota = DailyQuotaManager(store=InMemoryDailyQuotaStore(), ip_limit=1, global_limit=10, bytes_limit=100_000_000)

    app = create_app(
        settings=_test_settings(),
        router=mock_router,
        rate_limiter=limiter,
        daily_quota=quota,
        query_log_sink=sink,
    )
    with TestClient(app) as client:
        # 1) ValueError -> 400 + error/bad_request (daily slot refunded)
        assert (
            client.post(
                "/ask", json={"question": "Pregunta mala"}, headers={"X-Forwarded-For": "203.0.113.1"}
            ).status_code
            == 400
        )
        # 2) RuntimeError -> 500 + error/internal_error (daily slot refunded)
        assert (
            client.post(
                "/ask", json={"question": "Pregunta falla"}, headers={"X-Forwarded-For": "203.0.113.1"}
            ).status_code
            == 500
        )
        # 3) Burst 429 on 3rd request within minute (limiter max_requests=2)
        assert (
            client.post(
                "/ask", json={"question": "Pregunta burst"}, headers={"X-Forwarded-For": "203.0.113.1"}
            ).status_code
            == 429
        )

    # Fresh limiter, daily_ip cap reached on second call
    sink2 = InMemoryQueryLogSink()
    mock_router2 = MagicMock()
    mock_router2.ask.return_value = _sample_ask_response("Ok")
    quota2 = DailyQuotaManager(store=InMemoryDailyQuotaStore(), ip_limit=1, global_limit=10, bytes_limit=100_000_000)
    app2 = create_app(settings=_test_settings(), router=mock_router2, daily_quota=quota2, query_log_sink=sink2)
    with TestClient(app2) as client:
        assert client.post("/ask", json={"question": "Primera válida"}).status_code == 200
        assert client.post("/ask", json={"question": "Segunda bloqueada"}).status_code == 429

    assert [(e.status, e.error_code) for e in sink.events] == [
        ("error", "bad_request"),
        ("error", "internal_error"),
        ("rate_limited", "burst"),
    ]
    assert [(e.status, e.error_code) for e in sink2.events] == [
        ("ok", None),
        ("rate_limited", "daily_ip"),
    ]


def test_ask_succeeds_even_when_telemetry_sink_raises():
    class _BrokenSink(QueryLogSink):
        def record(self, event: QueryLogEvent) -> None:
            raise RuntimeError("bigquery down")

    mock_router = MagicMock()
    mock_router.ask.return_value = _sample_ask_response("Consulta resiliente")
    app = create_app(settings=_test_settings(), router=mock_router, query_log_sink=_BrokenSink())
    with TestClient(app) as client:
        res = client.post("/ask", json={"question": "Consulta resiliente"})
        assert res.status_code == 200
        assert res.json()["metadata"]["query_id"] is not None


def test_ask_gemini_unavailable_returns_500_and_releases_daily_quota():
    sink = InMemoryQueryLogSink()
    mock_router = MagicMock()
    mock_router.ask.side_effect = [
        GeminiUnavailableError("El modelo de IA está con alta demanda temporal. Intenta de nuevo en unos segundos."),
        _sample_ask_response("Consulta recuperada"),
    ]
    quota = DailyQuotaManager(store=InMemoryDailyQuotaStore(), ip_limit=1, global_limit=10, bytes_limit=100_000_000)
    app = create_app(settings=_test_settings(), router=mock_router, daily_quota=quota, query_log_sink=sink)
    headers = {"X-Forwarded-For": "203.0.113.99"}

    with TestClient(app) as client:
        failed = client.post("/ask", json={"question": "Consulta con pico 503"}, headers=headers)
        assert failed.status_code == 500
        assert "alta demanda temporal" in failed.json()["detail"]

        recovered = client.post("/ask", json={"question": "Consulta recuperada"}, headers=headers)
        assert recovered.status_code == 200

    assert [(e.status, e.error_code) for e in sink.events] == [
        ("error", "llm_unavailable"),
        ("ok", None),
    ]
