"""Job queue used by services: ARQ in normal operation, inline for tests."""

from __future__ import annotations

from typing import Any, Protocol

import structlog
from arq.connections import ArqRedis, RedisSettings, create_pool
from fastapi import Request

from app.core.config import Settings

logger = structlog.get_logger(__name__)


class JobQueue(Protocol):
    async def enqueue(self, job: str, /, **kwargs: Any) -> None: ...

    async def close(self) -> None: ...


class ArqQueue:
    def __init__(self, settings: Settings) -> None:
        self.redis_settings = RedisSettings.from_dsn(settings.redis_url)
        self._pool: ArqRedis | None = None

    async def enqueue(self, job: str, /, **kwargs: Any) -> None:
        if self._pool is None:
            self._pool = await create_pool(self.redis_settings)
        await self._pool.enqueue_job(job, **kwargs)

    async def close(self) -> None:
        if self._pool is not None:
            await self._pool.aclose()
            self._pool = None


class InlineQueue:
    """Runs the job function immediately in-process (tests and tiny dev setups)."""

    def __init__(self) -> None:
        from app.workers.registry import function_map

        self.functions = function_map()
        self.executed: list[tuple[str, dict[str, Any]]] = []

    async def enqueue(self, job: str, /, **kwargs: Any) -> None:
        fn = self.functions.get(job)
        if fn is None:
            raise LookupError(f"Unknown job '{job}'")
        self.executed.append((job, kwargs))
        await fn({}, **kwargs)

    async def close(self) -> None:
        return None


def create_queue(settings: Settings) -> JobQueue:
    if settings.task_queue_backend == "inline":
        return InlineQueue()
    return ArqQueue(settings)


def get_queue(request: Request) -> JobQueue:
    queue: JobQueue | None = getattr(request.app.state, "queue", None)
    if queue is None:
        raise RuntimeError("Job queue is not initialised (app lifespan not run)")
    return queue
