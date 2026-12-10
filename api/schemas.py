from typing import Literal

from pydantic import BaseModel, Field, model_validator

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


FeedbackVote = Literal["up", "down", "general"]


class FeedbackRequest(BaseModel):
    """Per-answer vote (up/down) or general site feedback payload."""

    query_id: str | None = Field(default=None, min_length=1, max_length=128)
    vote: FeedbackVote
    comment: str | None = Field(default=None, max_length=500)

    @model_validator(mode="after")
    def _validate_vote_requirements(self) -> "FeedbackRequest":
        self.query_id = self.query_id.strip() if self.query_id else None
        if not self.query_id:
            self.query_id = None

        self.comment = self.comment.strip() if self.comment else None
        if not self.comment:
            self.comment = None

        if self.vote in ("up", "down") and not self.query_id:
            raise ValueError("query_id is required for 'up' or 'down' votes.")
        if self.vote == "general" and (not self.comment or len(self.comment) < 3):
            raise ValueError("comment must be at least 3 characters for general feedback.")
        return self


class FeedbackResponse(BaseModel):
    """Confirmation payload returned by ``POST /feedback``."""

    status: Literal["recorded"] = "recorded"
    feedback_id: str
    query_id: str | None = None
    vote: FeedbackVote


__all__ = [
    "AskRequest",
    "AskResponse",
    "ChartSeries",
    "ChartSpec",
    "ExecutionMetadata",
    "FeedbackRequest",
    "FeedbackResponse",
    "FeedbackVote",
    "HealthResponse",
    "SourceReference",
]
