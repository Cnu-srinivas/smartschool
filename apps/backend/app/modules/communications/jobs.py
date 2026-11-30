"""Background jobs (ARQ) for communications.

- ``deliver_messages(log_ids=[...])``: sends queued message logs (enqueued by ``notify``).
- ``dispatch_scheduled_messages`` (cron, every minute): fans out due scheduled messages,
  fires due "notice published" notifications and re-dispatches logs stuck in ``queued``.
- ``send_birthday_wishes`` (cron, daily 07:00 UTC): the ``birthday`` event for students and
  staff born today (idempotent per person per day through ``dedupe_key``).

Every job opens its own session through :func:`open_session` (tests replace it) and is safe
to run twice.
"""

from __future__ import annotations

from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from datetime import date, timedelta
from typing import Any

import structlog
from arq import cron
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db import get_sessionmaker, utcnow
from app.core.deps import get_school_settings_row
from app.modules.communications import notices as notice_service
from app.modules.communications import service
from app.modules.communications.notify import deliver_logs, notify
from app.modules.communications.recipients import (
    birthday_people,
    staff_recipients,
    student_recipients,
)
from app.workers.queue import JobQueue

logger = structlog.get_logger(__name__)

STALE_QUEUED_AFTER = timedelta(minutes=10)


@asynccontextmanager
async def _default_session() -> AsyncIterator[AsyncSession]:
    async with get_sessionmaker()() as session:
        yield session


open_session: Callable[[], Any] = _default_session


def _queue(ctx: dict[str, Any]) -> JobQueue | None:
    """Inside ARQ, re-enqueue through the worker's own Redis pool."""
    redis = ctx.get("redis")
    if redis is None:
        return None

    class _CtxQueue:
        async def enqueue(self, job: str, /, **kwargs: Any) -> None:
            await redis.enqueue_job(job, **kwargs)

        async def close(self) -> None:
            return None

    return _CtxQueue()


async def deliver_messages(ctx: dict[str, Any], *, log_ids: list[int]) -> None:
    async with open_session() as db:
        await deliver_logs(db, log_ids)


async def dispatch_scheduled_messages(ctx: dict[str, Any]) -> None:
    queue = _queue(ctx)
    async with open_session() as db:
        sent = await service.dispatch_due_messages(db, queue)
        notices = await notice_service.notify_due_notices(db, queue)
        requeued = await service.requeue_stale(db, queue, STALE_QUEUED_AFTER)
    if sent or notices or requeued:
        logger.info("communications_dispatch", scheduled=sent, notices=notices, requeued=requeued)


async def birthday_wishes(db: AsyncSession, queue: JobQueue | None, today: date) -> int:
    """Inner function (testable with the test session)."""
    settings_row = await get_school_settings_row(db)
    year_id = settings_row.current_academic_year_id if settings_row else None
    student_ids, staff_ids = await birthday_people(db, today, year_id)
    recipients = await student_recipients(db, student_ids, guardians=False)
    recipients += await staff_recipients(db, staff_ids)
    if not recipients:
        return 0
    result = await notify(
        db,
        "birthday",
        recipients,
        {},
        queue=queue,
        dedupe_key=f"birthday:{today.isoformat()}",
    )
    return result.queued + result.in_app


async def send_birthday_wishes(ctx: dict[str, Any]) -> None:
    async with open_session() as db:
        count = await birthday_wishes(db, _queue(ctx), utcnow().date())
    logger.info("birthday_wishes", sent=count)


FUNCTIONS = [deliver_messages, dispatch_scheduled_messages, send_birthday_wishes]
CRON_JOBS = [
    cron(dispatch_scheduled_messages, second={0}, unique=True, run_at_startup=False),
    cron(send_birthday_wishes, hour={7}, minute={0}, unique=True),
]
