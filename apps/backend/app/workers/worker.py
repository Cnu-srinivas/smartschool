"""ARQ worker entry point: ``uv run arq app.workers.worker.WorkerSettings``."""

from __future__ import annotations

from typing import Any, ClassVar

from arq.connections import RedisSettings

from app.core.config import get_settings
from app.core.db_registry import load_all_models
from app.core.logging import configure_logging
from app.workers.registry import collect_cron_jobs, collect_functions

_settings = get_settings()


async def startup(ctx: dict[str, Any]) -> None:
    configure_logging(get_settings())
    load_all_models()


async def shutdown(ctx: dict[str, Any]) -> None:
    from app.core.db import get_engine

    await get_engine().dispose()


class WorkerSettings:
    functions: ClassVar[list[Any]] = collect_functions()
    cron_jobs: ClassVar[list[Any]] = collect_cron_jobs()
    redis_settings = RedisSettings.from_dsn(_settings.redis_url)
    on_startup = startup
    on_shutdown = shutdown
    max_tries = 5
    job_timeout = 300
    keep_result = 3600
