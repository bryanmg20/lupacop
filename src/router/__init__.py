"""Gemini Flash hybrid query router combining VECTOR_SEARCH and Safe Text-to-SQL."""

from src.router.agent import DEFAULT_GEMINI_MODEL, HybridQueryRouter, get_genai_client
from src.router.charts import infer_chart_spec
from src.router.schemas import (
    AskResponse,
    ChartSeries,
    ChartSpec,
    ExecutionMetadata,
    SourceReference,
)

__all__ = [
    "AskResponse",
    "ChartSeries",
    "ChartSpec",
    "DEFAULT_GEMINI_MODEL",
    "ExecutionMetadata",
    "HybridQueryRouter",
    "SourceReference",
    "get_genai_client",
    "infer_chart_spec",
]
