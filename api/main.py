import asyncio
import time
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any

from fastapi import Depends, FastAPI, HTTPException, Request, status
from fastapi.middleware.cors import CORSMiddleware

from api.config import Settings
from api.rate_limit import RateLimiter
from api.schemas import AskRequest, AskResponse, HealthResponse
from src.bq_client import get_bq_client
from src.embeddings.model import DEFAULT_EMBEDDING_MODEL, get_embedding_model
from src.logger import get_logger
from src.router.agent import HybridQueryRouter, get_genai_client

logger = get_logger(__name__)

_CONTRACTS_COUNT_TTL_SECONDS = 600.0


def _fetch_contracts_count(bq_client: Any, project_id: str) -> int | None:
    """Read row count from BigQuery table metadata (0 bytes billed)."""
    try:
        table = bq_client.get_table(f"{project_id}.gold.contracts")
        num_rows = getattr(table, "num_rows", None)
        return int(num_rows) if num_rows is not None else None
    except Exception as exc:  # pragma: no cover - defensive metadata lookup
        logger.debug("Could not fetch gold.contracts row count: %s", exc)
        return None


def create_app(
    *,
    settings: Settings | None = None,
    router: HybridQueryRouter | None = None,
    rate_limiter: RateLimiter | None = None,
) -> FastAPI:
    """Create and configure the LupaCop FastAPI application."""
    resolved_settings = settings or Settings.from_env()
    resolved_limiter = rate_limiter or RateLimiter(
        max_requests=resolved_settings.rate_limit_requests,
        window_seconds=resolved_settings.rate_limit_window_seconds,
    )

    @asynccontextmanager
    async def lifespan(application: FastAPI) -> AsyncIterator[None]:
        application.state.embedding_model = None
        application.state.router = router
        application.state.bq_client = None
        application.state.contracts_count = None
        application.state.contracts_count_ts = 0.0
        application.state.startup_error = None

        if resolved_settings.preload_embedding_model and getattr(application.state, "router", None) is None:
            try:
                application.state.embedding_model = await asyncio.to_thread(
                    get_embedding_model,
                    DEFAULT_EMBEDDING_MODEL,
                    resolved_settings.fastembed_cache_path,
                )
                logger.info("Preloaded fastembed model '%s'.", DEFAULT_EMBEDDING_MODEL)
            except Exception as exc:  # pragma: no cover - defensive startup guard
                application.state.startup_error = f"Embedding model initialization failed: {exc}"
                logger.exception("Failed to preload fastembed model.")

        if application.state.router is None:
            try:
                genai_client = get_genai_client()
                bq_client = get_bq_client(project_id=resolved_settings.gcp_project_id)
                application.state.bq_client = bq_client
                application.state.router = HybridQueryRouter(
                    genai_client=genai_client,
                    bq_client=bq_client,
                    embedding_model=application.state.embedding_model,
                    model_name=resolved_settings.gemini_model,
                    project_id=resolved_settings.gcp_project_id,
                )
            except Exception as exc:
                application.state.startup_error = str(exc)
                logger.warning("HybridQueryRouter not ready at startup: %s", exc)

        yield

    application = FastAPI(
        title="LupaCop API",
        description="Hybrid RAG (BigQuery VECTOR_SEARCH) + Safe Text-to-SQL API over Colombia's SECOP II contracts.",
        version="0.2.0",
        lifespan=lifespan,
    )

    application.state.settings = resolved_settings
    application.state.rate_limiter = resolved_limiter

    application.add_middleware(
        CORSMiddleware,
        allow_origins=resolved_settings.cors_origins,
        allow_credentials=False,
        allow_methods=["GET", "POST", "OPTIONS"],
        allow_headers=["*"],
    )

    def _enforce_rate_limit(request: Request) -> None:
        resolved_limiter.check(request)

    @application.get("/health", response_model=HealthResponse, tags=["Health"])
    async def health(request: Request) -> HealthResponse:
        model_loaded = getattr(request.app.state, "embedding_model", None) is not None
        active_router = getattr(request.app.state, "router", None)
        router_ready = active_router is not None
        startup_error = getattr(request.app.state, "startup_error", None)

        contracts_count: int | None = getattr(request.app.state, "contracts_count", None)
        last_ts: float = getattr(request.app.state, "contracts_count_ts", 0.0)
        bq_client = getattr(request.app.state, "bq_client", None) or getattr(active_router, "bq_client", None)
        now = time.monotonic()
        if bq_client is not None and (contracts_count is None or (now - last_ts) >= _CONTRACTS_COUNT_TTL_SECONDS):
            fetched = await asyncio.to_thread(
                _fetch_contracts_count,
                bq_client,
                resolved_settings.gcp_project_id,
            )
            if fetched is not None:
                contracts_count = fetched
                request.app.state.contracts_count = fetched
                request.app.state.contracts_count_ts = now

        return HealthResponse(
            status="ok" if router_ready else "degraded",
            model_loaded=model_loaded,
            embedding_model=DEFAULT_EMBEDDING_MODEL,
            router_ready=router_ready,
            contracts_count=contracts_count,
            detail=startup_error,
        )

    @application.post(
        "/ask",
        response_model=AskResponse,
        tags=["Query"],
        dependencies=[Depends(_enforce_rate_limit)],
    )
    async def ask(payload: AskRequest, request: Request) -> AskResponse:
        active_router: HybridQueryRouter | None = getattr(request.app.state, "router", None)
        if active_router is None:
            detail = getattr(request.app.state, "startup_error", None) or "Query router is not configured."
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail=detail,
            )

        try:
            return await asyncio.to_thread(active_router.ask, payload.question)
        except ValueError as exc:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
        except Exception as exc:
            logger.exception("Error processing /ask request.")
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail="Failed to process procurement query.",
            ) from exc

    return application


app = create_app()
