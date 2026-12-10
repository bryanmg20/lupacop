from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest
from google.genai import errors as genai_errors

from src.router.agent import GeminiUnavailableError, HybridQueryRouter
from src.router.charts import infer_chart_spec
from src.search.sql_guard import SQLValidationError


def _make_gemini_response(*, text: str | None = None, function_calls: list[tuple[str, dict]] | None = None):
    if function_calls:
        fc_objs = [SimpleNamespace(name=name, args=args) for name, args in function_calls]
        parts = [SimpleNamespace(function_call=fc, text=None) for fc in fc_objs]
        content = SimpleNamespace(role="model", parts=parts)
        return SimpleNamespace(
            text=None,
            function_calls=fc_objs,
            candidates=[SimpleNamespace(content=content)],
        )

    parts = [SimpleNamespace(function_call=None, text=text)]
    content = SimpleNamespace(role="model", parts=parts)
    return SimpleNamespace(
        text=text,
        function_calls=[],
        candidates=[SimpleNamespace(content=content)],
    )


def test_router_semantic_route_returns_sources_and_table_chart():
    mock_genai = MagicMock()
    mock_genai.models.generate_content.side_effect = [
        _make_gemini_response(
            function_calls=[
                ("search_contracts_semantic", {"query": "alimentación escolar", "department": "Antioquia", "top_k": 5})
            ]
        ),
        _make_gemini_response(text="Se encontraron 2 contratos de alimentación escolar en Antioquia."),
    ]
    semantic_fn = MagicMock(
        return_value={
            "matches": [
                {
                    "record_id": "CO1.PCCNTR.1",
                    "entity_name": "GOBERNACION DE ANTIOQUIA",
                    "provider_name": "OPERADOR PAE SAS",
                    "department": "ANTIOQUIA",
                    "signing_date": "2026-05-10",
                    "contract_value": 120000000.0,
                    "contract_object": "Operación PAE escolar",
                    "process_url": "https://community.secop.gov.co/1",
                    "distance": 0.11,
                },
                {
                    "record_id": "CO1.PCCNTR.2",
                    "entity_name": "ALCALDIA DE ENVIGADO",
                    "provider_name": "ALIMENTOS SAS",
                    "department": "ANTIOQUIA",
                    "signing_date": "2026-04-02",
                    "contract_value": 85000000.0,
                    "contract_object": "Suministro de raciones escolares",
                    "process_url": "https://community.secop.gov.co/2",
                    "distance": 0.14,
                },
            ],
            "total_matches": 2,
            "bytes_billed": 50_000_000,
            "filters": {"department": "ANTIOQUIA", "signing_year": None, "top_k": 5},
        }
    )

    router = HybridQueryRouter(
        genai_client=mock_genai,
        semantic_search_fn=semantic_fn,
        analytics_sql_fn=MagicMock(),
    )
    res = router.ask("Contratos de alimentación escolar en Antioquia")

    assert res.metadata.route == "semantic"
    assert res.metadata.tool_calls == ["search_contracts_semantic"]
    assert res.metadata.bytes_billed == 50_000_000
    assert len(res.sources) == 2
    assert res.sources[0].process_url == "https://community.secop.gov.co/1"
    assert res.chart is not None and res.chart.type == "table"


def test_router_sql_route_infers_bar_chart_for_ranking():
    mock_genai = MagicMock()
    mock_genai.models.generate_content.side_effect = [
        _make_gemini_response(
            function_calls=[
                (
                    "run_analytics_sql",
                    {
                        "sql": "SELECT department, SUM(contract_value) AS total_cop FROM gold.contracts GROUP BY 1 LIMIT 3"
                    },
                )
            ]
        ),
        _make_gemini_response(text="Bogotá lidera la contratación en 2026."),
    ]
    sql_fn = MagicMock(
        return_value={
            "sql": "SELECT department, SUM(contract_value) AS total_cop FROM `lupacop-data`.gold.contracts GROUP BY 1 LIMIT 3",
            "columns": ["department", "total_cop"],
            "rows": [
                {"department": "DISTRITO CAPITAL DE BOGOTA", "total_cop": 1.8e12},
                {"department": "ANTIOQUIA", "total_cop": 6.6e11},
            ],
            "row_count": 2,
            "bytes_billed": 10_485_760,
        }
    )

    router = HybridQueryRouter(
        genai_client=mock_genai,
        semantic_search_fn=MagicMock(),
        analytics_sql_fn=sql_fn,
    )
    res = router.ask("Top departamentos por monto contratado")

    assert res.metadata.route == "sql"
    assert len(res.metadata.sql_queries) == 1
    assert res.metadata.bytes_billed == 10_485_760
    assert res.chart is not None
    assert res.chart.type == "bar"
    assert res.chart.x_axis == "department"
    assert res.chart.y_axis == "total_cop"


def test_router_sql_time_series_infers_line_chart():
    mock_genai = MagicMock()
    mock_genai.models.generate_content.side_effect = [
        _make_gemini_response(
            function_calls=[
                ("run_analytics_sql", {"sql": "SELECT signing_month, COUNT(*) AS n FROM gold.contracts GROUP BY 1"})
            ]
        ),
        _make_gemini_response(text="Enero registró el mayor pico mensual."),
    ]
    sql_fn = MagicMock(
        return_value={
            "sql": "SELECT signing_month, COUNT(*) AS n FROM `lupacop-data`.gold.contracts GROUP BY 1 LIMIT 100",
            "columns": ["signing_month", "n"],
            "rows": [
                {"signing_month": "2026-01-01", "n": 23558},
                {"signing_month": "2026-02-01", "n": 1075},
            ],
            "row_count": 2,
            "bytes_billed": 10_485_760,
        }
    )

    router = HybridQueryRouter(genai_client=mock_genai, analytics_sql_fn=sql_fn)
    res = router.ask("Evolución mensual de contratos en 2026")

    assert res.chart is not None
    assert res.chart.type == "line"
    assert res.chart.x_axis == "signing_month"


def test_router_hybrid_route_combines_semantic_and_sql():
    mock_genai = MagicMock()
    mock_genai.models.generate_content.side_effect = [
        _make_gemini_response(
            function_calls=[
                ("search_contracts_semantic", {"query": "salud hospitalaria"}),
                ("run_analytics_sql", {"sql": "SELECT department, COUNT(*) AS total FROM gold.contracts GROUP BY 1"}),
            ]
        ),
        _make_gemini_response(text="Análisis híbrido completado."),
    ]
    semantic_fn = MagicMock(
        return_value={
            "matches": [
                {
                    "record_id": "CO1.PCCNTR.9",
                    "entity_name": "HOSPITAL GENERAL",
                    "provider_name": "MEDICOS SAS",
                    "department": "ANTIOQUIA",
                    "signing_date": "2026-06-01",
                    "contract_value": 50000000.0,
                    "contract_object": "Dotación hospitalaria",
                    "process_url": "https://community.secop.gov.co/9",
                    "distance": 0.12,
                }
            ],
            "total_matches": 1,
            "bytes_billed": 40_000_000,
            "filters": {},
        }
    )
    sql_fn = MagicMock(
        return_value={
            "sql": "SELECT department, COUNT(*) AS total FROM `lupacop-data`.gold.contracts GROUP BY 1 LIMIT 100",
            "columns": ["department", "total"],
            "rows": [
                {"department": "ANTIOQUIA", "total": 5140},
                {"department": "VALLE DEL CAUCA", "total": 5499},
            ],
            "row_count": 2,
            "bytes_billed": 10_485_760,
        }
    )

    router = HybridQueryRouter(genai_client=mock_genai, semantic_search_fn=semantic_fn, analytics_sql_fn=sql_fn)
    res = router.ask("Ejemplos de contratos hospitalarios y conteo por departamento")

    assert res.metadata.route == "hybrid"
    assert res.metadata.bytes_billed == 50_485_760
    assert len(res.sources) == 1
    assert res.chart is not None and res.chart.type == "bar"


def test_router_general_route_without_tools():
    mock_genai = MagicMock()
    mock_genai.models.generate_content.return_value = _make_gemini_response(
        text="LupaCop analiza contratos públicos de SECOP II."
    )
    router = HybridQueryRouter(genai_client=mock_genai)
    res = router.ask("¿Qué es LupaCop?")

    assert res.metadata.route == "general"
    assert res.metadata.tool_calls == []
    assert res.metadata.bytes_billed == 0
    assert res.chart is None


def test_router_retries_sql_on_validation_error():
    mock_genai = MagicMock()
    mock_genai.models.generate_content.side_effect = [
        _make_gemini_response(function_calls=[("run_analytics_sql", {"sql": "SELECT * FROM raw.contracts"})]),
        _make_gemini_response(
            function_calls=[("run_analytics_sql", {"sql": "SELECT COUNT(*) AS n FROM gold.contracts"})]
        ),
        _make_gemini_response(text="Hay 275,100 contratos."),
    ]
    sql_fn = MagicMock(
        side_effect=[
            SQLValidationError("Access to table 'raw.contracts' is forbidden."),
            {
                "sql": "SELECT COUNT(*) AS n FROM `lupacop-data`.gold.contracts LIMIT 100",
                "columns": ["n"],
                "rows": [{"n": 275100}],
                "row_count": 1,
                "bytes_billed": 10_485_760,
            },
        ]
    )

    router = HybridQueryRouter(genai_client=mock_genai, analytics_sql_fn=sql_fn)
    res = router.ask("¿Cuántos contratos hay en total?")

    assert sql_fn.call_count == 2
    assert res.metadata.route == "sql"
    assert len(res.metadata.sql_queries) == 1
    assert res.chart is None  # Single scalar row needs no chart.


def test_router_respects_max_turns_and_summarizes():
    mock_genai = MagicMock()
    mock_genai.models.generate_content.side_effect = [
        _make_gemini_response(function_calls=[("search_contracts_semantic", {"query": "uno"})]),
        _make_gemini_response(function_calls=[("search_contracts_semantic", {"query": "dos"})]),
        _make_gemini_response(text="Resumen tras alcanzar el límite de iteraciones."),
    ]
    semantic_fn = MagicMock(return_value={"matches": [], "total_matches": 0, "bytes_billed": 0, "filters": {}})

    router = HybridQueryRouter(genai_client=mock_genai, semantic_search_fn=semantic_fn, max_turns=2)
    res = router.ask("Consulta compleja")

    assert mock_genai.models.generate_content.call_count == 3
    assert "Resumen" in res.answer


def test_router_rejects_empty_question():
    router = HybridQueryRouter(genai_client=MagicMock())
    with pytest.raises(ValueError, match="empty"):
        router.ask("   ")


def test_infer_chart_spec_handles_empty_and_scalar():
    assert infer_chart_spec([]) is None
    assert infer_chart_spec([{"total_contracts": 275100}]) is None


def test_router_defaults_to_minimal_thinking_level():
    mock_genai = MagicMock()
    mock_genai.models.generate_content.return_value = _make_gemini_response(text="Respuesta rápida.")
    router = HybridQueryRouter(genai_client=mock_genai)
    router.ask("¿Qué es SECOP II?")

    cfg = mock_genai.models.generate_content.call_args.kwargs["config"]
    assert cfg.thinking_config is not None
    assert str(cfg.thinking_config.thinking_level).endswith("MINIMAL")


def test_router_retries_transient_gemini_503_with_backoff():
    sleeps: list[float] = []
    mock_genai = MagicMock()
    mock_genai.models.generate_content.side_effect = [
        genai_errors.ServerError(503, {"error": {"message": "high demand"}}),
        genai_errors.ServerError(503, {"error": {"message": "high demand"}}),
        _make_gemini_response(text="Recuperado tras pico de demanda."),
    ]
    router = HybridQueryRouter(
        genai_client=mock_genai,
        max_llm_retries=2,
        llm_retry_base_delay=1.0,
        sleep_fn=sleeps.append,
    )
    res = router.ask("¿Qué es SECOP II?")
    assert res.answer == "Recuperado tras pico de demanda."
    assert mock_genai.models.generate_content.call_count == 3
    assert sleeps == [1.0, 2.0]


def test_router_raises_gemini_unavailable_after_exhausting_retries():
    sleeps: list[float] = []
    mock_genai = MagicMock()
    mock_genai.models.generate_content.side_effect = genai_errors.ServerError(
        503, {"error": {"message": "still overloaded"}}
    )
    router = HybridQueryRouter(
        genai_client=mock_genai,
        max_llm_retries=2,
        llm_retry_base_delay=1.0,
        sleep_fn=sleeps.append,
    )
    with pytest.raises(GeminiUnavailableError, match="alta demanda temporal"):
        router.ask("¿Qué es SECOP II?")
    assert mock_genai.models.generate_content.call_count == 3
    assert sleeps == [1.0, 2.0]
