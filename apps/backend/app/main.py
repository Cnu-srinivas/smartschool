"""Application factory. Routers are discovered from ``app.modules.<name>.router:router``."""

from __future__ import annotations

import importlib
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

import structlog
from fastapi import APIRouter, FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from redis.exceptions import RedisError
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings, get_settings
from app.core.db import get_engine
from app.core.db_registry import iter_module_names, load_all_models
from app.core.deps import DbSession
from app.core.errors import register_error_handlers
from app.core.logging import REQUEST_ID_HEADER, RequestContextMiddleware, configure_logging
from app.core.middleware import SecurityHeadersMiddleware
from app.core.rate_limit import create_redis
from app.core.storage import create_storage
from app.workers.queue import create_queue

logger = structlog.get_logger(__name__)


def discover_routers() -> list[tuple[str, APIRouter]]:
    routers: list[tuple[str, APIRouter]] = []
    for name in iter_module_names():
        dotted = f"app.modules.{name}.router"
        try:
            module = importlib.import_module(dotted)
        except ModuleNotFoundError as exc:
            if exc.name != dotted:
                raise
            continue
        router = getattr(module, "router", None)
        if isinstance(router, APIRouter):
            routers.append((name, router))
    return routers


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    yield
    queue = getattr(app.state, "queue", None)
    if queue is not None:
        await queue.close()
    redis = getattr(app.state, "redis", None)
    if redis is not None:
        await redis.aclose()
    await get_engine().dispose()


def _init_state(app: FastAPI, settings: Settings) -> None:
    app.state.settings = settings
    app.state.redis = create_redis(settings.redis_url)
    app.state.storage = create_storage(settings)
    app.state.queue = create_queue(settings)


async def database_check(session: AsyncSession) -> dict[str, str]:
    try:
        await session.execute(text("SELECT 1"))
    except Exception as exc:
        logger.warning("health_db_failed", error=str(exc))
        return {"database": "error"}
    return {"database": "ok"}


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or get_settings()
    configure_logging(settings)
    load_all_models()

    app = FastAPI(
        title=f"{settings.app_name} API",
        version="1.0.0",
        docs_url="/api/docs",
        redoc_url=None,
        openapi_url="/api/openapi.json",
        lifespan=lifespan,
        debug=settings.debug,
    )
    _init_state(app, settings)
    register_error_handlers(app)

    # Starlette runs the last-added middleware first.
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=["Authorization", "Content-Type", "X-Academic-Year", "X-Request-ID"],
        expose_headers=[REQUEST_ID_HEADER, "Content-Disposition", "Retry-After"],
        max_age=600,
    )
    app.add_middleware(SecurityHeadersMiddleware, hsts=settings.is_production)
    app.add_middleware(RequestContextMiddleware)

    for name, router in discover_routers():
        app.include_router(router, prefix=settings.api_v1_prefix)
        logger.debug("router_registered", module=name)

    @app.get("/api/health", tags=["health"], summary="Liveness/readiness (DB + Redis)")
    async def health_check(db: DbSession) -> JSONResponse:
        checks = await database_check(db)
        try:
            await app.state.redis.ping()
            checks["redis"] = "ok"
        except (RedisError, OSError) as exc:
            logger.warning("health_redis_failed", error=str(exc))
            checks["redis"] = "error"
        healthy = checks["database"] == "ok"
        status = "ok" if all(v == "ok" for v in checks.values()) else "degraded"
        return JSONResponse(
            {"status": status if healthy else "error", "checks": checks},
            status_code=200 if healthy else 503,
        )

    return app
