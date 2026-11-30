"""Payment reconciliation cron (discovered by ``app.workers.registry``)."""

from __future__ import annotations

from typing import Any

import structlog
from arq import cron

from app.core.db import get_sessionmaker
from app.modules.payments.service import reconcile_pending

logger = structlog.get_logger(__name__)


async def reconcile_payment_intents(ctx: dict[str, Any]) -> dict[str, Any]:
    """Re-check pending online payments with the provider; expire stale ones. Idempotent."""
    async with get_sessionmaker()() as db:
        result = await reconcile_pending(db)
    logger.info("payment_intents_reconciled", **result.model_dump())
    return result.model_dump()


FUNCTIONS = [reconcile_payment_intents]
CRON_JOBS = [
    cron(reconcile_payment_intents, minute=set(range(0, 60, 10)), unique=True, run_at_startup=False)
]
