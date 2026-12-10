"""Unit tests for burst rate limiting and daily query/BigQuery-byte quotas."""

from __future__ import annotations

from datetime import datetime, timezone
from types import SimpleNamespace

import pytest
from fastapi import HTTPException

from api.config import Settings
from api.rate_limit import (
    DailyQuotaManager,
    FirestoreDailyQuotaStore,
    InMemoryDailyQuotaStore,
    RateLimiter,
    build_daily_quota_manager,
    extract_client_ip,
    get_quota_day_window,
)


def _make_request(*, x_forwarded_for: str | None = None, client_host: str | None = "10.0.0.1") -> SimpleNamespace:
    headers = {}
    if x_forwarded_for is not None:
        headers["x-forwarded-for"] = x_forwarded_for
    client = SimpleNamespace(host=client_host) if client_host is not None else None
    return SimpleNamespace(headers=headers, client=client)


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

    def get(self, transaction=None) -> _FakeSnapshot:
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


def test_extract_client_ip_handles_trusted_proxy_hops() -> None:
    req = _make_request(x_forwarded_for="198.51.100.99, 203.0.113.5")
    assert extract_client_ip(req, trusted_proxy_hops=1) == "203.0.113.5"
    assert extract_client_ip(req, trusted_proxy_hops=2) == "198.51.100.99"
    assert extract_client_ip(req, trusted_proxy_hops=0) == "10.0.0.1"

    no_xff = _make_request(client_host="192.0.2.44")
    assert extract_client_ip(no_xff, trusted_proxy_hops=1) == "192.0.2.44"
    assert extract_client_ip(_make_request(client_host=None), trusted_proxy_hops=1) == "unknown"


def test_burst_rate_limiter_sets_scope_and_headers() -> None:
    now = 100.0
    wall = 1_700_000_000.0
    limiter = RateLimiter(
        max_requests=2,
        window_seconds=60,
        trusted_proxy_hops=1,
        time_fn=lambda: now,
        wall_time_fn=lambda: wall,
    )
    req = _make_request(x_forwarded_for="1.1.1.1, 203.0.113.10")

    h1 = limiter.check(req)
    assert h1["X-RateLimit-Limit"] == "2"
    assert h1["X-RateLimit-Remaining"] == "1"

    h2 = limiter.check(req)
    assert h2["X-RateLimit-Remaining"] == "0"

    with pytest.raises(HTTPException) as exc_info:
        limiter.check(req)
    assert exc_info.value.status_code == 429
    assert exc_info.value.headers["X-RateLimit-Scope"] == "burst"
    assert exc_info.value.headers["X-RateLimit-Remaining"] == "0"
    assert "Retry-After" in exc_info.value.headers
    assert "X-RateLimit-Reset" in exc_info.value.headers


def test_daily_quota_per_ip_global_bytes_and_bogota_rollover() -> None:
    # 2026-12-10T23:59:30 America/Bogota == 2026-12-11T04:59:30 UTC
    current_utc = datetime(2026, 12, 11, 4, 59, 30, tzinfo=timezone.utc)
    store = InMemoryDailyQuotaStore()
    manager = DailyQuotaManager(
        store=store,
        ip_limit=2,
        global_limit=3,
        bytes_limit=1000,
        timezone_name="America/Bogota",
        trusted_proxy_hops=1,
        now_fn=lambda: current_utc,
    )

    ip1 = _make_request(x_forwarded_for="203.0.113.1")
    ip2 = _make_request(x_forwarded_for="203.0.113.2")

    d1 = manager.consume_or_raise(ip1)
    assert d1.day_key == "2026-12-10"
    assert d1.remaining == 1

    manager.consume_or_raise(ip1)
    with pytest.raises(HTTPException) as ip_blocked:
        manager.consume_or_raise(ip1)
    assert ip_blocked.value.status_code == 429
    assert ip_blocked.value.headers["X-RateLimit-Scope"] == "daily_ip"
    assert int(ip_blocked.value.headers["Retry-After"]) >= 30

    # Different IP succeeds until global limit (3) is reached.
    d3 = manager.consume_or_raise(ip2)
    assert d3.remaining == 0
    with pytest.raises(HTTPException) as global_blocked:
        manager.consume_or_raise(ip2)
    assert global_blocked.value.headers["X-RateLimit-Scope"] == "daily_global"

    # Refunding one slot lets ip2 run once, then recording bytes exhausts byte cap.
    manager.release_query(ip2, day_key=d3.day_key)
    d_retry = manager.consume_or_raise(ip2)
    manager.record_bytes(day_key=d_retry.day_key, bytes_billed=1000)

    # Even a fresh IP is now blocked by daily_bytes.
    ip3 = _make_request(x_forwarded_for="203.0.113.3")
    with pytest.raises(HTTPException) as bytes_blocked:
        manager.consume_or_raise(ip3)
    assert bytes_blocked.value.headers["X-RateLimit-Scope"] == "daily_bytes"

    # Advance 31 seconds -> crosses 00:00 America/Bogota -> counters reset.
    current_utc = datetime(2026, 12, 11, 5, 0, 1, tzinfo=timezone.utc)
    day_key, _, _ = get_quota_day_window("America/Bogota", lambda: current_utc)
    assert day_key == "2026-12-11"
    reset_decision = manager.consume_or_raise(ip1)
    assert reset_decision.day_key == "2026-12-11"
    assert reset_decision.remaining == 1


def test_firestore_daily_quota_store_round_trip() -> None:
    fake_client = _FakeFirestoreClient()
    fixed_now = datetime(2026, 12, 10, 18, 0, tzinfo=timezone.utc)
    store = FirestoreDailyQuotaStore(
        project_id="lupacop-data",
        collection="daily_quotas",
        client=fake_client,
        now_fn=lambda: fixed_now,
    )
    manager = DailyQuotaManager(
        store=store,
        ip_limit=2,
        global_limit=5,
        bytes_limit=500,
        timezone_name="America/Bogota",
        now_fn=lambda: fixed_now,
    )

    req = _make_request(x_forwarded_for="198.51.100.25")
    d1 = manager.consume_or_raise(req)
    manager.record_bytes(day_key=d1.day_key, bytes_billed=250)

    global_doc = fake_client.collections["daily_quotas"].docs[f"{d1.day_key}__global"]
    assert global_doc["queries"] == 1
    assert global_doc["bytes_billed"] == 250
    assert "expire_at_ts" in global_doc

    manager.consume_or_raise(req)
    with pytest.raises(HTTPException) as blocked:
        manager.consume_or_raise(req)
    assert blocked.value.headers["X-RateLimit-Scope"] == "daily_ip"

    manager.release_query(req, day_key=d1.day_key)
    assert fake_client.collections["daily_quotas"].docs[f"{d1.day_key}__global"]["queries"] == 1


def test_build_daily_quota_manager_disabled_and_fallback(monkeypatch) -> None:
    disabled = Settings(daily_limit_per_ip=0, daily_global_limit=0, daily_global_bytes_limit=0)
    assert build_daily_quota_manager(disabled) is None

    def _raise_firestore(*args, **kwargs):
        raise ImportError("firestore not installed")

    monkeypatch.setattr("api.rate_limit.FirestoreDailyQuotaStore", _raise_firestore)
    manager = build_daily_quota_manager(Settings(quota_backend="firestore"))
    assert manager is not None
    assert isinstance(manager._store, InMemoryDailyQuotaStore)


def test_settings_from_env_parses_quota_configuration(monkeypatch) -> None:
    monkeypatch.setenv("DAILY_LIMIT_PER_IP", "15")
    monkeypatch.setenv("DAILY_GLOBAL_LIMIT", "250")
    monkeypatch.setenv("DAILY_GLOBAL_BYTES_LIMIT", "1073741824")
    monkeypatch.setenv("QUOTA_TIMEZONE", "UTC")
    monkeypatch.setenv("QUOTA_BACKEND", "firestore")
    monkeypatch.setenv("FIRESTORE_QUOTA_COLLECTION", "custom_quotas")
    monkeypatch.setenv("TRUSTED_PROXY_HOPS", "2")

    settings = Settings.from_env()
    assert settings.daily_limit_per_ip == 15
    assert settings.daily_global_limit == 250
    assert settings.daily_global_bytes_limit == 1_073_741_824
    assert settings.quota_timezone == "UTC"
    assert settings.quota_backend == "firestore"
    assert settings.firestore_quota_collection == "custom_quotas"
    assert settings.trusted_proxy_hops == 2
