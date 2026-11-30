"""Background jobs (ARQ) for backups.

- ``run_backup(backup_id=...)``: runs ``pg_dump`` for a pending backup (enqueued by
  ``POST /backups``); idempotent (a backup that is no longer pending is skipped).
- ``scheduled_backup`` (cron, hourly at :05): when the schedule is enabled and it is the
  configured hour in the school's timezone, creates and runs one backup (at most one per
  20 hours, so retries and restarts never double it).

Note: ARQ's default ``job_timeout`` (300 s, ``app.workers.worker``) bounds a backup; large
databases need a longer worker timeout.
"""

from __future__ import annotations

from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from datetime import datetime, timedelta
from typing import Any

import structlog
from arq import cron
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.db import get_sessionmaker, utcnow
from app.core.errors import Conflict
from app.core.storage import Storage, create_storage
from app.modules.backups import repository as repo
from app.modules.backups import service
from app.modules.backups.models import BackupTrigger
from app.modules.dashboard.helpers import school_zone

logger = structlog.get_logger(__name__)
SCHEDULE_GAP = timedelta(hours=20)


@asynccontextmanager
async def _default_session() -> AsyncIterator[AsyncSession]:
    async with get_sessionmaker()() as session:
        yield session


open_session: Callable[[], Any] = _default_session


def _storage(ctx: dict[str, Any]) -> Storage:
    storage = ctx.get("storage")
    return storage if storage is not None else create_storage(get_settings())


async def run_backup(ctx: dict[str, Any], *, backup_id: int) -> str:
    async with open_session() as db:
        row = await service.perform_backup(db, _storage(ctx), backup_id)
    return row.status.value if row is not None else "missing"


async def run_scheduled_backup(
    db: AsyncSession, storage: Storage, *, now: datetime | None = None
) -> int | None:
    """The cron body (testable with an injected session): returns the new backup id."""
    config = await service.get_or_create_settings(db)
    await db.commit()
    if not config.schedule_enabled:
        return None
    now = now or utcnow()
    zone = await school_zone(db)
    if now.astimezone(zone).hour != config.schedule_hour:
        return None
    if await repo.scheduled_since(db, now - SCHEDULE_GAP) is not None:
        return None
    try:
        row = await service.new_backup(db, None, BackupTrigger.SCHEDULED)
    except Conflict:
        logger.info("scheduled_backup_skipped", reason="backup_in_progress")
        await db.rollback()
        return None
    await db.commit()
    await service.perform_backup(db, storage, row.id)
    return row.id


async def scheduled_backup(ctx: dict[str, Any]) -> None:
    async with open_session() as db:
        await run_scheduled_backup(db, _storage(ctx))


FUNCTIONS = [run_backup]
CRON_JOBS = [cron(scheduled_backup, minute={5}, run_at_startup=False)]
