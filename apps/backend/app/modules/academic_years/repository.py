from __future__ import annotations

from typing import Any

from sqlalchemy import Select, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.pagination import like_pattern
from app.modules.academic_years.models import AcademicYear


def list_stmt(search: str | None, is_active: bool | None) -> Select[Any]:
    stmt = select(AcademicYear)
    if search:
        stmt = stmt.where(AcademicYear.name.ilike(like_pattern(search), escape="\\"))
    if is_active is not None:
        stmt = stmt.where(AcademicYear.is_active.is_(is_active))
    return stmt


async def get(db: AsyncSession, year_id: int) -> AcademicYear | None:
    return await db.get(AcademicYear, year_id)


async def name_taken(db: AsyncSession, name: str, exclude_id: int | None = None) -> bool:
    stmt = select(AcademicYear.id).where(func.lower(AcademicYear.name) == name.lower())
    if exclude_id is not None:
        stmt = stmt.where(AcademicYear.id != exclude_id)
    return (await db.execute(stmt)).first() is not None
