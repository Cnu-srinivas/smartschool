"""Scheduled fee jobs (discovered by ``app.workers.registry``)."""

from __future__ import annotations

from typing import Any

import structlog
from arq import cron

from app.core.config import get_settings
from app.core.db import get_sessionmaker, utcnow
from app.modules.fees.reminders import run_reminders
from app.workers.queue import create_queue

logger = structlog.get_logger(__name__)


async def send_fee_reminders(ctx: dict[str, Any]) -> dict[str, Any]:
    """Daily: remind about lines due in N days / overdue by N days (idempotent per rule+line)."""
    queue = create_queue(get_settings())
    try:
        async with get_sessionmaker()() as db:
            result = await run_reminders(db, queue, utcnow().date())
    finally:
        await queue.close()
    logger.info("fee_reminders_sent", **result.model_dump(mode="json"))
    return result.model_dump(mode="json")


FUNCTIONS = [send_fee_reminders]
CRON_JOBS = [cron(send_fee_reminders, hour={6}, minute={30}, unique=True)]
