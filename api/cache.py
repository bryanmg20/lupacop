"""Backend Level-1 query response cache with TTL and BigQuery freshness invalidation."""

from __future__ import annotations

import hashlib
import logging
import re
import threading
import time
import unicodedata
from abc import ABC, abstractmethod
from collections import OrderedDict
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Any

from api.config import Settings
from src.router.schemas import AskResponse

logger = logging.getLogger(__name__)

_LEADING_PUNCT_RE = re.compile(r"^[¿¡\s]+")
_TRAILING_PUNCT_RE = re.compile(r"[?.!\s]+$")


def _utc_now_iso(now_fn: Callable[[], datetime] | None = None) -> tuple[datetime, str]:
    dt = now_fn() if now_fn is not None else datetime.now(timezone.utc)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    else:
        dt = dt.astimezone(timezone.utc)
    return dt, dt.isoformat().replace("+00:00", "Z")


def normalize_question_for_cache(question: str) -> str:
    """Canonicalize a procurement question for exact Level-1 cache matching.

    Applies NFKD accent stripping, lowercasing, collapsed whitespace, and
    removal of leading ``¿¡`` and trailing ``?.!`` punctuation.
    """
    nfkd = unicodedata.normalize("NFKD", question)
    without_accents = "".join(ch for ch in nfkd if not unicodedata.combining(ch))
    collapsed = " ".join(without_accents.lower().split())
    stripped = _LEADING_PUNCT_RE.sub("", collapsed)
    stripped = _TRAILING_PUNCT_RE.sub("", stripped)
    return " ".join(stripped.split())


def build_cache_key(question: str) -> str:
    """Return the SHA-256 hex digest of a normalized question."""
    normalized = normalize_question_for_cache(question)
    return hashlib.sha256(normalized.encode("utf-8")).hexdigest()


@dataclass(frozen=True)
class CachedResponse:
    """Cache lookup payload returned by ``ResponseCache.get``."""

    response: AskResponse
    cached_at: str
    epoch: str


class ResponseCache(ABC):
    """Abstract interface for backend query response caches."""

    @abstractmethod
    def get(self, key: str, *, epoch: str) -> CachedResponse | None:
        """Retrieve a fresh cached response matching ``key`` and ``epoch``."""

    @abstractmethod
    def set(
        self,
        key: str,
        response: AskResponse,
        *,
        epoch: str,
        ttl_seconds: int | None = None,
    ) -> str:
        """Store ``response`` under ``key`` and ``epoch``; return UTC ``cached_at``."""


@dataclass
class _MemoryEntry:
    response: AskResponse
    cached_at: str
    epoch: str
    expires_at_mono: float


class InMemoryTTLCache(ResponseCache):
    """Thread-safe in-memory LRU + TTL response cache for single-instance/test use."""

    def __init__(
        self,
        *,
        default_ttl_seconds: int = 86400,
        max_entries: int = 512,
        time_fn: Callable[[], float] = time.monotonic,
        now_fn: Callable[[], datetime] | None = None,
    ) -> None:
        self._default_ttl_seconds = default_ttl_seconds
        self._max_entries = max_entries
        self._time_fn = time_fn
        self._now_fn = now_fn
        self._entries: OrderedDict[str, _MemoryEntry] = OrderedDict()
        self._lock = threading.Lock()

    def get(self, key: str, *, epoch: str) -> CachedResponse | None:
        now = self._time_fn()
        with self._lock:
            entry = self._entries.get(key)
            if entry is None:
                return None
            if entry.epoch != epoch or now >= entry.expires_at_mono:
                del self._entries[key]
                return None
            self._entries.move_to_end(key)
            return CachedResponse(
                response=entry.response.model_copy(deep=True),
                cached_at=entry.cached_at,
                epoch=entry.epoch,
            )

    def set(
        self,
        key: str,
        response: AskResponse,
        *,
        epoch: str,
        ttl_seconds: int | None = None,
    ) -> str:
        _, cached_at = _utc_now_iso(self._now_fn)
        effective_ttl = self._default_ttl_seconds if ttl_seconds is None else ttl_seconds
        if effective_ttl <= 0 or self._max_entries <= 0:
            return cached_at

        entry = _MemoryEntry(
            response=response.model_copy(deep=True),
            cached_at=cached_at,
            epoch=epoch,
            expires_at_mono=self._time_fn() + effective_ttl,
        )
        with self._lock:
            if key in self._entries:
                self._entries[key] = entry
                self._entries.move_to_end(key)
            else:
                if len(self._entries) >= self._max_entries:
                    self._entries.popitem(last=False)
                self._entries[key] = entry
        return cached_at


class FirestoreResponseCache(ResponseCache):
    """Shared Firestore-backed response cache for multi-replica Cloud Run deployments."""

    def __init__(
        self,
        *,
        project_id: str,
        collection: str = "query_cache",
        default_ttl_seconds: int = 86400,
        client: Any | None = None,
        time_fn: Callable[[], float] = time.time,
        now_fn: Callable[[], datetime] | None = None,
    ) -> None:
        if client is None:
            from google.cloud import firestore  # Lazy import so local dev works without firestore installed.

            client = firestore.Client(project=project_id)

        self._client = client
        self._collection_name = collection
        self._collection = client.collection(collection)
        self._default_ttl_seconds = default_ttl_seconds
        self._time_fn = time_fn
        self._now_fn = now_fn

    def get(self, key: str, *, epoch: str) -> CachedResponse | None:
        snapshot = self._collection.document(key).get()
        if not snapshot.exists:
            return None

        data = snapshot.to_dict() or {}
        if data.get("epoch") != epoch:
            return None

        expires_at = data.get("expires_at")
        if expires_at is None or float(expires_at) <= self._time_fn():
            return None

        payload_json = data.get("payload_json")
        if not payload_json:
            return None

        parsed = AskResponse.model_validate_json(payload_json)
        return CachedResponse(
            response=parsed,
            cached_at=str(data.get("cached_at", "")),
            epoch=epoch,
        )

    def set(
        self,
        key: str,
        response: AskResponse,
        *,
        epoch: str,
        ttl_seconds: int | None = None,
    ) -> str:
        now_dt, cached_at = _utc_now_iso(self._now_fn)
        effective_ttl = self._default_ttl_seconds if ttl_seconds is None else ttl_seconds
        if effective_ttl <= 0:
            return cached_at

        expires_at_epoch = self._time_fn() + effective_ttl
        expire_at_ts = now_dt + timedelta(seconds=effective_ttl)
        doc_payload = {
            "payload_json": response.model_dump_json(),
            "cached_at": cached_at,
            "expires_at": expires_at_epoch,
            "expire_at_ts": expire_at_ts,
            "epoch": epoch,
        }
        self._collection.document(key).set(doc_payload)
        return cached_at


class CacheEpochResolver:
    """Resolves the active cache freshness epoch from config or ``gold.contracts`` metadata."""

    def __init__(
        self,
        *,
        bq_client: Any | None = None,
        project_id: str = "lupacop-data",
        dataset_id: str = "gold",
        table_id: str = "contracts",
        static_epoch: str | None = None,
        refresh_seconds: int = 60,
        time_fn: Callable[[], float] = time.monotonic,
    ) -> None:
        self._bq_client = bq_client
        self._table_ref = f"{project_id}.{dataset_id}.{table_id}"
        self._static_epoch = static_epoch or None
        self._refresh_seconds = max(0, refresh_seconds)
        self._time_fn = time_fn
        self._lock = threading.Lock()
        self._cached_epoch: str | None = None
        self._last_checked: float | None = None

    def set_bq_client(self, bq_client: Any | None) -> None:
        """Attach or update the BigQuery client after app startup."""
        with self._lock:
            self._bq_client = bq_client
            self._last_checked = None

    def get_epoch(self) -> str:
        """Return the current freshness epoch, refreshing metadata at most every ``refresh_seconds``."""
        if self._static_epoch is not None:
            return self._static_epoch

        now = self._time_fn()
        with self._lock:
            if (
                self._cached_epoch is not None
                and self._last_checked is not None
                and (now - self._last_checked) < self._refresh_seconds
            ):
                return self._cached_epoch
            client = self._bq_client

        if client is None:
            with self._lock:
                self._cached_epoch = "default"
                self._last_checked = now
                return self._cached_epoch

        resolved = self._cached_epoch or "default"
        try:
            table = client.get_table(self._table_ref)
            modified = getattr(table, "modified", None)
            if modified is not None:
                if isinstance(modified, datetime):
                    if modified.tzinfo is None:
                        modified = modified.replace(tzinfo=timezone.utc)
                    else:
                        modified = modified.astimezone(timezone.utc)
                    resolved = modified.isoformat().replace("+00:00", "Z")
                else:
                    resolved = str(modified)
            else:
                resolved = "default"
        except Exception as exc:
            logger.warning("Failed to inspect %s metadata for cache epoch: %s", self._table_ref, exc)

        with self._lock:
            self._cached_epoch = resolved
            self._last_checked = now
            return resolved


def build_response_cache(settings: Settings) -> ResponseCache | None:
    """Construct the configured response cache, falling back safely to in-memory TTL."""
    if not settings.cache_enabled:
        return None

    backend = (settings.cache_backend or "memory").strip().lower()
    if backend == "firestore":
        try:
            return FirestoreResponseCache(
                project_id=settings.gcp_project_id,
                collection=settings.firestore_cache_collection,
                default_ttl_seconds=settings.cache_ttl_seconds,
            )
        except Exception as exc:
            logger.warning(
                "Could not initialize FirestoreResponseCache (%s); falling back to InMemoryTTLCache.",
                exc,
            )

    elif backend != "memory":
        logger.warning("Unknown CACHE_BACKEND=%r; falling back to InMemoryTTLCache.", settings.cache_backend)

    return InMemoryTTLCache(
        default_ttl_seconds=settings.cache_ttl_seconds,
        max_entries=settings.cache_max_entries,
    )
