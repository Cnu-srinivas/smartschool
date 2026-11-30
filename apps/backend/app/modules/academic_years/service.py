"""Academic years. The current year is ``school_settings.current_academic_year_id``."""

from __future__ import annotations

from sqlalchemy.ext.asyncio import AsyncSession

from app.core import audit
from app.core.db import delete_or_conflict
from app.core.deps import CurrentUser
from app.core.errors import Conflict, NotFound, ValidationFailed
from app.core.pagination import Page, PageParams, apply_sort, paginate
from app.modules.academic_years import repository as repo
from app.modules.academic_years.models import AcademicYear
from app.modules.academic_years.schemas import (
    AcademicYearCreate,
    AcademicYearRead,
    AcademicYearUpdate,
)
from app.modules.settings import repository as settings_repo

SORTABLE = {
    "name": AcademicYear.name,
    "start_date": AcademicYear.start_date,
    "end_date": AcademicYear.end_date,
}
FIELDS = ("name", "start_date", "end_date", "is_active")


async def _current_id(db: AsyncSession) -> int | None:
    row = await settings_repo.get(db)
    return row.current_academic_year_id if row else None


def to_read(year: AcademicYear, current_id: int | None) -> AcademicYearRead:
    read = AcademicYearRead.model_validate(year)
    read.is_current = year.id == current_id
    return read


async def get_or_404(db: AsyncSession, year_id: int) -> AcademicYear:
    year = await repo.get(db, year_id)
    if year is None:
        raise NotFound("Academic year not found")
    return year


async def list_years(
    db: AsyncSession, params: PageParams, is_active: bool | None
) -> Page[AcademicYearRead]:
    stmt = repo.list_stmt(params.search, is_active)
    stmt = apply_sort(stmt, params.sort, SORTABLE, [AcademicYear.start_date.desc()])
    years, total = await paginate(db, stmt, params)
    current = await _current_id(db)
    return Page[AcademicYearRead](
        items=[to_read(y, current) for y in years], total=total, page=params.page, size=params.size
    )


async def read_year(db: AsyncSession, year_id: int) -> AcademicYearRead:
    return to_read(await get_or_404(db, year_id), await _current_id(db))


async def read_current(db: AsyncSession) -> AcademicYearRead:
    current = await _current_id(db)
    if current is None:
        raise NotFound("No current academic year is configured")
    return to_read(await get_or_404(db, current), current)


async def create_year(
    db: AsyncSession, actor: CurrentUser, data: AcademicYearCreate
) -> AcademicYearRead:
    if await repo.name_taken(db, data.name):
        raise Conflict("An academic year with this name already exists")
    year = AcademicYear(**data.model_dump())
    db.add(year)
    await db.flush()
    await audit.record(db, actor, "create", "academic_year", year.id, audit.snapshot(year, FIELDS))
    await db.commit()
    return to_read(year, await _current_id(db))


async def update_year(
    db: AsyncSession, actor: CurrentUser, year_id: int, data: AcademicYearUpdate
) -> AcademicYearRead:
    year = await get_or_404(db, year_id)
    changes = data.model_dump(exclude_unset=True, exclude_none=True)
    if "name" in changes and await repo.name_taken(db, changes["name"], exclude_id=year.id):
        raise Conflict("An academic year with this name already exists")
    start = changes.get("start_date", year.start_date)
    end = changes.get("end_date", year.end_date)
    if start >= end:
        raise ValidationFailed("start_date must be before end_date")
    current = await _current_id(db)
    if changes.get("is_active") is False and year.id == current:
        raise Conflict("The current academic year cannot be deactivated")
    before = audit.snapshot(year, FIELDS)
    for field, value in changes.items():
        setattr(year, field, value)
    await audit.record(
        db,
        actor,
        "update",
        "academic_year",
        year.id,
        audit.diff(before, audit.snapshot(year, FIELDS)),
    )
    await db.commit()
    return to_read(year, current)


async def set_current(db: AsyncSession, actor: CurrentUser, year_id: int) -> AcademicYearRead:
    year = await get_or_404(db, year_id)
    if not year.is_active:
        raise Conflict("An inactive academic year cannot be made current")
    row = await settings_repo.get_or_create(db)
    previous = row.current_academic_year_id
    row.current_academic_year_id = year.id
    await audit.record(
        db, actor, "set_current", "academic_year", year.id, {"previous_id": previous}
    )
    await db.commit()
    return to_read(year, year.id)


async def delete_year(db: AsyncSession, actor: CurrentUser, year_id: int) -> None:
    year = await get_or_404(db, year_id)
    if year.id == await _current_id(db):
        raise Conflict("The current academic year cannot be deleted", code="in_use")
    name = year.name
    await delete_or_conflict(
        db, year, "This academic year has enrollments or other records and cannot be deleted"
    )
    await audit.record(db, actor, "delete", "academic_year", year_id, {"name": name})
    await db.commit()
