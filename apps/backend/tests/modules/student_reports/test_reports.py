"""Student information reports: data, filters, CSV, permissions; never passwords."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, date, datetime, time
from typing import Any

import httpx
import pytest
from sqlalchemy import select

from app.modules.academic_years.models import AcademicYear
from app.modules.academics.models import ClassTeacher, TimetableEntry
from app.modules.admissions.models import AdmissionStatus, OnlineAdmission
from app.modules.core_academics.models import ClassSection, Subject
from app.modules.core_staff.models import Gender
from app.modules.core_students.models import Student, StudentGuardian
from app.modules.students.models import StudentCategory
from app.modules.users.models import UserType
from tests.factories import DEFAULT_PASSWORD, Factory

API = "/api/v1/reports/students"


@dataclass
class School:
    year: AcademicYear
    a: ClassSection
    b: ClassSection
    ann: Student
    bo: Student
    cy: Student
    di: Student


@pytest.fixture
async def school(factory: Factory) -> School:
    db = factory.db
    year = await factory.current_academic_year()
    previous = await factory.academic_year(
        "2019-20", start_date=date(2019, 4, 1), end_date=date(2020, 3, 31)
    )
    a = await factory.class_section("Grade 1", "A")
    b = await factory.class_section("Grade 2", "B")
    category = StudentCategory(name="General")
    db.add(category)
    await db.flush()
    ann = await factory.student(
        first_name="Ann", gender=Gender.FEMALE, admission_date=date(2024, 6, 1),
        category_id=category.id, is_rte=True, custom_fields={"bus": "North"},
    )  # fmt: skip
    bo = await factory.student(first_name="Bo", gender=Gender.MALE, admission_date=date(2024, 7, 1))
    cy = await factory.student(first_name="Cy", gender=Gender.MALE, admission_date=date(2023, 1, 5))
    di = await factory.student(first_name="Di", gender=Gender.FEMALE, is_active=False)
    await factory.enrollment(ann, year=year, class_section=a, roll_no="1")
    await factory.enrollment(bo, year=year, class_section=a, roll_no="2")
    await factory.enrollment(cy, year=year, class_section=b, roll_no="1")
    await factory.enrollment(di, year=year, class_section=b, roll_no="2")
    await factory.enrollment(cy, year=previous, class_section=a, roll_no="9")
    family = await factory.guardian(children=[ann, bo], guardian_name="Sam", guardian_phone="+111")
    # siblings each have the shared family as their primary guardian
    for link in (await db.execute(select(StudentGuardian))).scalars():
        link.is_primary = True
    await factory.guardian(children=[cy], father_name="Max")
    await factory.user(user_type=UserType.STUDENT, student=ann, username="ann.login")
    await factory.user(user_type=UserType.PARENT, guardian=family, username="sam.parent")
    teacher = await factory.staff(first_name="Tara")
    other = await factory.staff(first_name="Omar")
    maths = Subject(name="Maths", code="M1")
    db.add(maths)
    await db.flush()
    db.add(ClassTeacher(academic_year_id=year.id, class_section_id=a.id, staff_id=teacher.id))
    db.add(
        TimetableEntry(
            academic_year_id=year.id, class_section_id=a.id, day_of_week=0,
            start_time=time(9), end_time=time(10), subject_id=maths.id, staff_id=other.id,
        )
    )  # fmt: skip
    db.add(
        OnlineAdmission(
            reference_no="REF0000001", status=AdmissionStatus.SUBMITTED, academic_year_id=year.id,
            class_section_id=a.id, first_name="Eve", gender=Gender.FEMALE,
            date_of_birth=date(2018, 1, 1), submitted_at=datetime(2024, 5, 2, tzinfo=UTC),
        )
    )  # fmt: skip
    await db.flush()
    return School(year, a, b, ann, bo, cy, di)


async def get(
    client: httpx.AsyncClient, path: str, headers: dict[str, str], **params: Any
) -> httpx.Response:
    return await client.get(f"{API}/{path}", headers=headers, params=params)


async def test_student_report_filters_csv_and_custom_columns(
    client: httpx.AsyncClient, school: School, superadmin_headers: dict[str, str], headers_for: Any
) -> None:
    created = await client.post(
        "/api/v1/custom-fields",
        headers=superadmin_headers,
        json={"entity": "student", "label": "Bus", "field_type": "text", "visible_on_table": True},
    )
    assert created.status_code == 201
    headers = await headers_for("student_report:view")
    report = await get(client, "students", headers, class_section_id=school.a.id)
    assert report.status_code == 200, report.text
    body = report.json()
    assert [r["full_name"] for r in body["items"]] == ["Ann", "Bo"]
    assert body["items"][0]["category"] == "General"
    assert body["items"][0]["custom_fields"] == {"bus": "North"}
    assert body["custom_columns"] == [{"key": "bus", "label": "Bus", "field_type": "text"}]

    females = await get(client, "students", headers, gender="female", status="all")
    assert {r["full_name"] for r in females.json()["items"]} == {"Ann", "Di"}
    rte = await get(client, "students", headers, is_rte="true")
    assert [r["full_name"] for r in rte.json()["items"]] == ["Ann"]
    disabled = await get(client, "students", headers, status="disabled")
    assert [r["full_name"] for r in disabled.json()["items"]] == ["Di"]

    csv = await get(client, "students", headers, format="csv", class_section_id=school.a.id)
    assert csv.status_code == 200
    assert csv.headers["content-type"].startswith("text/csv")
    assert 'filename="student-report.csv"' in csv.headers["content-disposition"]
    lines = csv.text.lstrip("﻿").strip().splitlines()
    assert lines[0].endswith(",Bus")
    assert len(lines) == 3

    bad = await get(client, "students", headers, gender="robot")
    assert bad.status_code == 422
    assert bad.json()["error"]["code"] == "validation_error"
    denied = await get(client, "students", await headers_for("guardian_report:view"))
    assert denied.status_code == 403


async def test_guardian_history_and_admission_reports(
    client: httpx.AsyncClient, school: School, headers_for: Any
) -> None:
    guardians = await get(
        client, "guardians", await headers_for("guardian_report:view"), class_section_id=school.a.id
    )
    assert guardians.status_code == 200
    assert {r["guardian_name"] for r in guardians.json()["items"]} == {"Sam"}

    history = await get(client, "history", await headers_for("student_history:view"), q="Cy")
    assert history.status_code == 200
    rows = history.json()["items"]
    assert len(rows) == 1
    assert next(h["academic_year_name"] for h in rows[0]["enrollments"]) == "2019-20"
    assert len(rows[0]["enrollments"]) == 2
    by_year = await get(
        client, "history", await headers_for("student_history:view"), admission_year=2023
    )
    assert [r["full_name"] for r in by_year.json()["items"]] == ["Cy"]

    adm = await headers_for("admission_report:view")
    admitted = await get(client, "admissions", adm, date_from="2024-01-01", date_to="2024-06-30")
    assert admitted.status_code == 200
    assert [r["full_name"] for r in admitted.json()["items"]] == ["Ann"]
    reversed_range = await get(
        client, "admissions", adm, date_from="2024-07-01", date_to="2024-01-01"
    )
    assert reversed_range.status_code == 422
    assert (await get(client, "admissions", await headers_for())).status_code == 403


async def test_login_credentials_never_show_passwords(
    client: httpx.AsyncClient, school: School, headers_for: Any
) -> None:
    headers = await headers_for("student_login_credential_report:view")
    report = await get(client, "login-credentials", headers, class_section_id=school.a.id)
    assert report.status_code == 200
    rows = {r["full_name"]: r for r in report.json()["items"]}
    assert rows["Ann"]["student_login"]["username"] == "ann.login"
    assert rows["Ann"]["parent_login"]["username"] == "sam.parent"
    assert rows["Bo"]["student_login"] is None
    assert set(rows["Ann"]["student_login"]) == {
        "username", "is_active", "last_login_at", "must_change_password",
    }  # fmt: skip
    csv = await get(client, "login-credentials", headers, format="csv")
    for text in (report.text, csv.text):
        assert "password_hash" not in text
        assert DEFAULT_PASSWORD not in text
        assert "$argon2" not in text
    denied = await get(client, "login-credentials", await headers_for("student_report:view"))
    assert denied.status_code == 403


async def test_class_subjects_siblings_profiles(
    client: httpx.AsyncClient, school: School, headers_for: Any
) -> None:
    subjects = await get(
        client, "class-subjects", await headers_for("class_subject_report:view"),
        class_section_id=school.a.id,
    )  # fmt: skip
    assert subjects.status_code == 200, subjects.text
    row = next(r for r in subjects.json()["items"] if r["subject_name"] == "Maths")
    assert row["teachers"] == ["Omar"]
    assert row["periods_per_week"] == 1

    siblings = await get(client, "siblings", await headers_for("sibling_report:view"))
    assert siblings.status_code == 200
    families = siblings.json()["items"]
    assert len(families) == 1
    assert families[0]["child_count"] == 2
    assert {c["full_name"] for c in families[0]["children"]} == {"Ann", "Bo"}
    csv = await get(client, "siblings", await headers_for("sibling_report:view"), format="csv")
    assert "Sam" in csv.text

    profiles = await get(
        client, "profiles", await headers_for("student_profile:view"), class_section_id=school.a.id
    )
    assert profiles.status_code == 200
    data = profiles.json()
    assert "religion" in data["fields"]
    assert data["items"][0]["values"]["guardian_name"] == "Sam"
    assert data["items"][0]["values"]["category"] == "General"
    assert (await get(client, "profiles", await headers_for())).status_code == 403


async def test_ratio_reports(client: httpx.AsyncClient, school: School, headers_for: Any) -> None:
    gender = await get(
        client, "gender-ratio", await headers_for("student_gender_ratio_report:view")
    )
    assert gender.status_code == 200
    body = gender.json()
    rows = {r["class_section_id"]: r for r in body["rows"]}
    assert rows[school.a.id]["male"] == 1
    assert rows[school.a.id]["female"] == 1
    assert rows[school.a.id]["boys_to_girls"] == "1:1.00"
    # the disabled student is not counted
    assert rows[school.b.id]["total"] == 1
    assert rows[school.b.id]["boys_to_girls"] == "1:0.00"
    assert body["totals"]["total"] == 3

    ratio = await get(
        client, "teacher-ratio", await headers_for("student_teacher_ratio_report:view")
    )
    assert ratio.status_code == 200
    by_cs = {r["class_section_id"]: r for r in ratio.json()["rows"]}
    assert by_cs[school.a.id]["teachers"] == 2
    assert by_cs[school.a.id]["students_per_teacher"] == "1.00"
    assert by_cs[school.b.id]["teachers"] == 0
    assert by_cs[school.b.id]["ratio"] is None
    assert ratio.json()["totals"]["teachers"] == 2
    csv = await get(
        client,
        "teacher-ratio",
        await headers_for("student_teacher_ratio_report:view"),
        format="csv",
    )
    assert csv.text.lstrip("﻿").startswith("Class,Students,Teachers")
    denied = await get(
        client, "teacher-ratio", await headers_for("student_gender_ratio_report:view")
    )
    assert denied.status_code == 403


async def test_online_admission_report(
    client: httpx.AsyncClient, school: School, headers_for: Any
) -> None:
    headers = await headers_for("online_admission_report:view")
    report = await get(client, "online-admissions", headers)
    assert report.status_code == 200, report.text
    body = report.json()
    assert [r["reference_no"] for r in body["items"]] == ["REF0000001"]
    assert body["status_counts"] == {"submitted": 1, "approved": 0, "rejected": 0}
    none = await get(client, "online-admissions", headers, status="approved")
    assert none.json()["total"] == 0
    assert none.json()["status_counts"]["submitted"] == 1
    later = await get(client, "online-admissions", headers, date_from="2024-06-01")
    assert later.json()["total"] == 0
    bad = await get(client, "online-admissions", headers, status="lost")
    assert bad.status_code == 422
    csv = await get(client, "online-admissions", headers, format="csv")
    assert "REF0000001" in csv.text
    assert (await get(client, "online-admissions", await headers_for())).status_code == 403
