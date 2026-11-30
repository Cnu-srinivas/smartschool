"""Background jobs for the login history.

- ``purge_expired_user_logs`` (cron, daily 02:30 UTC): deletes entries older than the
  configured retention (idempotent).
"""

from __future__ import annotations

from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from typing import Any

from arq import cron
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db import get_sessionmaker
from app.modules.user_logs import service


@asynccontextmanager
async def _default_session() -> AsyncIterator[AsyncSession]:
    async with get_sessionmaker()() as session:
        yield session


open_session: Callable[[], Any] = _default_session


async def purge_expired_user_logs(ctx: dict[str, Any]) -> int:
    async with open_session() as db:
        return await service.apply_retention(db)


FUNCTIONS: list[Any] = []
CRON_JOBS = [cron(purge_expired_user_logs, hour={2}, minute={30}, run_at_startup=False)]
