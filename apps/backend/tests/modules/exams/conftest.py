from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

import httpx
import pytest

from app.modules.core_academics.models import ClassSection, Subject
from app.modules.core_students.models import Enrollment, Student
from tests.factories import Factory

BANDS = [
    {"min_percent": "0", "max_percent": "32.99", "grade": "F", "grade_point": "0"},
    {"min_percent": "33", "max_percent": "59.99", "grade": "C", "grade_point": "2"},
    {"min_percent": "60", "max_percent": "79.99", "grade": "B", "grade_point": "3"},
    {"min_percent": "80", "max_percent": "100", "grade": "A", "grade_point": "4"},
]


@dataclass
class Scenario:
    headers: dict[str, str]
    cs: ClassSection
    students: list[Student]
    enrollments: list[Enrollment]
    subjects: list[Subject]
    scale: dict[str, Any] = field(default_factory=dict)
    group: dict[str, Any] = field(default_factory=dict)
    exam: dict[str, Any] = field(default_factory=dict)
    papers: list[dict[str, Any]] = field(default_factory=list)
    exam_students: dict[int, int] = field(default_factory=dict)  # enrollment_id -> exam_student_id

    def url(self, suffix: str = "") -> str:
        return f"/api/v1/exams/{self.exam['id']}{suffix}"

    def marks_url(self, paper: int) -> str:
        return self.url(f"/subjects/{self.papers[paper]['id']}/marks")


async def ok(response: httpx.Response, status: int = 200) -> Any:
    assert response.status_code == status, response.text
    return response.json() if response.content else None


async def build(
    client: httpx.AsyncClient,
    factory: Factory,
    headers: dict[str, str],
    *,
    exam_type: str = "marks",
    overall_pass_percent: str | None = None,
    group_extra: dict[str, Any] | None = None,
    names: tuple[str, ...] = ("Ann", "Ben", "Cy"),
) -> Scenario:
    year = await factory.current_academic_year()
    cs = await factory.class_section(section="B")
    students, enrollments = [], []
    for i, name in enumerate(names):
        student = await factory.student(first_name=name)
        students.append(student)
        enrollments.append(
            await factory.enrollment(student, year=year, class_section=cs, roll_no=str(i + 1))
        )
    subjects = []
    for name in ("Maths", "Science"):
        subject = Subject(name=f"{name} {cs.id}")
        factory.db.add(subject)
        subjects.append(subject)
    await factory.db.flush()
    sc = Scenario(headers, cs, students, enrollments, subjects)
    sc.scale = await ok(
        await client.post(
            "/api/v1/grading-scales",
            headers=headers,
            json={"name": f"Scale {cs.id}", "bands": BANDS},
        ),
        201,
    )
    sc.group = await ok(
        await client.post(
            "/api/v1/exam-groups",
            headers=headers,
            json={
                "name": f"Group {cs.id}",
                "exam_type": exam_type,
                "grading_scale_id": sc.scale["id"],
                **(group_extra or {}),
            },
        ),
        201,
    )
    sc.exam = await ok(
        await client.post(
            "/api/v1/exams",
            headers=headers,
            json={
                "exam_group_id": sc.group["id"],
                "name": "Term 1",
                "overall_pass_percent": overall_pass_percent,
            },
        ),
        201,
    )
    for subject, (max_marks, pass_marks, credits) in zip(
        subjects, (("100", "33", "4"), ("50", "17", "2")), strict=True
    ):
        sc.papers.append(
            await ok(
                await client.post(
                    sc.url("/subjects"),
                    headers=headers,
                    json={
                        "class_section_id": cs.id,
                        "subject_id": subject.id,
                        "exam_date": "2030-03-01",
                        "start_time": "09:30:00",
                        "duration_minutes": 180,
                        "room": "101",
                        "max_marks": max_marks,
                        "pass_marks": pass_marks,
                        "credit_hours": credits,
                    },
                ),
                201,
            )
        )
    await ok(
        await client.post(sc.url("/students"), headers=headers, json={"class_section_id": cs.id})
    )
    listed = await ok(await client.get(sc.url("/students"), headers=headers))
    sc.exam_students = {row["enrollment_id"]: row["id"] for row in listed}
    return sc


async def enter(
    client: httpx.AsyncClient, sc: Scenario, paper: int, values: list[Any]
) -> httpx.Response:
    """values aligned with sc.enrollments: a number string, "absent", "exempt" or None (skip)."""
    entries = []
    for enrollment, value in zip(sc.enrollments, values, strict=True):
        if value is None:
            continue
        es = sc.exam_students[enrollment.id]
        if value in ("absent", "exempt"):
            entries.append({"exam_student_id": es, "status": value})
        else:
            entries.append({"exam_student_id": es, "status": "present", "marks": value})
    return await client.put(sc.marks_url(paper), headers=sc.headers, json={"entries": entries})


@pytest.fixture
async def scenario(client: httpx.AsyncClient, factory: Factory, superadmin_headers) -> Scenario:
    return await build(client, factory, superadmin_headers)
