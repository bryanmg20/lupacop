"""Anonymous query telemetry, returning-visitor hashing, and fail-safe logging sinks."""

from __future__ import annotations

import hashlib
import logging
import threading
import uuid
from abc import ABC, abstractmethod
from collections import deque
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, Literal

from google.cloud import bigquery

from api.config import Settings
from src.bq_client import get_bq_client

logger = logging.getLogger(__name__)

TelemetryStatus = Literal["ok", "error", "rate_limited"]

_MAX_VISITOR_TOKEN_LEN = 128

QUERY_LOGS_SCHEMA: list[bigquery.SchemaField] = [
    bigquery.SchemaField("query_id", "STRING", mode="REQUIRED"),
    bigquery.SchemaField("visitor_id_hash", "STRING", mode="NULLABLE"),
    bigquery.SchemaField("question", "STRING", mode="REQUIRED"),
    bigquery.SchemaField("route", "STRING", mode="NULLABLE"),
    bigquery.SchemaField("row_count", "INT64", mode="REQUIRED"),
    bigquery.SchemaField("cached", "BOOL", mode="REQUIRED"),
    bigquery.SchemaField("latency_ms", "INT64", mode="REQUIRED"),
    bigquery.SchemaField("status", "STRING", mode="REQUIRED"),
    bigquery.SchemaField("error_code", "STRING", mode="NULLABLE"),
    bigquery.SchemaField("created_at", "TIMESTAMP", mode="REQUIRED"),
]


def utc_now_iso(now_fn: Callable[[], datetime] | None = None) -> str:
    """Return an ISO-8601 UTC timestamp string ending in ``Z``."""
    dt = now_fn() if now_fn is not None else datetime.now(timezone.utc)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    else:
        dt = dt.astimezone(timezone.utc)
    return dt.isoformat().replace("+00:00", "Z")


def generate_query_id() -> str:
    """Generate a unique UUID string identifying a single ``/ask`` response."""
    return str(uuid.uuid4())


def hash_visitor_id(raw_visitor_id: str | None, *, salt: str = "") -> str | None:
    """Return a salted SHA-256 hex digest of a client-generated anonymous visitor token."""
    if raw_visitor_id is None:
        return None
    cleaned = raw_visitor_id.strip()[:_MAX_VISITOR_TOKEN_LEN]
    if not cleaned:
        return None
    return hashlib.sha256(f"{salt}:{cleaned}".encode("utf-8")).hexdigest()


@dataclass(frozen=True)
class QueryLogEvent:
    """Structured anonymous telemetry record (strictly free of raw IPs or PII)."""

    query_id: str
    visitor_id_hash: str | None
    question: str
    route: str | None
    row_count: int
    cached: bool
    latency_ms: int
    status: TelemetryStatus
    error_code: str | None
    created_at: str

    def to_row(self) -> dict[str, Any]:
        """Serialize to a BigQuery-compatible JSON row dictionary."""
        return {
            "query_id": self.query_id,
            "visitor_id_hash": self.visitor_id_hash,
            "question": self.question,
            "route": self.route,
            "row_count": int(self.row_count),
            "cached": bool(self.cached),
            "latency_ms": int(self.latency_ms),
            "status": self.status,
            "error_code": self.error_code,
            "created_at": self.created_at,
        }


class QueryLogSink(ABC):
    """Abstract destination for anonymous query telemetry events."""

    @abstractmethod
    def record(self, event: QueryLogEvent) -> None:
        """Persist a single ``QueryLogEvent``."""


class NoOpQueryLogSink(QueryLogSink):
    """No-op sink used when telemetry is disabled or configured as ``noop``."""

    def record(self, event: QueryLogEvent) -> None:  # noqa: ARG002
        return None


class InMemoryQueryLogSink(QueryLogSink):
    """Thread-safe bounded in-memory telemetry sink for local testing."""

    def __init__(self, *, max_entries: int = 1000) -> None:
        self._events: deque[QueryLogEvent] = deque(maxlen=max(1, max_entries))
        self._lock = threading.Lock()

    @property
    def events(self) -> list[QueryLogEvent]:
        """Return a snapshot list of recorded telemetry events."""
        with self._lock:
            return list(self._events)

    def record(self, event: QueryLogEvent) -> None:
        with self._lock:
            self._events.append(event)


class BigQueryQueryLogSink(QueryLogSink):
    """BigQuery streaming sink writing anonymous events to ``raw.query_logs``."""

    def __init__(
        self,
        *,
        project_id: str,
        dataset_id: str = "raw",
        table_id: str = "query_logs",
        bq_client: Any | None = None,
        auto_create_table: bool = True,
    ) -> None:
        self._project_id = project_id
        self._dataset_id = dataset_id
        self._table_id = table_id
        self._table_ref = f"{project_id}.{dataset_id}.{table_id}"
        self._bq_client = bq_client
        self._auto_create_table = auto_create_table
        self._table_ready = False
        self._lock = threading.Lock()

    def set_bq_client(self, bq_client: Any | None) -> None:
        """Attach or replace the BigQuery client after FastAPI startup."""
        with self._lock:
            self._bq_client = bq_client
            self._table_ready = False

    def _get_client(self) -> Any:
        with self._lock:
            if self._bq_client is None:
                self._bq_client = get_bq_client(project_id=self._project_id)
            return self._bq_client

    def _ensure_table(self, client: Any) -> None:
        if not self._auto_create_table:
            return
        with self._lock:
            if self._table_ready:
                return
            table = bigquery.Table(self._table_ref, schema=QUERY_LOGS_SCHEMA)
            table.time_partitioning = bigquery.TimePartitioning(
                type_=bigquery.TimePartitioningType.DAY,
                field="created_at",
            )
            table.clustering_fields = ["status", "visitor_id_hash"]
            client.create_table(table, exists_ok=True)
            self._table_ready = True

    def record(self, event: QueryLogEvent) -> None:
        client = self._get_client()
        self._ensure_table(client)
        errors = client.insert_rows_json(self._table_ref, [event.to_row()])
        if errors:
            logger.warning("BigQuery telemetry insert returned errors for %s: %s", self._table_ref, errors)


def record_event_safely(sink: QueryLogSink | None, event: QueryLogEvent) -> None:
    """Execute ``sink.record(event)`` without letting telemetry errors fail ``/ask``."""
    if sink is None:
        return
    try:
        sink.record(event)
    except Exception as exc:
        logger.warning("Query telemetry recording failed; ignoring: %s", exc)


def build_query_log_sink(settings: Settings, *, bq_client: Any | None = None) -> QueryLogSink:
    """Construct the configured ``QueryLogSink`` with safe fallback to ``NoOpQueryLogSink``."""
    if not settings.telemetry_enabled:
        return NoOpQueryLogSink()

    backend = (settings.telemetry_backend or "noop").strip().lower()
    if backend == "noop":
        return NoOpQueryLogSink()
    if backend == "memory":
        return InMemoryQueryLogSink()
    if backend == "bigquery":
        try:
            return BigQueryQueryLogSink(
                project_id=settings.gcp_project_id,
                dataset_id=settings.telemetry_bq_dataset,
                table_id=settings.telemetry_bq_table,
                bq_client=bq_client,
            )
        except Exception as exc:
            logger.warning("Could not initialize BigQueryQueryLogSink (%s); falling back to NoOpQueryLogSink.", exc)
            return NoOpQueryLogSink()

    logger.warning("Unknown TELEMETRY_BACKEND=%r; falling back to NoOpQueryLogSink.", settings.telemetry_backend)
    return NoOpQueryLogSink()
