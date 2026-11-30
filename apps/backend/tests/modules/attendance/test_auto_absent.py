from __future__ import annotations

from datetime import UTC, datetime, time, timedelta

import httpx
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.attendance import service
from app.modules.attendance.models import (
    AttendanceClassSectionSetting,
    AttendanceHoliday,
    AttendanceSource,
    StudentAttendance,
)
from app.modules.settings.models import AttendanceMode
from tests.modules.attendance.conftest import (
    SHEET,
    Roster,
    set_extra,
    set_mode,
    type_ids,
    working_day,
)


def moment(hour: int, minute: int = 0):
    day = working_day()
    return datetime(day.year, day.month, day.day, hour, minute, tzinfo=UTC)


async def _rows(db: AsyncSession) -> list[StudentAttendance]:
    return list((await db.execute(select(StudentAttendance))).scalars().all())


async def _cutoff(db: AsyncSession, roster: Roster, at: time | None) -> None:
    db.add(AttendanceClassSectionSetting(class_section_id=roster.cs.id, cutoff_time=at))
    await db.flush()


async def test_marks_unmarked_students_after_cutoff(
    client: httpx.AsyncClient, superadmin_headers, roster: Roster, db: AsyncSession
):
    types = await type_ids(client, superadmin_headers)
    await client.put(
        SHEET,
        headers=superadmin_headers,
        json={
            "class_section_id": roster.cs.id,
            "date": working_day().isoformat(),
            "records": [
                {"enrollment_id": roster.enrollments[0].id, "attendance_type_id": types["present"]}
            ],
        },
    )
    await _cutoff(db, roster, time(9, 30))

    assert await service.run_auto_absent(db, now=moment(9, 0)) == 0  # before the cut-off
    assert await service.run_auto_absent(db, now=moment(9, 30)) == 2
    rows = {r.enrollment_id: r for r in await _rows(db)}
    assert rows[roster.enrollments[0].id].attendance_type_id == types["present"]
    for enrollment in roster.enrollments[1:]:
        assert rows[enrollment.id].attendance_type_id == types["absent"]
        assert rows[enrollment.id].source is AttendanceSource.AUTO_ABSENT
    # Idempotent: a second run creates nothing.
    assert await service.run_auto_absent(db, now=moment(10, 0)) == 0


async def test_skips_holidays_weekly_off_period_mode_and_no_cutoff(
    roster: Roster, db: AsyncSession
):
    await _cutoff(db, roster, None)
    assert await service.run_auto_absent(db, now=moment(12)) == 0

    setting = (await db.execute(select(AttendanceClassSectionSetting))).scalar_one()
    setting.cutoff_time = time(9)
    holiday = AttendanceHoliday(date=working_day(), name="Strike", class_section_id=roster.cs.id)
    db.add(holiday)
    await db.flush()
    assert await service.run_auto_absent(db, now=moment(12)) == 0
    await db.delete(holiday)
    await db.flush()

    await set_extra(db, weekly_off_days=[working_day().weekday()])
    assert await service.run_auto_absent(db, now=moment(12)) == 0
    await set_extra(db, weekly_off_days=[6], auto_absent_enabled=False)
    assert await service.run_auto_absent(db, now=moment(12)) == 0
    await set_extra(db, auto_absent_enabled=True)

    await set_mode(db, AttendanceMode.PERIOD)
    assert await service.run_auto_absent(db, now=moment(12)) == 0
    await set_mode(db, AttendanceMode.DAILY)
    assert await service.run_auto_absent(db, now=moment(12)) == 3


async def test_cutoff_uses_school_timezone(roster: Roster, db: AsyncSession):
    from app.modules.settings.models import SchoolSettings

    row = (await db.execute(select(SchoolSettings))).scalar_one()
    row.timezone = "Asia/Kolkata"  # UTC+05:30
    await _cutoff(db, roster, time(10, 0))
    # 04:00 UTC = 09:30 IST: before the 10:00 local cut-off.
    assert await service.run_auto_absent(db, now=moment(4, 0)) == 0
    assert await service.run_auto_absent(db, now=moment(4, 45)) == 3
    count = (await db.execute(select(func.count()).select_from(StudentAttendance))).scalar_one()
    assert count == 3
    _ = timedelta
