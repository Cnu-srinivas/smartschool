"""Helpers for the cross-module wiring tests (notifications, widgets, payroll -> finance)."""

from __future__ import annotations

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.communications.models import MessageLog
from app.modules.dashboard import registry
from tests.factories import Factory
from tests.modules.hr.conftest import HrFactory


async def logs_for(db: AsyncSession, event_key: str) -> list[MessageLog]:
    rows = await db.execute(
        select(MessageLog).where(MessageLog.event_key == event_key).order_by(MessageLog.id)
    )
    return list(rows.scalars())


@pytest.fixture
def hr(db: AsyncSession, factory: Factory) -> HrFactory:
    return HrFactory(db, factory)


@pytest.fixture(autouse=True)
def _widgets_loaded() -> None:
    registry.load_widget_modules()
