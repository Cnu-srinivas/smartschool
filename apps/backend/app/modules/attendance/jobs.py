"""Scheduled attendance jobs (discovered by app.workers.registry).

``auto_mark_absent`` runs every 15 minutes. Each run marks the unmarked students of every
class-section whose configured cut-off time (``attendance_class_section_settings.cutoff_time``,
school timezone) has passed; nothing is hard-coded. It is idempotent, so overlapping or
retried runs are harmless.
"""

from __future__ import annotations

from typing import Any

import structlog
from arq import cron

from app.core.db import get_sessionmaker
from app.modules.attendance import service

logger = structlog.get_logger(__name__)


async def auto_mark_absent(ctx: dict[str, Any]) -> int:
    async with get_sessionmaker()() as db:
        created = await service.run_auto_absent(db)
    logger.info("attendance_auto_absent_run", created=created)
    return created


FUNCTIONS = [auto_mark_absent]
CRON_JOBS = [cron(auto_mark_absent, minute={0, 15, 30, 45}, run_at_startup=False)]
