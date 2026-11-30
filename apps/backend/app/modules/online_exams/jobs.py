"""Scheduled online-exam jobs (discovered by app.workers.registry).

``auto_submit_online_exam_attempts`` runs every minute and auto-submits (grades) attempts whose
server-side deadline has passed. It is idempotent; the same expiry also happens lazily when an
attempt, an exam's attempts or its results are next read, so a stopped worker never leaves an
attempt open for ever.
"""

from __future__ import annotations

from typing import Any

import structlog
from arq import cron

from app.core.db import get_sessionmaker
from app.modules.online_exams.grading import expire_overdue

logger = structlog.get_logger(__name__)


async def auto_submit_online_exam_attempts(ctx: dict[str, Any]) -> int:
    async with get_sessionmaker()() as db:
        count = await expire_overdue(db)
        await db.commit()
    if count:
        logger.info("online_exam_auto_submit_run", submitted=count)
    return count


FUNCTIONS = [auto_submit_online_exam_attempts]
CRON_JOBS = [cron(auto_submit_online_exam_attempts, second={0}, run_at_startup=False)]
