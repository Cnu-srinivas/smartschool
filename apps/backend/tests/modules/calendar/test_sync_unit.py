"""Unit tests of ``attendance.service.sync_owned_holidays`` (the annual calendar's hook)."""

from __future__ import annotations

from datetime import date

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.attendance.models import AttendanceHoliday
from app.modules.attendance.service import sync_owned_holidays
from tests.factories import Factory

D1, D2, D3 = date(2031, 1, 1), date(2031, 1, 2), date(2031, 1, 3)


async def _rows(db: AsyncSession) -> dict[tuple[date, int | None], AttendanceHoliday]:
    stmt = select(AttendanceHoliday).where(AttendanceHoliday.date.between(D1, D3))
    return {(h.date, h.class_section_id): h for h in (await db.execute(stmt)).scalars()}


async def test_creates_keeps_renames_and_deletes_only_owned_rows(
    db: AsyncSession, factory: Factory
) -> None:
    cs = await factory.class_section()
    db.add(AttendanceHoliday(date=D2, name="Manual"))
    await db.flush()

    owned = await sync_owned_holidays(
        db, None, owned_ids=[], wanted={(D1, None), (D2, None), (D3, cs.id)}, name="A"
    )
    # D2 already had a (foreign) row: not created, not owned.
    assert set(owned) == {(D1, None), (D3, cs.id)}
    rows = await _rows(db)
    assert rows[(D2, None)].name == "Manual"
    assert rows[(D1, None)].name == "A"

    owned2 = await sync_owned_holidays(
        db, None, owned_ids=owned.values(), wanted={(D1, None)}, name="B"
    )
    assert owned2 == {(D1, None): owned[(D1, None)]}  # same row, kept
    rows = await _rows(db)
    assert rows[(D1, None)].name == "B"
    assert (D3, cs.id) not in rows
    assert rows[(D2, None)].name == "Manual"  # never touched

    assert await sync_owned_holidays(db, None, owned_ids=owned2.values(), wanted=(), name="B") == {}
    assert set(await _rows(db)) == {(D2, None)}


async def test_section_day_is_skipped_when_the_school_is_already_off(
    db: AsyncSession, factory: Factory
) -> None:
    cs = await factory.class_section()
    db.add(AttendanceHoliday(date=D1, name="School-wide"))
    await db.flush()
    owned = await sync_owned_holidays(
        db, None, owned_ids=[], wanted={(D1, cs.id), (D2, cs.id)}, name="Trip"
    )
    assert set(owned) == {(D2, cs.id)}
    # Stale ids (rows deleted elsewhere) are ignored and the day is recreated.
    await db.delete((await _rows(db))[(D2, cs.id)])
    await db.flush()
    again = await sync_owned_holidays(
        db, None, owned_ids=owned.values(), wanted={(D2, cs.id)}, name="Trip"
    )
    assert set(again) == {(D2, cs.id)}
    assert again[(D2, cs.id)] != owned[(D2, cs.id)]
