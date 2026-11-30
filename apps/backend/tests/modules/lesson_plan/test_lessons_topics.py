"""Lessons and topics CRUD, syllabus status, lookups."""

from __future__ import annotations

from datetime import date, time, timedelta
from typing import Any

import httpx
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.academics.models import TimetableEntry
from tests.modules.homework.helpers import School, error_code

API = "/api/v1/lesson-plan"


async def make_lessons(
    client: httpx.AsyncClient, headers: dict[str, str], school: School, *names: str, **kw: Any
) -> list[dict[str, Any]]:
    body = {
        "class_section_id": kw.get("class_section_id", school.cs.id),
        "subject_id": kw.get("subject_id", school.maths.id),
        "names": list(names) or ["Algebra"],
    }
    response = await client.post(f"{API}/lessons", headers=headers, json=body)
    assert response.status_code == 201, response.text
    return list(response.json())


async def make_topics(
    client: httpx.AsyncClient, headers: dict[str, str], lesson_id: int, *names: str
) -> list[dict[str, Any]]:
    response = await client.post(
        f"{API}/topics", headers=headers, json={"lesson_id": lesson_id, "names": list(names)}
    )
    assert response.status_code == 201, response.text
    return list(response.json())


async def add_period(
    db: AsyncSession, school: School, *, day: int, start: time = time(9), end: time = time(10)
) -> TimetableEntry:
    period = TimetableEntry(
        academic_year_id=school.year.id,
        class_section_id=school.cs.id,
        day_of_week=day,
        start_time=start,
        end_time=end,
        subject_id=school.maths.id,
        staff_id=school.teacher.id,
        room="R1",
    )
    db.add(period)
    await db.flush()
    return period


def monday_of(school: School) -> date:
    """A Monday inside the academic year (this week's, or the year's first)."""
    monday = school.today - timedelta(days=school.today.weekday())
    if monday < school.year.start_date:
        monday = school.year.start_date + timedelta(days=(7 - school.year.start_date.weekday()) % 7)
    return monday


async def test_lessons_crud(
    client: httpx.AsyncClient, school: School, superadmin_headers: dict
) -> None:
    created = await make_lessons(client, superadmin_headers, school, "Algebra", "Geometry")
    assert [lesson["name"] for lesson in created] == ["Algebra", "Geometry"]
    assert created[0]["sort_order"] < created[1]["sort_order"]
    assert created[0]["subject_group_id"] == school.group.id
    duplicate = await client.post(
        f"{API}/lessons",
        headers=superadmin_headers,
        json={
            "class_section_id": school.cs.id,
            "subject_id": school.maths.id,
            "names": ["algebra"],
        },
    )
    assert duplicate.status_code == 409
    assert error_code(duplicate) == "name_taken"
    twice = await client.post(
        f"{API}/lessons",
        headers=superadmin_headers,
        json={"class_section_id": school.cs.id, "subject_id": school.maths.id, "names": ["X", "x"]},
    )
    assert twice.status_code == 422
    not_taught = await client.post(
        f"{API}/lessons",
        headers=superadmin_headers,
        json={"class_section_id": school.cs.id, "subject_id": school.art.id, "names": ["Paint"]},
    )
    assert not_taught.status_code == 422

    listed = await client.get(
        f"{API}/lessons",
        headers=superadmin_headers,
        params={"class_section_id": school.cs.id, "subject_id": school.maths.id, "q": "geo"},
    )
    assert [r["name"] for r in listed.json()["items"]] == ["Geometry"]
    renamed = await client.patch(
        f"{API}/lessons/{created[1]['id']}", headers=superadmin_headers, json={"name": "ALGEBRA"}
    )
    assert renamed.status_code == 409
    ok = await client.patch(
        f"{API}/lessons/{created[1]['id']}", headers=superadmin_headers, json={"name": "Shapes"}
    )
    assert ok.json()["name"] == "Shapes"
    await make_topics(client, superadmin_headers, created[0]["id"], "Equations")
    blocked = await client.delete(f"{API}/lessons/{created[0]['id']}", headers=superadmin_headers)
    assert blocked.status_code == 409
    assert error_code(blocked) == "in_use"
    deleted = await client.delete(f"{API}/lessons/{created[1]['id']}", headers=superadmin_headers)
    assert deleted.status_code == 204
    gone = await client.get(f"{API}/lessons/{created[1]['id']}", headers=superadmin_headers)
    assert gone.status_code == 404


async def test_topics_crud_and_status(
    client: httpx.AsyncClient, school: School, superadmin_headers: dict, headers_for: Any
) -> None:
    lesson = (await make_lessons(client, superadmin_headers, school, "Algebra"))[0]
    topics = await make_topics(client, superadmin_headers, lesson["id"], "Linear", "Quadratic")
    assert [t["is_completed"] for t in topics] == [False, False]
    dup = await client.post(
        f"{API}/topics",
        headers=superadmin_headers,
        json={"lesson_id": lesson["id"], "names": ["linear"]},
    )
    assert dup.status_code == 409
    missing_lesson = await client.post(
        f"{API}/topics", headers=superadmin_headers, json={"lesson_id": 999999, "names": ["x"]}
    )
    assert missing_lesson.status_code == 404
    listed = await client.get(
        f"{API}/topics", headers=superadmin_headers, params={"lesson_id": lesson["id"]}
    )
    assert listed.json()["total"] == 2
    edited = await client.patch(
        f"{API}/topics/{topics[1]['id']}", headers=superadmin_headers, json={"name": "Quadratics"}
    )
    assert edited.json()["name"] == "Quadratics"

    editor = await headers_for("syllabus_status:edit")
    viewer = await headers_for("syllabus_status:view")
    future = school.year.end_date.replace(year=school.year.end_date.year + 1)
    bad = await client.put(
        f"{API}/topics/{topics[0]['id']}/status",
        headers=editor,
        json={"completed_on": future.isoformat()},
    )
    assert bad.status_code == 422
    denied = await client.put(
        f"{API}/topics/{topics[0]['id']}/status",
        headers=viewer,
        json={"completed_on": school.today.isoformat()},
    )
    assert denied.status_code == 403
    done = await client.put(
        f"{API}/topics/{topics[0]['id']}/status",
        headers=editor,
        json={"completed_on": school.today.isoformat()},
    )
    assert done.status_code == 200
    assert done.json()["is_completed"] is True
    status = await client.get(
        f"{API}/syllabus-status", headers=viewer, params={"class_section_id": school.cs.id}
    )
    assert status.status_code == 200
    subject = status.json()["subjects"][0]
    assert (subject["topics_total"], subject["topics_completed"], subject["percentage"]) == (
        2,
        1,
        "50.00",
    )
    completed = await client.get(
        f"{API}/topics", headers=superadmin_headers, params={"completed": "true"}
    )
    assert [t["id"] for t in completed.json()["items"]] == [topics[0]["id"]]
    undone = await client.put(
        f"{API}/topics/{topics[0]['id']}/status", headers=editor, json={"completed_on": None}
    )
    assert undone.json()["completed_on"] is None
    assert (
        await client.delete(f"{API}/topics/{topics[1]['id']}", headers=superadmin_headers)
    ).status_code == 204


async def test_permissions(client: httpx.AsyncClient, school: School, headers_for: Any) -> None:
    nobody = await headers_for()
    lesson_viewer = await headers_for("lesson:view")
    for method, path in (
        ("get", "/lessons"),
        ("get", "/topics"),
        ("get", "/entries"),
        ("get", f"/syllabus-status?class_section_id={school.cs.id}"),
        ("get", f"/subject-options?class_section_id={school.cs.id}"),
        ("get", "/staff-options"),
        ("get", "/periods?class_section_id=1"),
    ):
        response = await client.request(method, f"{API}{path}", headers=nobody)
        assert response.status_code == 403, path
    body = {"class_section_id": school.cs.id, "subject_id": school.maths.id, "names": ["A"]}
    assert (
        await client.post(f"{API}/lessons", headers=lesson_viewer, json=body)
    ).status_code == 403
    assert (
        await client.post(
            f"{API}/topics", headers=lesson_viewer, json={"lesson_id": 1, "names": ["a"]}
        )
    ).status_code == 403
    assert (await client.delete(f"{API}/lessons/1", headers=lesson_viewer)).status_code == 403
    assert (await client.get(f"{API}/lessons", headers=school.pupil)).status_code == 403


async def test_lookups(
    client: httpx.AsyncClient, db: AsyncSession, school: School, headers_for: Any
) -> None:
    headers = await headers_for("lesson_plan:view")
    subjects = await client.get(
        f"{API}/subject-options", headers=headers, params={"class_section_id": school.cs.id}
    )
    assert {s["id"] for s in subjects.json()} == {school.maths.id, school.science.id}
    monday = await add_period(db, school, day=0)
    await add_period(db, school, day=2, start=time(11), end=time(12))
    periods = await client.get(
        f"{API}/periods", headers=headers, params={"class_section_id": school.cs.id}
    )
    assert len(periods.json()) == 2
    teacher = await client.get(
        f"{API}/periods", headers=headers, params={"staff_id": school.teacher.id}
    )
    assert len(teacher.json()) == 2
    on_monday = await client.get(
        f"{API}/periods",
        headers=headers,
        params={"class_section_id": school.cs.id, "date": monday_of(school).isoformat()},
    )
    assert [p["id"] for p in on_monday.json()] == [monday.id]
    assert on_monday.json()[0]["staff"]["name"] == school.teacher.full_name
    neither = await client.get(f"{API}/periods", headers=headers)
    assert neither.status_code == 422
    staff = await client.get(f"{API}/staff-options", headers=headers, params={"q": "Tina"})
    assert school.teacher.id in [s["id"] for s in staff.json()["items"]]
