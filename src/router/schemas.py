from typing import Any, Literal

from pydantic import BaseModel, Field


class SourceReference(BaseModel):
    """Verifiable SECOP II contract reference backing an answer."""

    record_id: str
    process_url: str | None = None
    entity_name: str | None = None
    provider_name: str | None = None
    department: str | None = None
    signing_date: str | None = None
    contract_value: float | None = None
    contract_object: str | None = None


class ChartSeries(BaseModel):
    """Metric series configuration for frontend chart rendering."""

    key: str
    label: str


class ChartSpec(BaseModel):
    """Declarative visualization specification inferred from query results."""

    type: Literal["bar", "line", "table"]
    title: str
    x_axis: str | None = None
    y_axis: str | None = None
    series: list[ChartSeries] = Field(default_factory=list)


class ExecutionMetadata(BaseModel):
    """Observability and cost metadata for an /ask execution."""

    route: Literal["semantic", "sql", "hybrid", "general"]
    sql_queries: list[str] = Field(default_factory=list)
    bytes_billed: int = 0
    tool_calls: list[str] = Field(default_factory=list)
    latency_ms: int = 0
    cached: bool = False
    cached_at: str | None = None
    query_id: str | None = None


class AskResponse(BaseModel):
    """Structured response payload returned by the LupaCop hybrid router."""

    question: str
    answer: str
    sources: list[SourceReference] = Field(default_factory=list)
    table: list[dict[str, Any]] = Field(default_factory=list)
    chart: ChartSpec | None = None
    metadata: ExecutionMetadata
