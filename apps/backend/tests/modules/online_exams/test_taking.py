"""Portal: list, start (attempt counted on start, server deadline), paper without answers,
idempotent autosave, submit + server grading, deadlines/auto-submit, ownership and toggles."""

from __future__ import annotations

from datetime import timedelta

import httpx
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db import utcnow
from app.modules.online_exams.grading import expire_overdue
from app.modules.online_exams.jobs import FUNCTIONS
from app.modules.online_exams.models import OnlineExamAnswer, OnlineExamAttempt
from tests.core.test_storage import PDF_BYTES
from tests.modules.online_exams.conftest import (
    API,
    PORTAL,
    World,
    answer,
    build_exam,
    error_code,
    item_id,
    option_id,
    set_modules,
    set_portal,
    start,
    submit,
)


def url(w: World, exam_id: int, suffix: str = "", student_id: int | None = None) -> str:
    return f"{PORTAL}/{student_id or w.kid.id}/online-exams/{exam_id}{suffix}"


async def test_list_and_detail_for_student_and_parent(
    client: httpx.AsyncClient, world: World
) -> None:
    exam = await build_exam(client, world)
    draft = await build_exam(client, world, publish=False)
    for headers in (world.pupil, world.parent):
        response = await client.get(f"{PORTAL}/{world.kid.id}/online-exams", headers=headers)
        assert response.status_code == 200, response.text
        ids = [e["id"] for e in response.json()["items"]]
        assert exam["id"] in ids
        assert draft["id"] not in ids
        row = next(e for e in response.json()["items"] if e["id"] == exam["id"])
        assert row["state"] == "open"
        assert row["can_start"] is True
        assert row["result"] is None
        assert row["question_count"] == 4
        assert row["total_marks"] == "8.00"
    detail = await client.get(url(world, exam["id"]), headers=world.parent)
    assert detail.status_code == 200
    assert detail.json()["instructions_html"] == "<p>Read carefully</p>"
    assert (await client.get(url(world, draft["id"]), headers=world.pupil)).status_code == 404


async def test_ownership_and_roles(client: httpx.AsyncClient, world: World) -> None:
    exam = await build_exam(client, world)
    # A student of another family / class cannot see or start it.
    assert (
        await client.get(url(world, exam["id"]), headers=world.stranger_pupil)
    ).status_code == 404
    response = await client.post(url(world, exam["id"], "/attempts"), headers=world.stranger_pupil)
    assert response.status_code == 404
    # The stranger's own id: not assigned (other class-section).
    response = await client.post(
        url(world, exam["id"], "/attempts", world.stranger.id), headers=world.stranger_pupil
    )
    assert response.status_code == 404
    # A sibling may not act on the kid's exam.
    response = await client.post(url(world, exam["id"], "/attempts"), headers=world.sibling_pupil)
    assert response.status_code == 404
    # Parents follow but never take the exam.
    response = await client.post(url(world, exam["id"], "/attempts"), headers=world.parent)
    assert response.status_code == 403
    assert error_code(response) == "students_only"
    # Staff use the admin API.
    response = await client.get(f"{PORTAL}/{world.kid.id}/online-exams", headers=world.admin)
    assert response.status_code == 403
    assert (await client.get(f"{PORTAL}/{world.kid.id}/online-exams")).status_code == 401


async def test_feature_and_module_toggles(
    client: httpx.AsyncClient, world: World, db: AsyncSession
) -> None:
    exam = await build_exam(client, world)
    await set_portal(db, "student", online_examination=False)
    response = await client.post(url(world, exam["id"], "/attempts"), headers=world.pupil)
    assert response.status_code == 403
    assert error_code(response) == "feature_disabled"
    # The parent panel still has it.
    assert (await client.get(url(world, exam["id"]), headers=world.parent)).status_code == 200
    await set_modules(db, online_examination=False)
    response = await client.get(url(world, exam["id"]), headers=world.parent)
    assert response.status_code == 403
    assert error_code(response) == "feature_disabled"


async def test_start_paper_has_no_answers_and_resume(
    client: httpx.AsyncClient, world: World
) -> None:
    exam = await build_exam(client, world, duration_minutes=30)
    response = await client.post(url(world, exam["id"], "/attempts"), headers=world.pupil)
    assert response.status_code == 201, response.text
    paper = response.json()
    assert paper["attempt_no"] == 1
    assert paper["status"] == "in_progress"
    assert 1700 <= paper["remaining_seconds"] <= 1800
    assert len(paper["questions"]) == 4
    raw = response.text
    assert "is_correct" not in raw
    assert "explanation" not in raw
    tf = next(q for q in paper["questions"] if q["question_type"] == "true_false")
    assert [o["text"] for o in tf["options"]] == ["True", "False"]

    again = await client.post(url(world, exam["id"], "/attempts"), headers=world.pupil)
    assert again.status_code == 200
    assert again.json()["attempt_id"] == paper["attempt_id"]
    fetched = await client.get(
        url(world, exam["id"], f"/attempts/{paper['attempt_id']}"), headers=world.pupil
    )
    assert fetched.status_code == 200
    assert fetched.json()["attempt_id"] == paper["attempt_id"]
    # The attempt is counted (and visible) as soon as it starts.
    detail = (await client.get(url(world, exam["id"]), headers=world.pupil)).json()
    assert detail["attempts_used"] == 1
    assert detail["state"] == "in_progress"
    assert detail["active_attempt_id"] == paper["attempt_id"]


async def test_deadline_is_capped_by_window_end(client: httpx.AsyncClient, world: World) -> None:
    now = utcnow()
    exam = await build_exam(
        client,
        world,
        starts_at=(now - timedelta(hours=1)).isoformat(),
        ends_at=(now + timedelta(minutes=10)).isoformat(),
        duration_minutes=60,
    )
    paper = await start(client, world, exam["id"])
    assert paper["remaining_seconds"] <= 600


async def test_window_and_attempt_limits(client: httpx.AsyncClient, world: World) -> None:
    now = utcnow()
    future = await build_exam(
        client,
        world,
        starts_at=(now + timedelta(hours=1)).isoformat(),
        ends_at=(now + timedelta(hours=3)).isoformat(),
    )
    response = await client.post(url(world, future["id"], "/attempts"), headers=world.pupil)
    assert response.status_code == 409
    assert error_code(response) == "exam_not_started"
    listed = (await client.get(f"{PORTAL}/{world.kid.id}/online-exams", headers=world.pupil)).json()
    assert next(e for e in listed["items"] if e["id"] == future["id"])["state"] == "upcoming"

    past = await build_exam(
        client,
        world,
        starts_at=(now - timedelta(hours=3)).isoformat(),
        ends_at=(now - timedelta(hours=1)).isoformat(),
    )
    response = await client.post(url(world, past["id"], "/attempts"), headers=world.pupil)
    assert response.status_code == 409
    assert error_code(response) == "exam_closed"
    listed = (await client.get(f"{PORTAL}/{world.kid.id}/online-exams", headers=world.pupil)).json()
    assert next(e for e in listed["items"] if e["id"] == past["id"])["state"] == "missed"

    once = await build_exam(client, world, attempts_allowed=1)
    paper = await start(client, world, once["id"])
    assert (await submit(client, world, once["id"], paper["attempt_id"])).status_code == 200
    response = await client.post(url(world, once["id"], "/attempts"), headers=world.pupil)
    assert response.status_code == 409
    assert error_code(response) == "no_attempts_left"


async def test_autosave_is_idempotent_and_validated(
    client: httpx.AsyncClient, world: World, db: AsyncSession
) -> None:
    exam = await build_exam(client, world)
    paper = await start(client, world, exam["id"])
    aid, eid = paper["attempt_id"], exam["id"]
    single = item_id(paper, "single_choice")
    beta = option_id(paper, "single_choice", "Beta")
    alpha = option_id(paper, "single_choice", "Alpha")
    for choice in (alpha, beta, beta):
        response = await answer(client, world, eid, aid, single, selected_option_ids=[choice])
        assert response.status_code == 200, response.text
    rows = (
        (await db.execute(select(OnlineExamAnswer).where(OnlineExamAnswer.attempt_id == aid)))
        .scalars()
        .all()
    )
    assert len(rows) == 1
    assert rows[0].selected_option_ids == [beta]
    assert response.json()["answer"]["selected_option_ids"] == [beta]

    descriptive = item_id(paper, "descriptive")
    multi = item_id(paper, "multiple_choice")
    bad = [
        (single, {"selected_option_ids": [alpha, beta]}),
        (single, {"selected_option_ids": [999999]}),
        (single, {"answer_text": "free text"}),
        (descriptive, {"selected_option_ids": [beta]}),
        (multi, {"selected_option_ids": [beta]}),  # an option of another question
        (descriptive, {"answer_text": "x", "attachment_file_id": 999999}),
        (single, {"unknown": True}),
    ]
    for target, body in bad:
        response = await answer(client, world, eid, aid, target, **body)
        assert response.status_code == 422, (target, body, response.text)
    response = await answer(client, world, eid, aid, 999999, selected_option_ids=[])
    assert response.status_code == 404
    # Saved answers come back with the paper.
    paper2 = (await client.get(url(world, eid, f"/attempts/{aid}"), headers=world.pupil)).json()
    saved = next(q for q in paper2["questions"] if q["item_id"] == single)
    assert saved["answer"]["selected_option_ids"] == [beta]
    # Another student cannot write into this attempt.
    response = await answer(
        client, world, eid, aid, single, headers=world.sibling_pupil, selected_option_ids=[beta]
    )
    assert response.status_code == 404


async def test_word_limit(client: httpx.AsyncClient, world: World) -> None:
    qid = world.questions["descriptive"]["id"]
    await client.patch(
        f"{API}/online-exam-questions/{qid}", json={"word_limit": 3}, headers=world.admin
    )
    exam = await build_exam(client, world, kinds=("descriptive",))
    paper = await start(client, world, exam["id"])
    target = item_id(paper, "descriptive")
    ok = await answer(client, world, exam["id"], paper["attempt_id"], target, answer_text="a b c")
    assert ok.status_code == 200
    response = await answer(
        client, world, exam["id"], paper["attempt_id"], target, answer_text="a b c d"
    )
    assert response.status_code == 422
    assert error_code(response) == "word_limit_exceeded"


async def test_submit_grades_on_server_without_negative_for_unanswered(
    client: httpx.AsyncClient, world: World, db: AsyncSession
) -> None:
    exam = await build_exam(client, world, negative_marking=True, marks="4", negative_marks="1")
    paper = await start(client, world, exam["id"])
    aid, eid = paper["attempt_id"], exam["id"]
    # single: correct (+4); multiple: wrong (-1); true/false and descriptive: unanswered (0).
    await answer(
        client,
        world,
        eid,
        aid,
        item_id(paper, "single_choice"),
        selected_option_ids=[option_id(paper, "single_choice", "Beta")],
    )
    await answer(
        client,
        world,
        eid,
        aid,
        item_id(paper, "multiple_choice"),
        selected_option_ids=[option_id(paper, "multiple_choice", "One")],
    )
    response = await submit(client, world, eid, aid)
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["status"] == "submitted"
    assert body["auto_submitted"] is False
    assert body["answered_count"] == 2
    assert body["question_count"] == 4
    assert "score" not in body  # results are shown only after publishing
    attempt = await db.get(OnlineExamAttempt, aid, populate_existing=True)
    assert attempt is not None
    assert str(attempt.score) == "3.00"
    assert str(attempt.negative_total) == "1.00"
    assert str(attempt.max_score) == "16.00"
    assert str(attempt.percentage) == "18.75"
    assert attempt.pending_evaluation is False  # the descriptive answer is empty
    # Idempotent: submitting again changes nothing.
    again = await submit(client, world, eid, aid)
    assert again.status_code == 200
    assert again.json()["submitted_at"] == body["submitted_at"]
    # Writes after submit are refused.
    response = await answer(
        client,
        world,
        eid,
        aid,
        item_id(paper, "true_false"),
        selected_option_ids=[option_id(paper, "true_false", "True")],
    )
    assert response.status_code == 409
    assert error_code(response) == "attempt_submitted"
    # Result is hidden until published.
    response = await client.get(url(world, eid, "/result"), headers=world.pupil)
    assert response.status_code == 409
    assert error_code(response) == "results_not_published"


async def test_late_write_auto_submits(
    client: httpx.AsyncClient, world: World, db: AsyncSession
) -> None:
    exam = await build_exam(client, world)
    paper = await start(client, world, exam["id"])
    attempt = await db.get(OnlineExamAttempt, paper["attempt_id"])
    assert attempt is not None
    attempt.started_at = utcnow() - timedelta(hours=1)
    attempt.deadline_at = utcnow() - timedelta(minutes=1)
    await db.flush()
    response = await answer(
        client,
        world,
        exam["id"],
        attempt.id,
        item_id(paper, "single_choice"),
        selected_option_ids=[option_id(paper, "single_choice", "Beta")],
    )
    assert response.status_code == 409
    assert error_code(response) == "attempt_expired"
    await db.refresh(attempt)
    assert attempt.status == "submitted"
    assert attempt.auto_submitted is True
    assert attempt.submitted_at == attempt.deadline_at
    # The abandoned attempt stays visible to staff.
    attempts = await client.get(f"{API}/online-exams/{exam['id']}/attempts", headers=world.admin)
    row = attempts.json()["items"][0]
    assert row["auto_submitted"] is True
    assert row["status"] == "submitted"


async def test_lazy_and_job_expiry(
    client: httpx.AsyncClient, world: World, db: AsyncSession
) -> None:
    exam = await build_exam(client, world)
    paper = await start(client, world, exam["id"])
    attempt = await db.get(OnlineExamAttempt, paper["attempt_id"])
    assert attempt is not None
    attempt.started_at = utcnow() - timedelta(hours=1)
    attempt.deadline_at = utcnow() - timedelta(minutes=1)
    await db.flush()
    # Lazily on the next read.
    listed = await client.get(f"{PORTAL}/{world.kid.id}/online-exams", headers=world.pupil)
    row = next(e for e in listed.json()["items"] if e["id"] == exam["id"])
    assert row["state"] == "completed"
    assert row["attempts_used"] == 1
    await db.refresh(attempt)
    assert attempt.auto_submitted is True

    # The cron job body (expire_overdue) handles attempts nobody reads.
    exam2 = await build_exam(client, world)
    paper2 = await start(client, world, exam2["id"])
    attempt2 = await db.get(OnlineExamAttempt, paper2["attempt_id"])
    assert attempt2 is not None
    attempt2.started_at = utcnow() - timedelta(hours=1)
    attempt2.deadline_at = utcnow() - timedelta(minutes=2)
    await db.flush()
    assert await expire_overdue(db) == 1
    assert await expire_overdue(db) == 0  # idempotent
    assert FUNCTIONS[0].__name__ == "auto_submit_online_exam_attempts"


async def test_descriptive_attachment_upload(
    client: httpx.AsyncClient, world: World, db: AsyncSession
) -> None:
    exam = await build_exam(client, world)
    paper = await start(client, world, exam["id"])
    aid = paper["attempt_id"]
    upload_url = url(world, exam["id"], f"/attempts/{aid}/attachments")
    response = await client.post(
        upload_url, files={"file": ("work.pdf", PDF_BYTES, "application/pdf")}, headers=world.pupil
    )
    assert response.status_code == 201, response.text
    file_id = response.json()["file_id"]
    for name, data in (("evil.php", b"<?php echo 1;"), ("fake.pdf", b"MZ\x90\x00binary")):
        bad = await client.post(upload_url, files={"file": (name, data)}, headers=world.pupil)
        assert bad.status_code == 422
        assert error_code(bad) == "file_rejected"
    assert (
        await client.post(upload_url, files={"file": ("w.pdf", PDF_BYTES)}, headers=world.parent)
    ).status_code == 403

    target = item_id(paper, "descriptive")
    response = await answer(
        client, world, exam["id"], aid, target, answer_text="See file", attachment_file_id=file_id
    )
    assert response.status_code == 200
    assert response.json()["answer"]["attachment"]["original_name"] == "work.pdf"
    # Objective questions take no file.
    response = await answer(
        client,
        world,
        exam["id"],
        aid,
        item_id(paper, "single_choice"),
        attachment_file_id=file_id,
    )
    assert response.status_code == 422


async def test_start_is_audited(client: httpx.AsyncClient, world: World) -> None:
    exam = await build_exam(client, world)
    paper = await start(client, world, exam["id"])
    await submit(client, world, exam["id"], paper["attempt_id"])
    logs = await client.get(
        f"{API}/audit-logs",
        params={"entity_type": "online_exam_attempt", "entity_id": str(paper["attempt_id"])},
        headers=world.admin,
    )
    assert {e["action"] for e in logs.json()["items"]} >= {"start", "submit"}
