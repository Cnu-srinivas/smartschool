"""Multi-class students: CRUD, rules, and the rosters that include them."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import httpx
import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.academic_years.models import AcademicYear
from app.modules.core_academics.models import ClassSection
from app.modules.core_students.models import Enrollment, Student
from app.modules.settings.models import SchoolSettings
from app.modules.students import service as students_service
from tests.factories import Factory
from tests.modules.attendance.conftest import working_day
from tests.modules.exams.conftest import build

API = "/api/v1"


@dataclass
class Setup:
    year: AcademicYear
    a: ClassSection
    b: ClassSection
    c: ClassSection
    ann: Student  # primary A, will attend B too
    ben: Student  # primary B
    cy: Student  # primary A
    ann_enrollment: Enrollment
    cy_enrollment: Enrollment
    loner: Student  # not enrolled this year


@pytest.fixture
async def setup(factory: Factory) -> Setup:
    year = await factory.current_academic_year()
    a = await factory.class_section("Grade 8", "A")
    b = await factory.class_section("Music", "B")
    c = await factory.class_section("Robotics", "C")
    ann = await factory.student(first_name="Ann")
    ben = await factory.student(first_name="Ben")
    cy = await factory.student(first_name="Cy")
    ann_e = await factory.enrollment(ann, year=year, class_section=a, roll_no="1")
    await factory.enrollment(ben, year=year, class_section=b, roll_no="1")
    cy_e = await factory.enrollment(cy, year=year, class_section=a, roll_no="2")
    for e in (await factory.db.execute(select(Enrollment))).scalars():
        e.enrolled_on = year.start_date
    loner = await factory.student(first_name="Lo")
    await factory.db.flush()
    return Setup(year, a, b, c, ann, ben, cy, ann_e, cy_e, loner)


async def disable_module(db: AsyncSession) -> None:
    row = (await db.execute(select(SchoolSettings))).scalar_one()
    row.modules = {**(row.modules or {}), "multi_class": False}
    await db.flush()


async def add(
    client: httpx.AsyncClient, headers: dict[str, str], student: Student, cs: ClassSection
) -> httpx.Response:
    return await client.post(
        f"{API}/multi-class-enrollments",
        headers=headers,
        json={"student_id": student.id, "class_section_id": cs.id},
    )


async def test_crud_rules_and_permissions(
    client: httpx.AsyncClient, setup: Setup, superadmin_headers: dict[str, str], headers_for: Any
) -> None:
    created = await add(client, superadmin_headers, setup.ann, setup.b)
    assert created.status_code == 201, created.text
    row = created.json()
    assert row["class_section_id"] == setup.b.id
    assert row["class_section_label"] == setup.b.label

    dup = await add(client, superadmin_headers, setup.ann, setup.b)
    assert dup.status_code == 409
    assert dup.json()["error"]["code"] == "already_assigned"
    primary = await add(client, superadmin_headers, setup.ann, setup.a)
    assert primary.status_code == 422
    assert primary.json()["error"]["code"] == "primary_class_section"
    loner = await add(client, superadmin_headers, setup.loner, setup.b)
    assert loner.status_code == 422
    assert loner.json()["error"]["code"] == "not_enrolled"
    missing_cs = await client.post(
        f"{API}/multi-class-enrollments",
        headers=superadmin_headers,
        json={"student_id": setup.ann.id, "class_section_id": 999999},
    )
    assert missing_cs.status_code == 422
    bad_body = await client.post(
        f"{API}/multi-class-enrollments", headers=superadmin_headers, json={"student_id": 0}
    )
    assert bad_body.status_code == 422
    assert bad_body.json()["error"]["code"] == "validation_error"

    viewer = await headers_for("multi_class_student:view")
    assert (await add(client, viewer, setup.cy, setup.b)).status_code == 403
    assert (
        await client.get(f"{API}/multi-class-students", headers=await headers_for())
    ).status_code == 403

    listed = await client.get(f"{API}/multi-class-students", headers=viewer)
    assert listed.status_code == 200
    items = listed.json()["items"]
    assert [i["student_id"] for i in items] == [setup.ann.id]
    assert items[0]["primary"]["class_section_id"] == setup.a.id
    assert [x["class_section_id"] for x in items[0]["extra"]] == [setup.b.id]

    in_b = await client.get(
        f"{API}/multi-class-students",
        headers=viewer,
        params={"class_section_id": setup.b.id, "only_multi_class": False},
    )
    assert {i["student_id"] for i in in_b.json()["items"]} == {setup.ann.id, setup.ben.id}

    replaced = await client.put(
        f"{API}/multi-class-students/{setup.ann.id}",
        headers=superadmin_headers,
        json={"class_section_ids": [setup.c.id]},
    )
    assert replaced.status_code == 200, replaced.text
    body = replaced.json()
    assert (body["added"], body["removed"]) == (1, 1)
    assert [x["class_section_id"] for x in body["extra"]] == [setup.c.id]
    refused = await client.put(
        f"{API}/multi-class-students/{setup.ann.id}",
        headers=superadmin_headers,
        json={"class_section_ids": [setup.a.id]},
    )
    assert refused.status_code == 422
    assert (
        await client.put(
            f"{API}/multi-class-students/{setup.ann.id}",
            headers=viewer,
            json={"class_section_ids": []},
        )
    ).status_code == 403

    extra_id = body["extra"][0]["id"]
    assert (
        await client.delete(f"{API}/multi-class-enrollments/{extra_id}", headers=viewer)
    ).status_code == 403
    gone = await client.delete(
        f"{API}/multi-class-enrollments/{extra_id}", headers=superadmin_headers
    )
    assert gone.status_code == 204
    detail = await client.get(f"{API}/multi-class-students/{setup.ann.id}", headers=viewer)
    assert detail.json()["extra"] == []
    # the enrollment itself is untouched
    assert detail.json()["primary"]["enrollment_id"] == setup.ann_enrollment.id

    logs = await client.get(
        f"{API}/audit-logs",
        headers=superadmin_headers,
        params={"entity_type": "multi_class_enrollment", "entity_id": str(row["id"])},
    )
    assert logs.json()["total"] >= 1


async def test_module_disabled(
    client: httpx.AsyncClient, setup: Setup, superadmin_headers: dict[str, str], db: AsyncSession
) -> None:
    await disable_module(db)
    response = await add(client, superadmin_headers, setup.ann, setup.b)
    assert response.status_code == 403
    assert response.json()["error"]["code"] == "module_disabled"


async def test_list_class_section_members(
    client: httpx.AsyncClient, setup: Setup, superadmin_headers: dict[str, str], db: AsyncSession
) -> None:
    assert (await add(client, superadmin_headers, setup.ann, setup.b)).status_code == 201
    members = await students_service.list_class_section_members(db, setup.b.id, setup.year.id)
    assert [s.first_name for _, s in members] == ["Ben", "Ann"]
    # the multi-class student is listed with the primary enrollment
    assert members[1][0].id == setup.ann_enrollment.id
    primary_only = await students_service.list_class_section_members(
        db, setup.b.id, setup.year.id, include_multi_class=False
    )
    assert [s.first_name for _, s in primary_only] == ["Ben"]
    assert await students_service.multi_class_enrollment_ids(db, setup.b.id) == {
        setup.ann_enrollment.id
    }
    await disable_module(db)
    off = await students_service.list_class_section_members(db, setup.b.id, setup.year.id)
    assert [s.first_name for _, s in off] == ["Ben"]


async def test_attendance_sheet_includes_multi_class_students(
    client: httpx.AsyncClient, setup: Setup, superadmin_headers: dict[str, str]
) -> None:
    assert (await add(client, superadmin_headers, setup.ann, setup.b)).status_code == 201
    day = working_day().isoformat()
    sheet = await client.get(
        f"{API}/attendance/sheet",
        headers=superadmin_headers,
        params={"class_section_id": setup.b.id, "date": day},
    )
    assert sheet.status_code == 200, sheet.text
    rows = sheet.json()["rows"]
    assert [r["full_name"] for r in rows] == ["Ben", "Ann"]
    types = {
        t["code"]: t["id"]
        for t in (await client.get(f"{API}/attendance/types", headers=superadmin_headers)).json()
    }
    saved = await client.put(
        f"{API}/attendance/sheet",
        headers=superadmin_headers,
        json={
            "class_section_id": setup.b.id,
            "date": day,
            "records": [
                {"enrollment_id": setup.ann_enrollment.id, "attendance_type_id": types["present"]}
            ],
        },
    )
    assert saved.status_code == 200, saved.text
    # Cy is not a member of B
    stranger = await client.put(
        f"{API}/attendance/sheet",
        headers=superadmin_headers,
        json={
            "class_section_id": setup.b.id,
            "date": day,
            "records": [
                {"enrollment_id": setup.cy_enrollment.id, "attendance_type_id": types["present"]}
            ],
        },
    )
    assert stranger.status_code == 422


async def test_exam_assignment_includes_multi_class_students(
    client: httpx.AsyncClient, factory: Factory, superadmin_headers: dict[str, str]
) -> None:
    sc = await build(client, factory, superadmin_headers)
    year = await factory.current_academic_year()
    other = await factory.class_section("Grade 9", "Z")
    guest = await factory.student(first_name="Guest")
    guest_e = await factory.enrollment(guest, year=year, class_section=other)
    linked = await client.post(
        f"{API}/multi-class-enrollments",
        headers=superadmin_headers,
        json={"student_id": guest.id, "class_section_id": sc.cs.id},
    )
    assert linked.status_code == 201, linked.text

    assigned = await client.post(
        sc.url("/students"), headers=superadmin_headers, json={"class_section_id": sc.cs.id}
    )
    assert assigned.status_code == 200, assigned.text
    assert assigned.json() == {"added": 1, "total": 4}
    listed = await client.get(
        sc.url("/students"), headers=superadmin_headers, params={"class_section_id": sc.cs.id}
    )
    assert guest_e.id in {r["enrollment_id"] for r in listed.json()}
    marks = await client.get(sc.marks_url(0), headers=superadmin_headers)
    assert marks.status_code == 200, marks.text
    assert "Guest" in marks.text
