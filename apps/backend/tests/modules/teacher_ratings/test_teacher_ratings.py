"""Teacher ratings: portal rating with ownership and toggles, moderation, averages."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import time
from decimal import Decimal
from typing import Any

import httpx
import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.academics.models import ClassTeacher, TimetableEntry
from app.modules.core_academics.models import Subject
from app.modules.core_staff.models import Staff
from app.modules.core_students.models import Student
from app.modules.multi_class.models import MultiClassEnrollment
from app.modules.settings.models import SchoolSettings
from app.modules.teacher_ratings.service import average
from app.modules.users.models import UserType
from tests.factories import Factory, auth_headers

API = "/api/v1"


@dataclass
class Setup:
    kid: Student
    sibling: Student
    stranger: Student
    class_teacher: Staff
    subject_teacher: Staff
    club_teacher: Staff
    outsider: Staff
    pupil: dict[str, str]
    parent: dict[str, str]
    stranger_pupil: dict[str, str]


@pytest.fixture
async def setup(factory: Factory) -> Setup:
    db = factory.db
    year = await factory.current_academic_year()
    cs = await factory.class_section("Grade 4", "A")
    club = await factory.class_section("Chess", "C")
    other_cs = await factory.class_section("Grade 9", "D")
    kid = await factory.student(first_name="Ann")
    sibling = await factory.student(first_name="Bo")
    stranger = await factory.student(first_name="Cy")
    await factory.enrollment(kid, year=year, class_section=cs)
    await factory.enrollment(sibling, year=year, class_section=other_cs)
    await factory.enrollment(stranger, year=year, class_section=other_cs)
    class_teacher = await factory.staff(first_name="Tara")
    subject_teacher = await factory.staff(first_name="Omar")
    club_teacher = await factory.staff(first_name="Kim")
    outsider = await factory.staff(first_name="Zed")
    maths = Subject(name="Maths")
    db.add(maths)
    await db.flush()
    db.add(
        ClassTeacher(academic_year_id=year.id, class_section_id=cs.id, staff_id=class_teacher.id)
    )
    db.add(
        ClassTeacher(academic_year_id=year.id, class_section_id=other_cs.id, staff_id=outsider.id)
    )
    for cs_id, staff_id in ((cs.id, subject_teacher.id), (club.id, club_teacher.id)):
        db.add(
            TimetableEntry(
                academic_year_id=year.id, class_section_id=cs_id, day_of_week=1,
                start_time=time(9), end_time=time(10), subject_id=maths.id, staff_id=staff_id,
            )
        )  # fmt: skip
    db.add(
        MultiClassEnrollment(student_id=kid.id, academic_year_id=year.id, class_section_id=club.id)
    )
    family = await factory.guardian(children=[kid, sibling])
    await db.flush()
    pupil = auth_headers(await factory.user(user_type=UserType.STUDENT, student=kid))
    parent = auth_headers(await factory.user(user_type=UserType.PARENT, guardian=family))
    stranger_pupil = auth_headers(await factory.user(user_type=UserType.STUDENT, student=stranger))
    return Setup(
        kid, sibling, stranger, class_teacher, subject_teacher, club_teacher, outsider,
        pupil, parent, stranger_pupil,
    )  # fmt: skip


def test_average_rounding() -> None:
    assert average([]) is None
    assert average([5]) == Decimal("5.00")
    assert average([4, 5, 5]) == Decimal("4.67")
    assert average([1, 2]) == Decimal("1.50")
    assert average([3, 4, 4]) == Decimal("3.67")


async def rate(
    client: httpx.AsyncClient, headers: dict[str, str], student: Student, staff: Staff, **body: Any
) -> httpx.Response:
    return await client.post(
        f"{API}/portal/students/{student.id}/teacher-ratings",
        headers=headers,
        json={"staff_id": staff.id, "rating": 5, **body},
    )


async def test_portal_teachers_and_rating(
    client: httpx.AsyncClient, setup: Setup, superadmin_headers: dict[str, str]
) -> None:
    listed = await client.get(f"{API}/portal/students/{setup.kid.id}/teachers", headers=setup.pupil)
    assert listed.status_code == 200, listed.text
    teachers = {t["full_name"]: t for t in listed.json()["teachers"]}
    assert set(teachers) == {"Tara", "Omar", "Kim"}  # class, subject and multi-class teachers
    assert teachers["Tara"]["is_class_teacher"]
    assert teachers["Omar"]["subjects"] == ["Maths"]

    created = await rate(client, setup.pupil, setup.kid, setup.class_teacher, comment="Great")
    assert created.status_code == 201, created.text
    assert created.json()["status"] == "pending"
    again = await rate(client, setup.pupil, setup.kid, setup.class_teacher, rating=3)
    assert again.status_code == 409
    assert again.json()["error"]["code"] == "already_rated"
    # the parent is a different rater
    by_parent = await rate(client, setup.parent, setup.kid, setup.class_teacher, rating=4)
    assert by_parent.status_code == 201

    outsider = await rate(client, setup.pupil, setup.kid, setup.outsider)
    assert outsider.status_code == 422
    assert outsider.json()["error"]["code"] == "not_your_teacher"
    invalid = await rate(client, setup.pupil, setup.kid, setup.subject_teacher, rating=6)
    assert invalid.status_code == 422
    assert invalid.json()["error"]["code"] == "validation_error"

    mine = await client.get(f"{API}/portal/students/{setup.kid.id}/teachers", headers=setup.pupil)
    tara = next(t for t in mine.json()["teachers"] if t["full_name"] == "Tara")
    assert tara["my_rating"]["rating"] == 5
    assert tara["my_rating"]["comment"] == "Great"

    # ownership: a student cannot use a sibling or stranger, a parent not another family
    for headers, target in (
        (setup.pupil, setup.sibling),
        (setup.stranger_pupil, setup.kid),
        (setup.parent, setup.stranger),
    ):
        assert (
            await client.get(f"{API}/portal/students/{target.id}/teachers", headers=headers)
        ).status_code == 404
        assert (await rate(client, headers, target, setup.outsider)).status_code == 404
    # staff cannot use the portal endpoints
    staff = await client.get(
        f"{API}/portal/students/{setup.kid.id}/teachers", headers=superadmin_headers
    )
    assert staff.status_code == 403


async def test_feature_toggle(client: httpx.AsyncClient, setup: Setup, db: AsyncSession) -> None:
    row = (await db.execute(select(SchoolSettings))).scalar_one()
    row.student_portal = {**(row.student_portal or {}), "teachers_rating": False}
    await db.flush()
    off = await client.get(f"{API}/portal/students/{setup.kid.id}/teachers", headers=setup.pupil)
    assert off.status_code == 403
    assert off.json()["error"]["code"] == "feature_disabled"
    assert (await rate(client, setup.pupil, setup.kid, setup.class_teacher)).status_code == 403
    # the parent panel is still on
    on = await client.get(f"{API}/portal/students/{setup.kid.id}/teachers", headers=setup.parent)
    assert on.status_code == 200


async def test_moderation_and_summary(
    client: httpx.AsyncClient, setup: Setup, superadmin_headers: dict[str, str], headers_for: Any
) -> None:
    first = (await rate(client, setup.pupil, setup.kid, setup.class_teacher, rating=5)).json()
    second = (await rate(client, setup.parent, setup.kid, setup.class_teacher, rating=4)).json()
    third = (await rate(client, setup.pupil, setup.kid, setup.subject_teacher, rating=2)).json()

    viewer = await headers_for("teacher_rating:view")
    listed = await client.get(f"{API}/teacher-ratings", headers=viewer)
    assert listed.status_code == 200
    assert listed.json()["total"] == 3
    by_id = {r["id"]: r for r in listed.json()["items"]}
    assert by_id[first["id"]]["rater_type"] == "student"
    assert by_id[first["id"]]["rater_name"] == "Ann"
    assert by_id[second["id"]]["rater_type"] == "parent"
    assert by_id[second["id"]]["student_name"] == "Ann"

    assert (
        await client.post(f"{API}/teacher-ratings/{first['id']}/approve", headers=viewer)
    ).status_code == 403
    assert (
        await client.get(f"{API}/teacher-ratings", headers=await headers_for())
    ).status_code == 403
    for rid in (first["id"], second["id"]):
        approved = await client.post(
            f"{API}/teacher-ratings/{rid}/approve", headers=superadmin_headers
        )
        assert approved.status_code == 200
        assert approved.json()["status"] == "approved"
    hidden = await client.post(
        f"{API}/teacher-ratings/{third['id']}/hide", headers=superadmin_headers
    )
    assert hidden.status_code == 200
    assert hidden.json()["moderated_by"] == "root"
    missing = await client.post(f"{API}/teacher-ratings/999999/hide", headers=superadmin_headers)
    assert missing.status_code == 404

    summary = await client.get(f"{API}/teacher-ratings/summary", headers=viewer)
    assert summary.status_code == 200
    rows = {r["staff_name"]: r for r in summary.json()["items"]}
    assert rows["Tara"]["average"] == "4.50"
    assert rows["Tara"]["approved_count"] == 2
    assert rows["Tara"]["distribution"] == {"1": 0, "2": 0, "3": 0, "4": 1, "5": 1}
    assert rows["Omar"]["average"] is None
    assert rows["Omar"]["hidden_count"] == 1

    pending = await client.get(
        f"{API}/teacher-ratings", headers=viewer, params={"status": "approved"}
    )
    assert pending.json()["total"] == 2
    bad = await client.get(f"{API}/teacher-ratings", headers=viewer, params={"status": "nope"})
    assert bad.status_code == 422

    assert (
        await client.delete(f"{API}/teacher-ratings/{third['id']}", headers=viewer)
    ).status_code == 403
    deleter = await headers_for("teacher_rating:delete")
    assert (
        await client.delete(f"{API}/teacher-ratings/{third['id']}", headers=deleter)
    ).status_code == 204
    logs = await client.get(
        f"{API}/audit-logs",
        headers=superadmin_headers,
        params={"entity_type": "teacher_rating", "entity_id": str(third["id"])},
    )
    assert {e["action"] for e in logs.json()["items"]} == {"create", "hide", "delete"}
