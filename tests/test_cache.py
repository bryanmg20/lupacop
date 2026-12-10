"""Unit tests for api.cache."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import MagicMock

from api.cache import (
    CacheEpochResolver,
    FirestoreResponseCache,
    InMemoryTTLCache,
    build_cache_key,
    build_response_cache,
    normalize_question_for_cache,
)
from api.config import Settings
from src.router.schemas import AskResponse, ExecutionMetadata, SourceReference


def _sample_response(question: str = "¿Cuántos contratos hay?", *, latency_ms: int = 1234) -> AskResponse:
    return AskResponse(
        question=question,
        answer="Hay 120 contratos en el dataset.",
        sources=[
            SourceReference(
                record_id="CO1.REQ.1",
                contract_object="Suministro escolar",
                entity_name="Alcaldía",
                contract_value=1000.0,
            )
        ],
        metadata=ExecutionMetadata(
            route="sql",
            sql_queries=["SELECT COUNT(*) FROM gold.contracts"],
            bytes_billed=2048,
            tool_calls=["run_readonly_sql"],
            latency_ms=latency_ms,
        ),
    )


class _FakeClock:
    def __init__(self, initial: float = 1000.0) -> None:
        self.value = initial

    def __call__(self) -> float:
        return self.value

    def advance(self, seconds: float) -> None:
        self.value += seconds


class _FakeSnapshot:
    def __init__(self, data: dict | None) -> None:
        self.exists = data is not None
        self._data = data

    def to_dict(self) -> dict | None:
        return self._data


class _FakeDocumentRef:
    def __init__(self, store: dict[str, dict], doc_id: str) -> None:
        self._store = store
        self._doc_id = doc_id

    def get(self) -> _FakeSnapshot:
        return _FakeSnapshot(self._store.get(self._doc_id))

    def set(self, payload: dict) -> None:
        self._store[self._doc_id] = dict(payload)


class _FakeCollectionRef:
    def __init__(self) -> None:
        self.docs: dict[str, dict] = {}

    def document(self, doc_id: str) -> _FakeDocumentRef:
        return _FakeDocumentRef(self.docs, doc_id)


class _FakeFirestoreClient:
    def __init__(self) -> None:
        self.collections: dict[str, _FakeCollectionRef] = {}

    def collection(self, name: str) -> _FakeCollectionRef:
        return self.collections.setdefault(name, _FakeCollectionRef())


def test_normalize_question_and_build_cache_key_equivalence() -> None:
    variants = [
        "¿Quién ganó más contratos de PAE en 2025?",
        "  quien   gano mas contratos de pae en 2025 ",
        "¡QUIÉN GANÓ MÁS CONTRATOS DE PAE EN 2025!.",
    ]
    normalized = [normalize_question_for_cache(v) for v in variants]
    assert len(set(normalized)) == 1
    assert normalized[0] == "quien gano mas contratos de pae en 2025"

    keys = [build_cache_key(v) for v in variants]
    assert len(set(keys)) == 1
    assert len(keys[0]) == 64
    assert build_cache_key("otra pregunta distinta") != keys[0]


def test_in_memory_cache_hit_miss_and_deep_copy() -> None:
    clock = _FakeClock()
    now = datetime(2026, 12, 10, 12, 0, tzinfo=timezone.utc)
    cache = InMemoryTTLCache(default_ttl_seconds=60, max_entries=10, time_fn=clock, now_fn=lambda: now)

    key = build_cache_key("contratos PAE")
    assert cache.get(key, epoch="e1") is None

    cached_at = cache.set(key, _sample_response(), epoch="e1")
    assert cached_at == "2026-12-10T12:00:00Z"

    hit = cache.get(key, epoch="e1")
    assert hit is not None
    assert hit.cached_at == "2026-12-10T12:00:00Z"
    assert hit.response.answer == "Hay 120 contratos en el dataset."

    # Mutating returned copy must not poison cached value.
    hit.response.metadata.bytes_billed = 999999
    second_hit = cache.get(key, epoch="e1")
    assert second_hit is not None
    assert second_hit.response.metadata.bytes_billed == 2048


def test_in_memory_cache_ttl_expiration_and_epoch_invalidation() -> None:
    clock = _FakeClock()
    cache = InMemoryTTLCache(default_ttl_seconds=60, max_entries=10, time_fn=clock)
    key = build_cache_key("contratos vigencias")
    cache.set(key, _sample_response(), epoch="2026-12-09T05:00:00Z")

    # Wrong epoch misses immediately and evicts stale entry.
    assert cache.get(key, epoch="2026-12-10T05:00:00Z") is None
    assert cache.get(key, epoch="2026-12-09T05:00:00Z") is None

    # Re-populate and test TTL boundary.
    cache.set(key, _sample_response(), epoch="2026-12-10T05:00:00Z")
    clock.advance(59.0)
    assert cache.get(key, epoch="2026-12-10T05:00:00Z") is not None

    clock.advance(1.0)
    assert cache.get(key, epoch="2026-12-10T05:00:00Z") is None


def test_in_memory_cache_lru_eviction() -> None:
    clock = _FakeClock()
    cache = InMemoryTTLCache(default_ttl_seconds=60, max_entries=2, time_fn=clock)
    cache.set("k1", _sample_response("p1"), epoch="e1")
    cache.set("k2", _sample_response("p2"), epoch="e1")

    # Touch k1 so k2 becomes least-recently-used.
    assert cache.get("k1", epoch="e1") is not None

    cache.set("k3", _sample_response("p3"), epoch="e1")
    assert cache.get("k2", epoch="e1") is None
    assert cache.get("k1", epoch="e1") is not None
    assert cache.get("k3", epoch="e1") is not None


def test_firestore_response_cache_round_trip_ttl_and_epoch() -> None:
    clock = _FakeClock(initial=1_700_000_000.0)
    now = datetime(2026, 12, 10, 15, 30, tzinfo=timezone.utc)
    fake_client = _FakeFirestoreClient()
    cache = FirestoreResponseCache(
        project_id="lupacop-data",
        collection="query_cache",
        default_ttl_seconds=120,
        client=fake_client,
        time_fn=clock,
        now_fn=lambda: now,
    )

    key = build_cache_key("contratos salud")
    cached_at = cache.set(key, _sample_response(), epoch="e1")
    assert cached_at == "2026-12-10T15:30:00Z"

    stored = fake_client.collections["query_cache"].docs[key]
    assert stored["epoch"] == "e1"
    assert stored["expires_at"] == 1_700_000_120.0
    assert stored["expire_at_ts"] == now + timedelta(seconds=120)

    hit = cache.get(key, epoch="e1")
    assert hit is not None
    assert hit.cached_at == "2026-12-10T15:30:00Z"
    assert hit.response.metadata.bytes_billed == 2048

    assert cache.get(key, epoch="e2") is None

    clock.advance(120.0)
    assert cache.get(key, epoch="e1") is None


def test_cache_epoch_resolver_static_refresh_and_fallback() -> None:
    bq_client = MagicMock()
    static_resolver = CacheEpochResolver(
        bq_client=bq_client,
        static_epoch="manual-epoch-1",
        refresh_seconds=60,
    )
    assert static_resolver.get_epoch() == "manual-epoch-1"
    bq_client.get_table.assert_not_called()

    clock = _FakeClock()
    bq_client.get_table.return_value = SimpleNamespace(modified=datetime(2026, 12, 10, 10, 0, tzinfo=timezone.utc))
    resolver = CacheEpochResolver(
        bq_client=bq_client,
        project_id="lupacop-data",
        refresh_seconds=60,
        time_fn=clock,
    )

    assert resolver.get_epoch() == "2026-12-10T10:00:00Z"
    assert bq_client.get_table.call_count == 1

    # Within refresh window -> uses memoized value without hitting BigQuery.
    clock.advance(30.0)
    assert resolver.get_epoch() == "2026-12-10T10:00:00Z"
    assert bq_client.get_table.call_count == 1

    # After refresh window + updated table.modified -> picks up new epoch.
    clock.advance(31.0)
    bq_client.get_table.return_value = SimpleNamespace(modified=datetime(2026, 12, 11, 10, 0, tzinfo=timezone.utc))
    assert resolver.get_epoch() == "2026-12-11T10:00:00Z"
    assert bq_client.get_table.call_count == 2

    # BigQuery error keeps last known epoch gracefully.
    clock.advance(61.0)
    bq_client.get_table.side_effect = RuntimeError("bq unavailable")
    assert resolver.get_epoch() == "2026-12-11T10:00:00Z"


def test_build_response_cache_disabled_and_firestore_fallback(monkeypatch) -> None:
    disabled = Settings(cache_enabled=False)
    assert build_response_cache(disabled) is None

    def _raise_firestore(*args, **kwargs):
        raise ImportError("firestore not installed")

    monkeypatch.setattr("api.cache.FirestoreResponseCache", _raise_firestore)
    fallback = build_response_cache(Settings(cache_enabled=True, cache_backend="firestore"))
    assert isinstance(fallback, InMemoryTTLCache)


def test_settings_from_env_parses_cache_configuration(monkeypatch) -> None:
    monkeypatch.setenv("CACHE_ENABLED", "false")
    monkeypatch.setenv("CACHE_BACKEND", "firestore")
    monkeypatch.setenv("CACHE_TTL_SECONDS", "3600")
    monkeypatch.setenv("CACHE_MAX_ENTRIES", "128")
    monkeypatch.setenv("CACHE_EPOCH", "2026-12-10")
    monkeypatch.setenv("CACHE_EPOCH_REFRESH_SECONDS", "15")
    monkeypatch.setenv("FIRESTORE_CACHE_COLLECTION", "custom_cache")

    settings = Settings.from_env()
    assert settings.cache_enabled is False
    assert settings.cache_backend == "firestore"
    assert settings.cache_ttl_seconds == 3600
    assert settings.cache_max_entries == 128
    assert settings.cache_epoch == "2026-12-10"
    assert settings.cache_epoch_refresh_seconds == 15
    assert settings.firestore_cache_collection == "custom_cache"
