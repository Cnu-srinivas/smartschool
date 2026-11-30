"""Scheduled library jobs (discovered by ``app.workers.registry``)."""

from __future__ import annotations

from typing import Any

import structlog
from arq import cron

from app.core.config import get_settings
from app.core.db import get_sessionmaker
from app.modules.library.common import today
from app.modules.library.reminders import run_due_reminders
from app.workers.queue import create_queue

logger = structlog.get_logger(__name__)


async def send_library_due_reminders(ctx: dict[str, Any]) -> dict[str, Any]:
    """Daily: remind members of books due tomorrow and of overdue books (idempotent)."""
    queue = create_queue(get_settings())
    try:
        async with get_sessionmaker()() as db:
            result = await run_due_reminders(db, queue, await today(db))
    finally:
        await queue.close()
    logger.info("library_due_reminders", **result.model_dump(mode="json"))
    return result.model_dump(mode="json")


FUNCTIONS = [send_library_due_reminders]
CRON_JOBS = [cron(send_library_due_reminders, hour={7}, minute={15}, unique=True)]
