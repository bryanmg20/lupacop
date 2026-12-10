import os
from dataclasses import dataclass, field

from dotenv import load_dotenv

load_dotenv()


def _clean_env(name: str, default: str = "") -> str:
    raw = os.getenv(name)
    if raw is None:
        return default
    cleaned = raw.strip()
    if len(cleaned) >= 2 and cleaned[0] == cleaned[-1] and cleaned[0] in {'"', "'"}:
        cleaned = cleaned[1:-1].strip()
    return cleaned or default


def _parse_bool(value: str | None, default: bool = True) -> bool:
    if value is None:
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


def _parse_cors_origins(value: str | None) -> list[str]:
    if not value or not value.strip():
        return ["*"]
    return [origin.strip() for origin in value.split(",") if origin.strip()]


@dataclass(frozen=True)
class Settings:
    """Runtime configuration for the LupaCop FastAPI backend."""

    gcp_project_id: str = "lupacop-data"
    gcp_region: str = "us-central1"
    gemini_model: str = "gemini-flash-lite-latest"
    cors_origins: list[str] = field(default_factory=lambda: ["*"])
    rate_limit_requests: int = 30
    rate_limit_window_seconds: int = 60
    fastembed_cache_path: str | None = None
    preload_embedding_model: bool = True
    cache_enabled: bool = True
    cache_backend: str = "memory"
    cache_ttl_seconds: int = 86400
    cache_max_entries: int = 512
    cache_epoch: str | None = None
    cache_epoch_refresh_seconds: int = 60
    firestore_cache_collection: str = "query_cache"
    daily_limit_per_ip: int = 20
    daily_global_limit: int = 300
    daily_global_bytes_limit: int = 26_843_545_600
    quota_timezone: str = "America/Bogota"
    quota_backend: str = "memory"
    firestore_quota_collection: str = "daily_quotas"
    trusted_proxy_hops: int = 1
    telemetry_enabled: bool = True
    telemetry_backend: str = "noop"
    telemetry_bq_dataset: str = "raw"
    telemetry_bq_table: str = "query_logs"
    telemetry_feedback_table: str = "query_feedback"
    telemetry_visitor_salt: str = ""
    feedback_rate_limit_requests: int = 20

    @classmethod
    def from_env(cls) -> "Settings":
        cache_backend = _clean_env("CACHE_BACKEND", "memory").lower() or "memory"
        quota_backend = _clean_env("QUOTA_BACKEND", "memory").lower() or "memory"
        telemetry_backend = _clean_env("TELEMETRY_BACKEND", "noop").lower() or "noop"
        return cls(
            gcp_project_id=_clean_env("GCP_PROJECT_ID", "lupacop-data"),
            gcp_region=_clean_env("GCP_REGION", "us-central1"),
            gemini_model=_clean_env("GEMINI_MODEL", "gemini-flash-lite-latest"),
            cors_origins=_parse_cors_origins(_clean_env("CORS_ORIGINS", "*")),
            rate_limit_requests=int(_clean_env("RATE_LIMIT_REQUESTS", "30")),
            rate_limit_window_seconds=int(_clean_env("RATE_LIMIT_WINDOW_SECONDS", "60")),
            fastembed_cache_path=_clean_env("FASTEMBED_CACHE_PATH") or None,
            preload_embedding_model=_parse_bool(_clean_env("PRELOAD_EMBEDDING_MODEL") or None, default=True),
            cache_enabled=_parse_bool(_clean_env("CACHE_ENABLED") or None, default=True),
            cache_backend=cache_backend,
            cache_ttl_seconds=int(_clean_env("CACHE_TTL_SECONDS", "86400")),
            cache_max_entries=int(_clean_env("CACHE_MAX_ENTRIES", "512")),
            cache_epoch=_clean_env("CACHE_EPOCH") or None,
            cache_epoch_refresh_seconds=int(_clean_env("CACHE_EPOCH_REFRESH_SECONDS", "60")),
            firestore_cache_collection=_clean_env("FIRESTORE_CACHE_COLLECTION", "query_cache"),
            daily_limit_per_ip=int(_clean_env("DAILY_LIMIT_PER_IP", "20")),
            daily_global_limit=int(_clean_env("DAILY_GLOBAL_LIMIT", "300")),
            daily_global_bytes_limit=int(_clean_env("DAILY_GLOBAL_BYTES_LIMIT", "26843545600")),
            quota_timezone=_clean_env("QUOTA_TIMEZONE", "America/Bogota"),
            quota_backend=quota_backend,
            firestore_quota_collection=_clean_env("FIRESTORE_QUOTA_COLLECTION", "daily_quotas"),
            trusted_proxy_hops=int(_clean_env("TRUSTED_PROXY_HOPS", "1")),
            telemetry_enabled=_parse_bool(_clean_env("TELEMETRY_ENABLED") or None, default=True),
            telemetry_backend=telemetry_backend,
            telemetry_bq_dataset=_clean_env("TELEMETRY_BQ_DATASET", "raw"),
            telemetry_bq_table=_clean_env("TELEMETRY_BQ_TABLE", "query_logs"),
            telemetry_feedback_table=_clean_env("TELEMETRY_FEEDBACK_TABLE", "query_feedback"),
            telemetry_visitor_salt=_clean_env("TELEMETRY_VISITOR_SALT", ""),
            feedback_rate_limit_requests=int(_clean_env("FEEDBACK_RATE_LIMIT_REQUESTS", "20")),
        )
