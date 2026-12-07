import os
from dataclasses import dataclass, field

from dotenv import load_dotenv

load_dotenv()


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

    @classmethod
    def from_env(cls) -> "Settings":
        return cls(
            gcp_project_id=os.getenv("GCP_PROJECT_ID", "lupacop-data"),
            gcp_region=os.getenv("GCP_REGION", "us-central1"),
            gemini_model=os.getenv("GEMINI_MODEL", "gemini-flash-lite-latest"),
            cors_origins=_parse_cors_origins(os.getenv("CORS_ORIGINS")),
            rate_limit_requests=int(os.getenv("RATE_LIMIT_REQUESTS", "30")),
            rate_limit_window_seconds=int(os.getenv("RATE_LIMIT_WINDOW_SECONDS", "60")),
            fastembed_cache_path=os.getenv("FASTEMBED_CACHE_PATH") or None,
            preload_embedding_model=_parse_bool(os.getenv("PRELOAD_EMBEDDING_MODEL"), default=True),
        )
