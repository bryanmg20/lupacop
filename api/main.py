import asyncio
import time
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any

from fastapi import Depends, FastAPI, HTTPException, Request, Response, status
from fastapi.middleware.cors import CORSMiddleware

from api.cache import CacheEpochResolver, ResponseCache, build_cache_key, build_response_cache
from api.config import Settings
from api.rate_limit import DailyQuotaDecision, DailyQuotaManager, RateLimiter, build_daily_quota_manager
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
    response_cache: ResponseCache | None = None,
    epoch_resolver: CacheEpochResolver | None = None,
    daily_quota: DailyQuotaManager | None = None,
) -> FastAPI:
    """Create and configure the LupaCop FastAPI application."""
    resolved_settings = settings or Settings.from_env()
    resolved_limiter = rate_limiter or RateLimiter(
        max_requests=resolved_settings.rate_limit_requests,
        window_seconds=resolved_settings.rate_limit_window_seconds,
        trusted_proxy_hops=resolved_settings.trusted_proxy_hops,
    )
    resolved_cache = response_cache if response_cache is not None else build_response_cache(resolved_settings)
    resolved_daily_quota = daily_quota if daily_quota is not None else build_daily_quota_manager(resolved_settings)
    resolved_epoch_resolver = epoch_resolver or CacheEpochResolver(
        bq_client=getattr(router, "bq_client", None),
        project_id=resolved_settings.gcp_project_id,
        static_epoch=resolved_settings.cache_epoch,
        refresh_seconds=resolved_settings.cache_epoch_refresh_seconds,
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
                if epoch_resolver is None:
                    resolved_epoch_resolver.set_bq_client(bq_client)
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
    application.state.response_cache = resolved_cache
    application.state.epoch_resolver = resolved_epoch_resolver
    application.state.daily_quota = resolved_daily_quota

    application.add_middleware(
        CORSMiddleware,
        allow_origins=resolved_settings.cors_origins,
        allow_credentials=False,
        allow_methods=["GET", "POST", "OPTIONS"],
        allow_headers=["*"],
        expose_headers=[
            "Retry-After",
            "X-RateLimit-Scope",
            "X-RateLimit-Limit",
            "X-RateLimit-Remaining",
            "X-RateLimit-Reset",
        ],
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
    async def ask(payload: AskRequest, request: Request, http_response: Response) -> AskResponse:
        active_router: HybridQueryRouter | None = getattr(request.app.state, "router", None)
        if active_router is None:
            detail = getattr(request.app.state, "startup_error", None) or "Query router is not configured."
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail=detail,
            )

        active_cache: ResponseCache | None = getattr(request.app.state, "response_cache", None)
        active_epoch_resolver: CacheEpochResolver | None = getattr(request.app.state, "epoch_resolver", None)
        cache_key = build_cache_key(payload.question) if active_cache is not None else None
        epoch = "default"
        if active_cache is not None and active_epoch_resolver is not None:
            epoch = await asyncio.to_thread(active_epoch_resolver.get_epoch)

        if active_cache is not None and cache_key is not None and not payload.bypass_cache:
            started_at = time.monotonic()
            try:
                hit = await asyncio.to_thread(active_cache.get, cache_key, epoch=epoch)
            except Exception as exc:
                logger.warning("Cache lookup failed; proceeding without cache: %s", exc)
                hit = None
            if hit is not None:
                latency_ms = max(0, round((time.monotonic() - started_at) * 1000))
                cached_metadata = hit.response.metadata.model_copy(
                    update={
                        "cached": True,
                        "cached_at": hit.cached_at,
                        "bytes_billed": 0,
                        "latency_ms": latency_ms,
                    }
                )
                return hit.response.model_copy(update={"metadata": cached_metadata})

        active_daily_quota: DailyQuotaManager | None = getattr(request.app.state, "daily_quota", None)
        quota_decision: DailyQuotaDecision | None = None
        if active_daily_quota is not None:
            try:
                quota_decision = await asyncio.to_thread(active_daily_quota.consume_or_raise, request)
            except HTTPException:
                raise
            except Exception as exc:
                logger.warning("Daily quota check failed; proceeding fail-open: %s", exc)
                quota_decision = None

        async def _release_reserved_slot() -> None:
            if active_daily_quota is not None and quota_decision is not None:
                try:
                    await asyncio.to_thread(
                        active_daily_quota.release_query,
                        request,
                        day_key=quota_decision.day_key,
                    )
                except Exception as release_exc:
                    logger.warning("Daily quota release failed: %s", release_exc)

        try:
            response = await asyncio.to_thread(active_router.ask, payload.question)
        except ValueError as exc:
            await _release_reserved_slot()
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
        except Exception as exc:
            await _release_reserved_slot()
            logger.exception("Error processing /ask request.")
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail="Failed to process procurement query.",
            ) from exc

        if active_daily_quota is not None and quota_decision is not None:
            try:
                await asyncio.to_thread(
                    active_daily_quota.record_bytes,
                    day_key=quota_decision.day_key,
                    bytes_billed=response.metadata.bytes_billed,
                )
            except Exception as exc:
                logger.warning("Daily quota bytes accounting failed: %s", exc)
            http_response.headers.update(active_daily_quota.build_response_headers(quota_decision))

        fresh_metadata = response.metadata.model_copy(update={"cached": False, "cached_at": None})
        fresh_response = response.model_copy(update={"metadata": fresh_metadata})

        if active_cache is not None and cache_key is not None:
            try:
                await asyncio.to_thread(active_cache.set, cache_key, fresh_response, epoch=epoch)
            except Exception as exc:
                logger.warning("Cache store failed; returning fresh response: %s", exc)

        return fresh_response

    return application


app = create_app()
