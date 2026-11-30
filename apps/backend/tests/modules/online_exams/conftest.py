from __future__ import annotations

from dataclasses import dataclass, field
from datetime import timedelta
from typing import Any

import httpx
import pytest
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db import utcnow
from app.modules.academic_years.models import AcademicYear
from app.modules.core_academics.models import ClassSection, Subject
from app.modules.core_students.models import Enrollment, Student
from app.modules.online_exams.models import OnlineExam, OnlineExamAttempt
from app.modules.settings.models import SchoolSettings
from app.modules.users.models import UserType
from tests.factories import Factory, auth_headers, next_id

API = "/api/v1"
PORTAL = "/api/v1/portal/students"


def error_code(response: httpx.Response) -> str:
    return str(response.json()["error"]["code"])


async def make_subject(db: AsyncSession, name: str | None = None) -> Subject:
    subject = Subject(name=name or f"Subject {next_id()}")
    db.add(subject)
    await db.flush()
    return subject


def question_body(subject_id: int, kind: str = "single_choice", **extra: Any) -> dict[str, Any]:
    body: dict[str, Any] = {
        "subject_id": subject_id,
        "question_type": kind,
        "level": "medium",
        "question_html": f"<p>Question {next_id()}?</p>",
    }
    if kind == "single_choice":
        body["options"] = [
            {"text": "Alpha", "is_correct": False},
            {"text": "Beta", "is_correct": True},
            {"text": "Gamma", "is_correct": False},
        ]
    elif kind == "multiple_choice":
        body["options"] = [
            {"text": "One", "is_correct": True},
            {"text": "Two", "is_correct": False},
            {"text": "Three", "is_correct": True},
        ]
    elif kind == "true_false":
        body["true_false_answer"] = True
    body.update(extra)
    return body


@dataclass
class World:
    year: AcademicYear
    cs: ClassSection
    other_cs: ClassSection
    subject: Subject
    kid: Student
    sibling: Student
    stranger: Student
    enrollment: Enrollment
    admin: dict[str, str]
    pupil: dict[str, str]
    sibling_pupil: dict[str, str]
    stranger_pupil: dict[str, str]
    parent: dict[str, str]
    questions: dict[str, dict[str, Any]] = field(default_factory=dict)


@pytest.fixture
async def world(factory: Factory, db: AsyncSession, client: httpx.AsyncClient) -> World:
    year = await factory.current_academic_year()
    cs = await factory.class_section("OE Grade 8", "A")
    other_cs = await factory.class_section("OE Grade 9", "B")
    subject = await make_subject(db)
    kid = await factory.student(first_name="Ann", last_name="Lee")
    sibling = await factory.student(first_name="Bo", last_name="Lee")
    stranger = await factory.student(first_name="Cy", last_name="Zed")
    enrollment = await factory.enrollment(kid, year=year, class_section=cs, roll_no="1")
    await factory.enrollment(sibling, year=year, class_section=cs, roll_no="2")
    await factory.enrollment(stranger, year=year, class_section=other_cs, roll_no="1")
    family = await factory.guardian(children=[kid, sibling], guardian_name="Sam Lee")
    admin = auth_headers(await factory.user(superadmin=True))
    w = World(
        year=year,
        cs=cs,
        other_cs=other_cs,
        subject=subject,
        kid=kid,
        sibling=sibling,
        stranger=stranger,
        enrollment=enrollment,
        admin=admin,
        pupil=auth_headers(await factory.user(user_type=UserType.STUDENT, student=kid)),
        sibling_pupil=auth_headers(await factory.user(user_type=UserType.STUDENT, student=sibling)),
        stranger_pupil=auth_headers(
            await factory.user(user_type=UserType.STUDENT, student=stranger)
        ),
        parent=auth_headers(await factory.user(user_type=UserType.PARENT, guardian=family)),
    )
    for kind in ("single_choice", "multiple_choice", "true_false", "descriptive"):
        response = await client.post(
            f"{API}/online-exam-questions", json=question_body(subject.id, kind), headers=admin
        )
        assert response.status_code == 201, response.text
        w.questions[kind] = response.json()
    return w


def exam_body(**extra: Any) -> dict[str, Any]:
    now = utcnow()
    body: dict[str, Any] = {
        "title": f"Online test {next_id()}",
        "instructions_html": "<p>Read carefully</p>",
        "starts_at": (now - timedelta(hours=1)).isoformat(),
        "ends_at": (now + timedelta(hours=2)).isoformat(),
        "duration_minutes": 30,
        "attempts_allowed": 1,
        "passing_percent": "40.00",
        "negative_marking": False,
    }
    body.update(extra)
    return body


async def build_exam(
    client: httpx.AsyncClient,
    w: World,
    *,
    kinds: tuple[str, ...] = ("single_choice", "multiple_choice", "true_false", "descriptive"),
    marks: str = "2.00",
    negative_marks: str = "0.00",
    publish: bool = True,
    class_section_ids: list[int] | None = None,
    **exam_fields: Any,
) -> dict[str, Any]:
    response = await client.post(
        f"{API}/online-exams", json=exam_body(**exam_fields), headers=w.admin
    )
    assert response.status_code == 201, response.text
    exam = response.json()
    response = await client.post(
        f"{API}/online-exams/{exam['id']}/items",
        json={
            "question_ids": [w.questions[k]["id"] for k in kinds],
            "marks": marks,
            "negative_marks": negative_marks,
        },
        headers=w.admin,
    )
    assert response.status_code == 200, response.text
    response = await client.post(
        f"{API}/online-exams/{exam['id']}/students",
        json={"class_section_ids": class_section_ids or [w.cs.id]},
        headers=w.admin,
    )
    assert response.status_code == 200, response.text
    if publish:
        response = await client.post(f"{API}/online-exams/{exam['id']}/publish", headers=w.admin)
        assert response.status_code == 200, response.text
        exam = response.json()
    return exam


def option_id(paper: dict[str, Any], kind: str, text: str) -> int:
    for question in paper["questions"]:
        if question["question_type"] == kind:
            for option in question["options"]:
                if option["text"] == text:
                    return int(option["id"])
    raise AssertionError(f"no option {text} for {kind}")


def item_id(paper: dict[str, Any], kind: str) -> int:
    for question in paper["questions"]:
        if question["question_type"] == kind:
            return int(question["item_id"])
    raise AssertionError(f"no {kind} question")


async def start(client: httpx.AsyncClient, w: World, exam_id: int) -> dict[str, Any]:
    response = await client.post(
        f"{PORTAL}/{w.kid.id}/online-exams/{exam_id}/attempts", headers=w.pupil
    )
    assert response.status_code in (200, 201), response.text
    return dict(response.json())


async def answer(
    client: httpx.AsyncClient,
    w: World,
    exam_id: int,
    attempt_id: int,
    item: int,
    *,
    headers: dict[str, str] | None = None,
    student_id: int | None = None,
    **body: Any,
) -> httpx.Response:
    return await client.put(
        f"{PORTAL}/{student_id or w.kid.id}/online-exams/{exam_id}/attempts/{attempt_id}"
        f"/answers/{item}",
        json=body,
        headers=headers or w.pupil,
    )


async def submit(
    client: httpx.AsyncClient, w: World, exam_id: int, attempt_id: int
) -> httpx.Response:
    return await client.post(
        f"{PORTAL}/{w.kid.id}/online-exams/{exam_id}/attempts/{attempt_id}/submit",
        headers=w.pupil,
    )


async def close_window(db: AsyncSession, exam_id: int) -> None:
    """Move the exam window (and every attempt deadline) into the past."""
    past = utcnow() - timedelta(minutes=5)
    await db.execute(
        update(OnlineExam)
        .where(OnlineExam.id == exam_id)
        .values(starts_at=past - timedelta(hours=3), ends_at=past)
    )
    attempts = (
        await db.execute(select(OnlineExamAttempt).where(OnlineExamAttempt.status == "in_progress"))
    ).scalars()
    for attempt in attempts:
        attempt.started_at = past - timedelta(hours=1)
        attempt.deadline_at = past
    await db.flush()
    db.expire_all()


async def set_portal(db: AsyncSession, panel: str, **flags: bool) -> None:
    row = (await db.execute(select(SchoolSettings))).scalar_one()
    column = f"{panel}_portal"
    setattr(row, column, {**(getattr(row, column) or {}), **flags})
    await db.flush()


async def set_modules(db: AsyncSession, **flags: bool) -> None:
    row = (await db.execute(select(SchoolSettings))).scalar_one()
    row.modules = {**(row.modules or {}), **flags}
    await db.flush()
