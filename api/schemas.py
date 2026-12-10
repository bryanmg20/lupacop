from typing import Literal

from pydantic import BaseModel, Field

from src.router.schemas import (
    AskResponse,
    ChartSeries,
    ChartSpec,
    ExecutionMetadata,
    SourceReference,
)


class HealthResponse(BaseModel):
    """Health and readiness status for the FastAPI service."""

    status: Literal["ok", "degraded"]
    model_loaded: bool
    embedding_model: str
    router_ready: bool
    contracts_count: int | None = None
    detail: str | None = None


class AskRequest(BaseModel):
    """Natural-language procurement question payload."""

    question: str = Field(..., min_length=3, max_length=1000)
    bypass_cache: bool = False


__all__ = [
    "AskRequest",
    "AskResponse",
    "ChartSeries",
    "ChartSpec",
    "ExecutionMetadata",
    "HealthResponse",
    "SourceReference",
]
