from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta

import httpx
import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.academic_years.models import AcademicYear
from app.modules.core_academics.models import ClassSection
from app.modules.core_students.models import Enrollment, Student
from app.modules.settings.models import AttendanceMode, SchoolSettings
from tests.factories import Factory

SHEET = "/api/v1/attendance/sheet"


def today() -> date:
    return datetime.now(UTC).date()


def working_day(back: int = 0) -> date:
    """A non-Sunday date ``back`` or more days before today (Sunday is the default off day)."""
    day = today() - timedelta(days=back)
    while day.weekday() == 6:
        day -= timedelta(days=1)
    return day


@dataclass
class Roster:
    year: AcademicYear
    cs: ClassSection
    students: list[Student]
    enrollments: list[Enrollment]


@pytest.fixture
async def roster(factory: Factory) -> Roster:
    year = await factory.current_academic_year()
    cs = await factory.class_section("Grade 5", "A")
    students, enrollments = [], []
    for i, name in enumerate(("Ann", "Ben", "Cy")):
        student = await factory.student(first_name=name)
        enrollment = await factory.enrollment(
            student, year=year, class_section=cs, roll_no=str(i + 1)
        )
        enrollment.enrolled_on = year.start_date
        students.append(student)
        enrollments.append(enrollment)
    await factory.db.flush()
    return Roster(year, cs, students, enrollments)


async def type_ids(client: httpx.AsyncClient, headers: dict[str, str]) -> dict[str, int]:
    response = await client.get("/api/v1/attendance/types", headers=headers)
    assert response.status_code == 200, response.text
    return {t["code"]: t["id"] for t in response.json()}


async def set_mode(db: AsyncSession, mode: AttendanceMode) -> None:
    row = (await db.execute(select(SchoolSettings))).scalar_one()
    row.attendance_mode = mode
    await db.flush()


async def set_extra(db: AsyncSession, **values: object) -> None:
    row = (await db.execute(select(SchoolSettings))).scalar_one()
    extra = dict(row.extra or {})
    extra["student_attendance"] = {**extra.get("student_attendance", {}), **values}
    row.extra = extra
    await db.flush()
