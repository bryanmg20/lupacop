"""Burst rate limiting and daily query/BigQuery-byte quotas for LupaCop API."""

from __future__ import annotations

import hashlib
import logging
import threading
import time
from abc import ABC, abstractmethod
from collections import defaultdict, deque
from collections.abc import Callable
from dataclasses import dataclass, field, replace
from datetime import datetime, timedelta, timezone, tzinfo
from datetime import time as dt_time
from typing import Any, Literal
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from fastapi import HTTPException, Request, status

from api.config import Settings

logger = logging.getLogger(__name__)

QuotaScope = Literal["burst", "daily_ip", "daily_global", "daily_bytes"]

_QUOTA_ERROR_MESSAGES: dict[str, str] = {
    "daily_ip": (
        "Daily query limit reached for this IP. Cached queries remain available; quota resets at 00:00 America/Bogota."
    ),
    "daily_global": (
        "Daily global query quota reached. Cached queries remain available; quota resets at 00:00 America/Bogota."
    ),
    "daily_bytes": (
        "Daily BigQuery scan budget reached. Cached queries remain available; budget resets at 00:00 America/Bogota."
    ),
}


def _resolve_timezone(tz_name: str) -> tzinfo:
    try:
        return ZoneInfo(tz_name)
    except ZoneInfoNotFoundError:
        if tz_name == "America/Bogota":
            return timezone(timedelta(hours=-5))
        return timezone.utc


def _utc_now(now_fn: Callable[[], datetime] | None = None) -> datetime:
    dt = now_fn() if now_fn is not None else datetime.now(timezone.utc)
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def get_quota_day_window(
    tz_name: str = "America/Bogota",
    now_fn: Callable[[], datetime] | None = None,
) -> tuple[str, int, int]:
    """Return ``(day_key, retry_after_seconds, reset_epoch_unix)`` for local midnight reset."""
    tz = _resolve_timezone(tz_name)
    local_now = _utc_now(now_fn).astimezone(tz)
    next_midnight = datetime.combine(local_now.date() + timedelta(days=1), dt_time.min, tzinfo=tz)
    retry_after = max(1, int((next_midnight - local_now).total_seconds()) + 1)
    reset_epoch = int(next_midnight.timestamp())
    return local_now.date().isoformat(), retry_after, reset_epoch


def extract_client_ip(request: Request, *, trusted_proxy_hops: int = 1) -> str:
    """Extract the untrusted client IP behind ``trusted_proxy_hops`` reverse proxies."""
    if trusted_proxy_hops > 0:
        forwarded_for = request.headers.get("x-forwarded-for", "")
        if forwarded_for:
            ips = [part.strip() for part in forwarded_for.split(",") if part.strip()]
            if ips:
                return ips[max(0, len(ips) - trusted_proxy_hops)]
    if request.client and request.client.host:
        return request.client.host
    return "unknown"


def _hash_client_ip(client_ip: str) -> str:
    return hashlib.sha256(client_ip.encode("utf-8")).hexdigest()[:32]


def _compute_remaining_queries(ip_limit: int, global_limit: int, ip_used: int, global_used: int) -> tuple[int, int]:
    """Return ``(limit_header_value, remaining_header_value)`` after a query slot reservation."""
    if ip_limit > 0 and global_limit > 0:
        return ip_limit, max(0, min(ip_limit - ip_used, global_limit - global_used))
    if ip_limit > 0:
        return ip_limit, max(0, ip_limit - ip_used)
    if global_limit > 0:
        return global_limit, max(0, global_limit - global_used)
    return 0, 0


class RateLimiter:
    """In-memory sliding-window per-IP burst rate limiter for FastAPI endpoints."""

    def __init__(
        self,
        max_requests: int = 30,
        window_seconds: int = 60,
        *,
        trusted_proxy_hops: int = 1,
        time_fn: Callable[[], float] = time.monotonic,
        wall_time_fn: Callable[[], float] = time.time,
    ) -> None:
        if max_requests <= 0 or window_seconds <= 0:
            raise ValueError("max_requests and window_seconds must be positive.")
        self.max_requests = max_requests
        self.window_seconds = window_seconds
        self.trusted_proxy_hops = max(0, trusted_proxy_hops)
        self._time_fn = time_fn
        self._wall_time_fn = wall_time_fn
        self._hits: dict[str, deque[float]] = defaultdict(deque)
        self._lock = threading.Lock()

    @staticmethod
    def extract_client_ip(request: Request, trusted_proxy_hops: int = 1) -> str:
        """Delegate to module-level proxy-safe client IP extraction."""
        return extract_client_ip(request, trusted_proxy_hops=trusted_proxy_hops)

    def check(self, request: Request) -> dict[str, str]:
        """Enforce the per-minute burst limit and return rate-limit headers."""
        client_ip = extract_client_ip(request, trusted_proxy_hops=self.trusted_proxy_hops)
        now = self._time_fn()
        cutoff = now - self.window_seconds

        with self._lock:
            bucket = self._hits[client_ip]
            while bucket and bucket[0] <= cutoff:
                bucket.popleft()

            if len(bucket) >= self.max_requests:
                retry_after = max(1, int(bucket[0] + self.window_seconds - now) + 1)
                reset_epoch = int(self._wall_time_fn() + retry_after)
                raise HTTPException(
                    status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                    detail="Rate limit exceeded. Please retry later.",
                    headers={
                        "Retry-After": str(retry_after),
                        "X-RateLimit-Scope": "burst",
                        "X-RateLimit-Limit": str(self.max_requests),
                        "X-RateLimit-Remaining": "0",
                        "X-RateLimit-Reset": str(reset_epoch),
                    },
                )

            bucket.append(now)
            remaining = max(0, self.max_requests - len(bucket))
            reset_epoch = int(self._wall_time_fn() + self.window_seconds)
            return {
                "X-RateLimit-Limit": str(self.max_requests),
                "X-RateLimit-Remaining": str(remaining),
                "X-RateLimit-Reset": str(reset_epoch),
            }


@dataclass(frozen=True)
class DailyQuotaDecision:
    """Result of checking and reserving a daily query quota slot."""

    allowed: bool
    scope: QuotaScope | None = None
    day_key: str = ""
    retry_after: int = 0
    reset_epoch: int = 0
    limit: int = 0
    remaining: int = 0
    ip_used: int = 0
    global_used: int = 0
    bytes_used: int = 0


class DailyQuotaStore(ABC):
    """Abstract persistent/in-memory store for daily query & BigQuery byte counters."""

    @abstractmethod
    def try_consume_query(
        self,
        *,
        day_key: str,
        client_ip_hash: str,
        ip_limit: int,
        global_limit: int,
        bytes_limit: int,
    ) -> DailyQuotaDecision:
        """Atomically verify daily caps and reserve one live query slot."""

    @abstractmethod
    def record_bytes(self, *, day_key: str, bytes_billed: int) -> int:
        """Add ``bytes_billed`` to the daily global byte counter and return the new total."""

    @abstractmethod
    def release_query(self, *, day_key: str, client_ip_hash: str) -> None:
        """Best-effort refund of a reserved query slot when router execution fails."""


@dataclass
class _DayCounters:
    global_queries: int = 0
    global_bytes: int = 0
    ip_queries: dict[str, int] = field(default_factory=lambda: defaultdict(int))


def _evaluate_quota_decision(
    *,
    day_key: str,
    ip_used: int,
    global_used: int,
    bytes_used: int,
    ip_limit: int,
    global_limit: int,
    bytes_limit: int,
) -> DailyQuotaDecision:
    if bytes_limit > 0 and bytes_used >= bytes_limit:
        return DailyQuotaDecision(
            allowed=False,
            scope="daily_bytes",
            day_key=day_key,
            limit=bytes_limit,
            remaining=0,
            ip_used=ip_used,
            global_used=global_used,
            bytes_used=bytes_used,
        )
    if global_limit > 0 and global_used >= global_limit:
        return DailyQuotaDecision(
            allowed=False,
            scope="daily_global",
            day_key=day_key,
            limit=global_limit,
            remaining=0,
            ip_used=ip_used,
            global_used=global_used,
            bytes_used=bytes_used,
        )
    if ip_limit > 0 and ip_used >= ip_limit:
        return DailyQuotaDecision(
            allowed=False,
            scope="daily_ip",
            day_key=day_key,
            limit=ip_limit,
            remaining=0,
            ip_used=ip_used,
            global_used=global_used,
            bytes_used=bytes_used,
        )

    new_ip_used = ip_used + 1
    new_global_used = global_used + 1
    limit_val, remaining = _compute_remaining_queries(ip_limit, global_limit, new_ip_used, new_global_used)
    return DailyQuotaDecision(
        allowed=True,
        day_key=day_key,
        limit=limit_val,
        remaining=remaining,
        ip_used=new_ip_used,
        global_used=new_global_used,
        bytes_used=bytes_used,
    )


class InMemoryDailyQuotaStore(DailyQuotaStore):
    """Thread-safe in-memory daily quota store for local development and tests."""

    def __init__(self) -> None:
        self._days: dict[str, _DayCounters] = {}
        self._lock = threading.Lock()

    def _get_or_create_day(self, day_key: str) -> _DayCounters:
        state = self._days.get(day_key)
        if state is None:
            state = _DayCounters()
            self._days[day_key] = state
            if len(self._days) > 2:
                stale_keys = sorted(k for k in self._days if k != day_key)[:-1]
                for stale in stale_keys:
                    del self._days[stale]
        return state

    def try_consume_query(
        self,
        *,
        day_key: str,
        client_ip_hash: str,
        ip_limit: int,
        global_limit: int,
        bytes_limit: int,
    ) -> DailyQuotaDecision:
        with self._lock:
            state = self._get_or_create_day(day_key)
            decision = _evaluate_quota_decision(
                day_key=day_key,
                ip_used=state.ip_queries[client_ip_hash],
                global_used=state.global_queries,
                bytes_used=state.global_bytes,
                ip_limit=ip_limit,
                global_limit=global_limit,
                bytes_limit=bytes_limit,
            )
            if decision.allowed:
                state.global_queries = decision.global_used
                state.ip_queries[client_ip_hash] = decision.ip_used
            return decision

    def record_bytes(self, *, day_key: str, bytes_billed: int) -> int:
        delta = max(0, int(bytes_billed))
        with self._lock:
            state = self._get_or_create_day(day_key)
            state.global_bytes += delta
            return state.global_bytes

    def release_query(self, *, day_key: str, client_ip_hash: str) -> None:
        with self._lock:
            state = self._days.get(day_key)
            if state is None:
                return
            state.global_queries = max(0, state.global_queries - 1)
            if client_ip_hash in state.ip_queries:
                state.ip_queries[client_ip_hash] = max(0, state.ip_queries[client_ip_hash] - 1)


class FirestoreDailyQuotaStore(DailyQuotaStore):
    """Shared Firestore-backed daily quota store for Cloud Run deployments."""

    def __init__(
        self,
        *,
        project_id: str,
        collection: str = "daily_quotas",
        client: Any | None = None,
        now_fn: Callable[[], datetime] | None = None,
    ) -> None:
        self._firestore_module: Any | None = None
        if client is None:
            from google.cloud import firestore  # Lazy import so local dev works without firestore installed.

            client = firestore.Client(project=project_id)
            self._firestore_module = firestore

        self._client = client
        self._collection = client.collection(collection)
        self._now_fn = now_fn

    def _expire_at(self) -> datetime:
        return _utc_now(self._now_fn) + timedelta(days=7)

    @staticmethod
    def _global_doc_id(day_key: str) -> str:
        return f"{day_key}__global"

    @staticmethod
    def _ip_doc_id(day_key: str, client_ip_hash: str) -> str:
        return f"{day_key}__ip__{client_ip_hash}"

    @staticmethod
    def _read_doc(doc_ref: Any, tx: Any | None) -> dict[str, Any]:
        snap = doc_ref.get(transaction=tx) if tx is not None else doc_ref.get()
        return (snap.to_dict() or {}) if snap.exists else {}

    @staticmethod
    def _write_doc(doc_ref: Any, payload: dict[str, Any], tx: Any | None) -> None:
        if tx is not None:
            tx.set(doc_ref, payload)
        else:
            doc_ref.set(payload)

    def try_consume_query(
        self,
        *,
        day_key: str,
        client_ip_hash: str,
        ip_limit: int,
        global_limit: int,
        bytes_limit: int,
    ) -> DailyQuotaDecision:
        global_ref = self._collection.document(self._global_doc_id(day_key))
        ip_ref = self._collection.document(self._ip_doc_id(day_key, client_ip_hash))
        expire_at = self._expire_at()

        def _apply(tx: Any | None) -> DailyQuotaDecision:
            global_data = self._read_doc(global_ref, tx)
            ip_data = self._read_doc(ip_ref, tx)
            global_used = int(global_data.get("queries", 0))
            bytes_used = int(global_data.get("bytes_billed", 0))
            ip_used = int(ip_data.get("queries", 0))

            decision = _evaluate_quota_decision(
                day_key=day_key,
                ip_used=ip_used,
                global_used=global_used,
                bytes_used=bytes_used,
                ip_limit=ip_limit,
                global_limit=global_limit,
                bytes_limit=bytes_limit,
            )
            if decision.allowed:
                self._write_doc(
                    global_ref,
                    {
                        "day_key": day_key,
                        "queries": decision.global_used,
                        "bytes_billed": bytes_used,
                        "expire_at_ts": expire_at,
                    },
                    tx,
                )
                self._write_doc(
                    ip_ref,
                    {
                        "day_key": day_key,
                        "queries": decision.ip_used,
                        "expire_at_ts": expire_at,
                    },
                    tx,
                )
            return decision

        if self._firestore_module is None:
            return _apply(None)

        tx_wrapper = self._firestore_module.transactional(_apply)
        return tx_wrapper(self._client.transaction())

    def record_bytes(self, *, day_key: str, bytes_billed: int) -> int:
        delta = max(0, int(bytes_billed))
        global_ref = self._collection.document(self._global_doc_id(day_key))
        expire_at = self._expire_at()

        def _apply(tx: Any | None) -> int:
            data = self._read_doc(global_ref, tx)
            new_total = int(data.get("bytes_billed", 0)) + delta
            self._write_doc(
                global_ref,
                {
                    "day_key": day_key,
                    "queries": int(data.get("queries", 0)),
                    "bytes_billed": new_total,
                    "expire_at_ts": expire_at,
                },
                tx,
            )
            return new_total

        if self._firestore_module is None:
            return _apply(None)

        tx_wrapper = self._firestore_module.transactional(_apply)
        return tx_wrapper(self._client.transaction())

    def release_query(self, *, day_key: str, client_ip_hash: str) -> None:
        global_ref = self._collection.document(self._global_doc_id(day_key))
        ip_ref = self._collection.document(self._ip_doc_id(day_key, client_ip_hash))
        expire_at = self._expire_at()

        def _apply(tx: Any | None) -> None:
            global_data = self._read_doc(global_ref, tx)
            ip_data = self._read_doc(ip_ref, tx)
            if global_data:
                self._write_doc(
                    global_ref,
                    {
                        "day_key": day_key,
                        "queries": max(0, int(global_data.get("queries", 0)) - 1),
                        "bytes_billed": int(global_data.get("bytes_billed", 0)),
                        "expire_at_ts": expire_at,
                    },
                    tx,
                )
            if ip_data:
                self._write_doc(
                    ip_ref,
                    {
                        "day_key": day_key,
                        "queries": max(0, int(ip_data.get("queries", 0)) - 1),
                        "expire_at_ts": expire_at,
                    },
                    tx,
                )

        if self._firestore_module is None:
            _apply(None)
            return

        tx_wrapper = self._firestore_module.transactional(_apply)
        tx_wrapper(self._client.transaction())


class DailyQuotaManager:
    """Enforces daily per-IP, global query count, and global BigQuery bytes budgets."""

    def __init__(
        self,
        *,
        store: DailyQuotaStore,
        ip_limit: int = 20,
        global_limit: int = 300,
        bytes_limit: int = 26_843_545_600,
        timezone_name: str = "America/Bogota",
        trusted_proxy_hops: int = 1,
        now_fn: Callable[[], datetime] | None = None,
    ) -> None:
        self._store = store
        self.ip_limit = ip_limit
        self.global_limit = global_limit
        self.bytes_limit = bytes_limit
        self.timezone_name = timezone_name
        self.trusted_proxy_hops = max(0, trusted_proxy_hops)
        self._now_fn = now_fn

    def _client_ip_hash(self, request: Request) -> str:
        return _hash_client_ip(extract_client_ip(request, trusted_proxy_hops=self.trusted_proxy_hops))

    def consume_or_raise(self, request: Request) -> DailyQuotaDecision:
        """Reserve a daily query slot or raise HTTP 429 with structured quota headers."""
        day_key, retry_after, reset_epoch = get_quota_day_window(self.timezone_name, self._now_fn)
        decision = self._store.try_consume_query(
            day_key=day_key,
            client_ip_hash=self._client_ip_hash(request),
            ip_limit=self.ip_limit,
            global_limit=self.global_limit,
            bytes_limit=self.bytes_limit,
        )
        decision = replace(decision, retry_after=retry_after, reset_epoch=reset_epoch)
        if not decision.allowed:
            scope = decision.scope or "daily_global"
            detail = _QUOTA_ERROR_MESSAGES.get(scope, _QUOTA_ERROR_MESSAGES["daily_global"])
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail=detail,
                headers={
                    "Retry-After": str(retry_after),
                    "X-RateLimit-Scope": scope,
                    "X-RateLimit-Limit": str(decision.limit),
                    "X-RateLimit-Remaining": "0",
                    "X-RateLimit-Reset": str(reset_epoch),
                },
            )
        return decision

    def record_bytes(self, *, day_key: str, bytes_billed: int) -> None:
        """Accumulate actual BigQuery ``bytes_billed`` for the given quota day."""
        if bytes_billed > 0:
            self._store.record_bytes(day_key=day_key, bytes_billed=bytes_billed)

    def release_query(self, request: Request, *, day_key: str) -> None:
        """Release a reserved slot if query execution failed before completion."""
        self._store.release_query(day_key=day_key, client_ip_hash=self._client_ip_hash(request))

    def build_response_headers(self, decision: DailyQuotaDecision) -> dict[str, str]:
        """Build quota observability headers for successful uncached ``/ask`` responses."""
        headers = {
            "X-RateLimit-Remaining": str(decision.remaining),
            "X-RateLimit-Reset": str(decision.reset_epoch),
        }
        if decision.limit > 0:
            headers["X-RateLimit-Limit"] = str(decision.limit)
        return headers


def build_daily_quota_manager(settings: Settings) -> DailyQuotaManager | None:
    """Build the configured ``DailyQuotaManager``, falling back safely to in-memory storage."""
    if settings.daily_limit_per_ip <= 0 and settings.daily_global_limit <= 0 and settings.daily_global_bytes_limit <= 0:
        return None

    store: DailyQuotaStore
    backend = (settings.quota_backend or "memory").strip().lower()
    if backend == "firestore":
        try:
            store = FirestoreDailyQuotaStore(
                project_id=settings.gcp_project_id,
                collection=settings.firestore_quota_collection,
            )
        except Exception as exc:
            logger.warning(
                "Could not initialize FirestoreDailyQuotaStore (%s); falling back to InMemoryDailyQuotaStore.",
                exc,
            )
            store = InMemoryDailyQuotaStore()
    else:
        if backend != "memory":
            logger.warning("Unknown QUOTA_BACKEND=%r; falling back to InMemoryDailyQuotaStore.", settings.quota_backend)
        store = InMemoryDailyQuotaStore()

    return DailyQuotaManager(
        store=store,
        ip_limit=settings.daily_limit_per_ip,
        global_limit=settings.daily_global_limit,
        bytes_limit=settings.daily_global_bytes_limit,
        timezone_name=settings.quota_timezone,
        trusted_proxy_hops=settings.trusted_proxy_hops,
    )
