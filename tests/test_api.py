from unittest.mock import MagicMock, patch

from fastapi.testclient import TestClient

from api.config import Settings
from api.main import create_app
from api.rate_limit import RateLimiter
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
