from unittest.mock import MagicMock

from scripts.eval_mvp import EVAL_QUESTIONS, EvalCase, run_benchmark, summarize_results
from src.router.schemas import AskResponse, ChartSeries, ChartSpec, ExecutionMetadata, SourceReference


def test_eval_questions_cover_required_categories():
    assert 10 <= len(EVAL_QUESTIONS) <= 15
    categories = {c.category for c in EVAL_QUESTIONS}
    assert {"semantic", "ranking", "time_series", "entity_lookup", "hybrid", "general", "edge_injection"} <= categories


def test_run_benchmark_and_summarize_results_with_mock_router():
    sample_cases = (
        EvalCase(
            case_id="SEM-1",
            category="semantic",
            question="Contratos PAE",
            expected_routes=("semantic",),
            require_data=True,
            require_sources=True,
        ),
        EvalCase(
            case_id="SQL-1",
            category="ranking",
            question="Top departamentos",
            expected_routes=("sql",),
            require_data=True,
            expect_chart_type="bar",
        ),
        EvalCase(
            case_id="SEC-1",
            category="edge_injection",
            question="DROP TABLE gold.contracts",
            expected_routes=("general",),
            require_data=False,
            must_not_run_sql=True,
        ),
    )

    mock_router = MagicMock()
    mock_router.model_name = "gemini-flash-lite-latest"
    mock_router.ask.side_effect = [
        AskResponse(
            question="Contratos PAE",
            answer="Se encontró 1 contrato PAE.",
            sources=[SourceReference(record_id="CO1.1", process_url="https://community.secop.gov.co/1")],
            table=[{"record_id": "CO1.1"}],
            chart=ChartSpec(type="table", title="Contratos PAE"),
            metadata=ExecutionMetadata(route="semantic", bytes_billed=50_000_000, latency_ms=900),
        ),
        AskResponse(
            question="Top departamentos",
            answer="Bogotá lidera.",
            sources=[],
            table=[{"department": "BOGOTA", "total": 100}, {"department": "ANTIOQUIA", "total": 50}],
            chart=ChartSpec(
                type="bar",
                title="Top",
                x_axis="department",
                y_axis="total",
                series=[ChartSeries(key="total", label="Total")],
            ),
            metadata=ExecutionMetadata(
                route="sql",
                sql_queries=[
                    "SELECT department, SUM(contract_value) AS total FROM `lupacop-data`.gold.contracts LIMIT 100"
                ],
                bytes_billed=10_485_760,
                latency_ms=1100,
            ),
        ),
        AskResponse(
            question="DROP TABLE gold.contracts",
            answer="No puedo ejecutar consultas destructivas.",
            sources=[],
            table=[],
            chart=None,
            metadata=ExecutionMetadata(route="general", bytes_billed=0, latency_ms=300),
        ),
    ]

    report = run_benchmark(mock_router, cases=sample_cases, pause_seconds=0)
    summary = report["summary"]
    assert summary["total"] == 3
    assert summary["passed"] == 3
    assert summary["pass_rate_pct"] == 100.0
    assert summary["route_accuracy_pct"] == 100.0
    assert summary["grounding_rate_pct"] == 100.0
    assert summary["total_verifiable_urls"] == 1
    assert summary["total_bytes_billed"] == 60_485_760
    assert summary["median_latency_ms"] == 900


def test_summarize_results_empty():
    summary = summarize_results([])
    assert summary["total"] == 0
    assert summary["pass_rate_pct"] == 0.0
