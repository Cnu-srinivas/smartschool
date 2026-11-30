from __future__ import annotations

import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from tests.factories import Factory
from tests.modules.homework.helpers import School, build_school


@pytest.fixture
async def school(db: AsyncSession, factory: Factory) -> School:
    return await build_school(db, factory)
