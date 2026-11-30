"""Default school settings and a current academic year."""

from __future__ import annotations

from datetime import date, timedelta

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.academic_years.models import AcademicYear
from app.modules.settings import repository as settings_repo


def academic_year_for(today: date, start_month: int) -> tuple[str, date, date]:
    start_year = today.year if today.month >= start_month else today.year - 1
    start = date(start_year, start_month, 1)
    end = date(start_year + 1, start_month, 1) - timedelta(days=1)
    name = f"{start.year}-{str(end.year)[-2:]}" if end.year != start.year else str(start.year)
    return name, start, end


async def seed_defaults(db: AsyncSession, today: date | None = None) -> dict[str, str | None]:
    row = await settings_repo.get_or_create(db)
    year: AcademicYear | None = None
    if row.current_academic_year_id is None:
        name, start, end = academic_year_for(today or date.today(), row.start_month)
        year = (
            await db.execute(select(AcademicYear).where(AcademicYear.name == name))
        ).scalar_one_or_none()
        if year is None:
            year = AcademicYear(name=name, start_date=start, end_date=end, is_active=True)
            db.add(year)
            await db.flush()
        row.current_academic_year_id = year.id
    await db.flush()
    return {"school": row.name, "current_academic_year": year.name if year else "unchanged"}
