"""Shared setup for the homework / lesson plan / downloads test suites."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta
from typing import Any

import httpx
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.academic_years.models import AcademicYear
from app.modules.academics.models import (
    SubjectGroup,
    SubjectGroupClassSection,
    SubjectGroupSubject,
)
from app.modules.core_academics.models import ClassSection, Subject
from app.modules.core_staff.models import Staff
from app.modules.core_students.models import Enrollment, Student
from app.modules.dashboard.service import school_today
from app.modules.settings.models import SchoolSettings
from app.modules.users.models import UserType
from tests.core.test_storage import PDF_BYTES, PNG_BYTES
from tests.factories import Factory, auth_headers, next_id

__all__ = ["PDF_BYTES", "PNG_BYTES", "School", "build_school", "error_code"]


@dataclass
class School:
    year: AcademicYear
    today: date
    cs: ClassSection
    other_cs: ClassSection
    maths: Subject
    science: Subject
    art: Subject  # not in the class-section's subject group
    group: SubjectGroup
    teacher: Staff
    kid: Student
    sibling: Student
    classmate: Student
    stranger: Student  # another class-section
    enrollment: Enrollment
    parent: dict[str, str]
    pupil: dict[str, str]  # the kid's own login
    classmate_pupil: dict[str, str]
    stranger_pupil: dict[str, str]

    def in_year(self, days: int) -> date:
        """``today + days`` clamped into the academic year."""
        value = self.today + timedelta(days=days)
        return min(max(value, self.year.start_date), self.year.end_date)


async def build_school(db: AsyncSession, factory: Factory) -> School:
    year = await factory.current_academic_year()
    today = await school_today(db)
    cs = await factory.class_section("Grade 7", "A")
    other_cs = await factory.class_section("Grade 8", "B")
    n = next_id()
    maths = Subject(name=f"Maths {n}", code=f"M{n}")
    science = Subject(name=f"Science {n}", code=f"S{n}")
    art = Subject(name=f"Art {n}", code=f"A{n}")
    db.add_all([maths, science, art])
    await db.flush()
    group = SubjectGroup(name=f"Group {n}", academic_year_id=year.id)
    db.add(group)
    await db.flush()
    db.add_all(
        [
            SubjectGroupSubject(subject_group_id=group.id, subject_id=maths.id),
            SubjectGroupSubject(subject_group_id=group.id, subject_id=science.id),
            SubjectGroupClassSection(
                subject_group_id=group.id, class_section_id=cs.id, academic_year_id=year.id
            ),
        ]
    )
    await db.flush()
    teacher = await factory.staff(first_name="Tina", last_name="Teach")
    kid = await factory.student(first_name="Ann", last_name="Lee")
    sibling = await factory.student(first_name="Bo", last_name="Lee")
    classmate = await factory.student(first_name="Cy", last_name="Mate")
    stranger = await factory.student(first_name="Di", last_name="Far")
    enrollment = await factory.enrollment(kid, year=year, class_section=cs, roll_no="1")
    await factory.enrollment(classmate, year=year, class_section=cs, roll_no="2")
    await factory.enrollment(sibling, year=year, class_section=other_cs, roll_no="1")
    await factory.enrollment(stranger, year=year, class_section=other_cs, roll_no="2")
    family = await factory.guardian(children=[kid, sibling], guardian_name="Sam Lee")
    parent = auth_headers(await factory.user(user_type=UserType.PARENT, guardian=family))
    pupil = auth_headers(await factory.user(user_type=UserType.STUDENT, student=kid))
    classmate_pupil = auth_headers(
        await factory.user(user_type=UserType.STUDENT, student=classmate)
    )
    stranger_pupil = auth_headers(await factory.user(user_type=UserType.STUDENT, student=stranger))
    return School(
        year=year,
        today=today,
        cs=cs,
        other_cs=other_cs,
        maths=maths,
        science=science,
        art=art,
        group=group,
        teacher=teacher,
        kid=kid,
        sibling=sibling,
        classmate=classmate,
        stranger=stranger,
        enrollment=enrollment,
        parent=parent,
        pupil=pupil,
        classmate_pupil=classmate_pupil,
        stranger_pupil=stranger_pupil,
    )


async def set_portal(db: AsyncSession, panel: str, **flags: bool) -> None:
    row = (await db.execute(select(SchoolSettings))).scalar_one()
    column = f"{panel}_portal"
    setattr(row, column, {**(getattr(row, column) or {}), **flags})
    await db.flush()


async def set_modules(db: AsyncSession, **flags: bool) -> None:
    row = (await db.execute(select(SchoolSettings))).scalar_one()
    row.modules = {**(row.modules or {}), **flags}
    await db.flush()


async def portal_upload(
    client: httpx.AsyncClient,
    headers: dict[str, str],
    name: str = "work.pdf",
    data: bytes = PDF_BYTES,
    content_type: str = "application/pdf",
) -> int:
    response = await client.post(
        "/api/v1/portal/uploads", headers=headers, files={"file": (name, data, content_type)}
    )
    assert response.status_code == 201, response.text
    return int(response.json()["id"])


def error_code(response: httpx.Response) -> str:
    body: Any = response.json()
    return str(body["error"]["code"])
