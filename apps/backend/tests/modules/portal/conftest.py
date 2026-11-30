from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.academic_years.models import AcademicYear
from app.modules.core_academics.models import ClassSection
from app.modules.core_students.models import Enrollment, Student
from app.modules.settings.models import SchoolSettings
from app.modules.users.models import UserType
from tests.factories import Factory, auth_headers

API = "/api/v1/portal"


@dataclass
class Family:
    year: AcademicYear
    cs: ClassSection
    kid: Student
    sibling: Student
    stranger: Student
    enrollment: Enrollment
    parent: dict[str, str]
    pupil: dict[str, str]  # the kid's own login
    stranger_pupil: dict[str, str]


@pytest.fixture
async def family(factory: Factory) -> Family:
    year = await factory.current_academic_year()
    cs = await factory.class_section("Grade 7", "A")
    kid = await factory.student(first_name="Ann", last_name="Lee")
    sibling = await factory.student(first_name="Bo", last_name="Lee")
    stranger = await factory.student(first_name="Cy")
    enrollment = await factory.enrollment(kid, year=year, class_section=cs, roll_no="1")
    await factory.enrollment(sibling, year=year, class_section=cs, roll_no="2")
    await factory.enrollment(stranger, year=year, class_section=cs, roll_no="3")
    guardians = await factory.guardian(
        children=[kid, sibling], father_name="Sam Lee", guardian_phone="+100200"
    )
    parent = auth_headers(await factory.user(user_type=UserType.PARENT, guardian=guardians))
    pupil = auth_headers(await factory.user(user_type=UserType.STUDENT, student=kid))
    stranger_pupil = auth_headers(await factory.user(user_type=UserType.STUDENT, student=stranger))
    return Family(year, cs, kid, sibling, stranger, enrollment, parent, pupil, stranger_pupil)


async def set_portal(db: AsyncSession, panel: str, **flags: bool) -> None:
    row = (await db.execute(select(SchoolSettings))).scalar_one()
    column = f"{panel}_portal"
    setattr(row, column, {**(getattr(row, column) or {}), **flags})
    await db.flush()


async def set_modules(db: AsyncSession, **flags: bool) -> None:
    row = (await db.execute(select(SchoolSettings))).scalar_one()
    row.modules = {**(row.modules or {}), **flags}
    await db.flush()


def error_code(body: Any) -> str:
    return str(body["error"]["code"])
