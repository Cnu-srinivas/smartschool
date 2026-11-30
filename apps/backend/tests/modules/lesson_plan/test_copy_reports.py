"""Copy old lessons (preview + idempotent apply) and the two syllabus reports."""

from __future__ import annotations

import csv
import io
from typing import Any

import httpx
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.lesson_plan.models import LessonPlanLesson, LessonPlanTopic
from tests.factories import Factory
from tests.modules.homework.helpers import School
from tests.modules.lesson_plan.test_lessons_topics import make_lessons, make_topics

API = "/api/v1/lesson-plan"


async def test_copy_preview_apply_idempotent(
    client: httpx.AsyncClient,
    db: AsyncSession,
    school: School,
    factory: Factory,
    superadmin_headers: dict,
    headers_for: Any,
) -> None:
    old_year = await factory.academic_year("2019-20")
    old = LessonPlanLesson(
        academic_year_id=old_year.id,
        class_section_id=school.cs.id,
        subject_id=school.maths.id,
        name="Algebra",
        sort_order=1,
    )
    other = LessonPlanLesson(
        academic_year_id=old_year.id,
        class_section_id=school.cs.id,
        subject_id=school.maths.id,
        name="Geometry",
        sort_order=2,
    )
    db.add_all([old, other])
    await db.flush()
    db.add_all(
        [
            LessonPlanTopic(lesson_id=old.id, name="Linear", sort_order=1),
            LessonPlanTopic(lesson_id=old.id, name="Quadratic", sort_order=2),
            LessonPlanTopic(lesson_id=other.id, name="Angles", sort_order=1),
        ]
    )
    await db.flush()
    # The target already has "algebra" with one of the topics.
    existing = (await make_lessons(client, superadmin_headers, school, "algebra"))[0]
    await make_topics(client, superadmin_headers, existing["id"], "linear")

    body = {
        "source_academic_year_id": old_year.id,
        "source_class_section_id": school.cs.id,
        "source_subject_id": school.maths.id,
        "target_class_section_id": school.cs.id,
        "target_subject_id": school.maths.id,
    }
    viewer = await headers_for("copy_old_lesson:view")
    adder = await headers_for("copy_old_lesson:add")
    years = await client.get(f"{API}/copy/years", headers=viewer)
    assert old_year.id in [y["id"] for y in years.json()]
    assert (await client.get(f"{API}/copy/years", headers=adder)).status_code == 403
    preview = await client.post(f"{API}/copy/preview", headers=viewer, json=body)
    assert preview.status_code == 200, preview.text
    result = preview.json()
    assert result["applied"] is False
    actions = {lesson["name"]: lesson["action"] for lesson in result["lessons"]}
    assert actions == {"Algebra": "merge", "Geometry": "create"}
    assert (result["lessons_to_create"], result["topics_to_create"]) == (1, 2)
    assert (await client.post(f"{API}/copy", headers=viewer, json=body)).status_code == 403
    assert (await client.post(f"{API}/copy/preview", headers=adder, json=body)).status_code == 403

    applied = await client.post(f"{API}/copy", headers=adder, json=body)
    assert applied.status_code == 200, applied.text
    assert applied.json()["applied"] is True
    lessons = await client.get(
        f"{API}/lessons",
        headers=superadmin_headers,
        params={"class_section_id": school.cs.id, "subject_id": school.maths.id},
    )
    totals = {r["name"]: r["topics_total"] for r in lessons.json()["items"]}
    assert totals == {"algebra": 2, "Geometry": 1}
    again = await client.post(f"{API}/copy", headers=adder, json=body)
    assert (again.json()["lessons_to_create"], again.json()["topics_to_create"]) == (0, 0)
    assert {lesson["action"] for lesson in again.json()["lessons"]} == {"skip"}

    subset = await client.post(
        f"{API}/copy/preview", headers=viewer, json={**body, "lesson_ids": [999999]}
    )
    assert subset.status_code == 422
    same = await client.post(
        f"{API}/copy/preview",
        headers=viewer,
        json={**body, "source_academic_year_id": school.year.id},
    )
    assert same.status_code == 422
    not_taught = await client.post(
        f"{API}/copy/preview", headers=viewer, json={**body, "target_subject_id": school.art.id}
    )
    assert not_taught.status_code == 422


async def test_reports(
    client: httpx.AsyncClient, school: School, superadmin_headers: dict, headers_for: Any
) -> None:
    lesson = (await make_lessons(client, superadmin_headers, school, "Algebra"))[0]
    topics = await make_topics(client, superadmin_headers, lesson["id"], "A", "B", "C")
    await client.put(
        f"{API}/topics/{topics[0]['id']}/status",
        headers=superadmin_headers,
        json={"completed_on": school.today.isoformat()},
    )
    await client.post(
        f"{API}/entries",
        headers=superadmin_headers,
        json={
            "topic_id": topics[0]["id"],
            "plan_date": school.today.isoformat(),
            "time_from": "08:00",
            "time_to": "09:00",
            "staff_id": school.teacher.id,
        },
    )
    syllabus_viewer = await headers_for("syllabus_status_report:view")
    teacher_viewer = await headers_for("teacher_syllabus_status_report:view")
    params = {"class_section_id": school.cs.id}
    report = await client.get(
        f"{API}/reports/syllabus-status", headers=syllabus_viewer, params=params
    )
    assert report.status_code == 200
    row = report.json()["rows"][0]
    assert (row["topics"], row["completed"], row["percentage"]) == (3, 1, "33.33")
    summary_csv = await client.get(
        f"{API}/reports/syllabus-status",
        headers=syllabus_viewer,
        params={**params, "format": "csv"},
    )
    assert summary_csv.headers["content-type"].startswith("text/csv")
    assert list(csv.reader(io.StringIO(summary_csv.text)))[1][-1] == "33.33"
    topics_csv = await client.get(
        f"{API}/reports/syllabus-status",
        headers=syllabus_viewer,
        params={**params, "format": "csv", "detail": "topics"},
    )
    assert len(list(csv.reader(io.StringIO(topics_csv.text)))) == 4
    assert (
        await client.get(f"{API}/reports/syllabus-status", headers=teacher_viewer, params=params)
    ).status_code == 403

    teacher = await client.get(
        f"{API}/reports/teacher-syllabus-status", headers=teacher_viewer, params=params
    )
    assert teacher.status_code == 200
    trow = teacher.json()["rows"][0]
    assert (trow["staff_name"], trow["plans"], trow["topics_planned"], trow["percentage"]) == (
        school.teacher.full_name,
        1,
        1,
        "33.33",
    )
    teacher_csv = await client.get(
        f"{API}/reports/teacher-syllabus-status",
        headers=teacher_viewer,
        params={**params, "format": "csv"},
    )
    assert next(iter(csv.reader(io.StringIO(teacher_csv.text))))[0] == "Teacher"
    bad = await client.get(
        f"{API}/reports/teacher-syllabus-status",
        headers=teacher_viewer,
        params={"date_from": "2030-02-01", "date_to": "2030-01-01"},
    )
    assert bad.status_code == 422
    assert (
        await client.get(f"{API}/reports/teacher-syllabus-status", headers=syllabus_viewer)
    ).status_code == 403
