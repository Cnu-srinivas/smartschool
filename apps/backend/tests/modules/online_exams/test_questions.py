"""Question bank: CRUD, validation, sanitising, locking, images and CSV import."""

from __future__ import annotations

from typing import Any

import httpx
from sqlalchemy.ext.asyncio import AsyncSession

from tests.core.test_storage import PDF_BYTES, PNG_BYTES
from tests.modules.online_exams.conftest import (
    API,
    World,
    build_exam,
    error_code,
    item_id,
    make_subject,
    question_body,
    start,
)

Q = f"{API}/online-exam-questions"


async def test_create_each_type_and_read_back(client: httpx.AsyncClient, world: World) -> None:
    single = world.questions["single_choice"]
    assert [o["is_correct"] for o in single["options"]] == [False, True, False]
    assert single["subject_name"] == world.subject.name
    tf = world.questions["true_false"]
    assert [o["text"] for o in tf["options"]] == ["True", "False"]
    assert tf["true_false_answer"] is True
    assert world.questions["descriptive"]["options"] == []

    response = await client.get(
        Q,
        params={"subject_id": world.subject.id, "question_type": "true_false"},
        headers=world.admin,
    )
    assert response.status_code == 200
    assert [q["id"] for q in response.json()["items"]] == [tf["id"]]

    response = await client.get(f"{Q}/{single['id']}", headers=world.admin)
    assert response.status_code == 200
    assert response.json()["exam_count"] == 0


async def test_question_html_is_sanitised(client: httpx.AsyncClient, world: World) -> None:
    body = question_body(
        world.subject.id,
        question_html=(
            '<p onclick="x()">Hi<script>alert(1)</script><a href="javascript:x">l</a></p>'
        ),
        explanation_html="<b>why</b><iframe src='//evil'></iframe>",
    )
    response = await client.post(Q, json=body, headers=world.admin)
    assert response.status_code == 201
    data = response.json()
    assert "script" not in data["question_html"]
    assert "onclick" not in data["question_html"]
    assert "javascript" not in data["question_html"]
    assert data["explanation_html"] == "<b>why</b>"

    body = question_body(world.subject.id, question_html="<script>only</script>")
    response = await client.post(Q, json=body, headers=world.admin)
    assert response.status_code == 422


async def test_answer_shape_validation(client: httpx.AsyncClient, world: World) -> None:
    sid = world.subject.id
    bad = [
        question_body(
            sid, options=[{"text": "a", "is_correct": True}, {"text": "b", "is_correct": True}]
        ),
        question_body(sid, options=[{"text": "a", "is_correct": True}]),
        question_body(sid, "multiple_choice", options=[{"text": "a"}, {"text": "b"}]),
        question_body(sid, "true_false", true_false_answer=None),
        question_body(sid, "descriptive", options=[{"text": "a"}, {"text": "b"}]),
        question_body(sid, "single_choice", word_limit=10),
        question_body(sid, options=[{"text": "Same", "is_correct": True}, {"text": "same"}]),
        {**question_body(sid), "unknown": 1},
    ]
    for body in bad:
        response = await client.post(Q, json=body, headers=world.admin)
        assert response.status_code == 422, body
        assert error_code(response) == "validation_error"
    response = await client.post(Q, json=question_body(999_999), headers=world.admin)
    assert response.status_code == 422


async def test_permissions(client: httpx.AsyncClient, world: World, headers_for: Any) -> None:
    nobody = await headers_for()
    qid = world.questions["single_choice"]["id"]
    assert (await client.get(Q, headers=nobody)).status_code == 403
    assert (
        await client.post(Q, json=question_body(world.subject.id), headers=nobody)
    ).status_code == 403
    assert (
        await client.patch(f"{Q}/{qid}", json={"level": "high"}, headers=nobody)
    ).status_code == 403
    assert (await client.delete(f"{Q}/{qid}", headers=nobody)).status_code == 403
    viewer = await headers_for("question_bank:view")
    assert (await client.get(Q, headers=viewer)).status_code == 200
    response = await client.post(Q, json=question_body(world.subject.id), headers=viewer)
    assert response.status_code == 403
    assert error_code(response) == "permission_denied"
    # Portal users never reach the bank.
    assert (await client.get(Q, headers=world.pupil)).status_code == 403


async def test_update_and_type_change(client: httpx.AsyncClient, world: World) -> None:
    qid = world.questions["single_choice"]["id"]
    response = await client.patch(
        f"{Q}/{qid}",
        json={"level": "high", "question_html": "<p>Edited</p>"},
        headers=world.admin,
    )
    assert response.status_code == 200
    assert response.json()["level"] == "high"
    assert response.json()["question_html"] == "<p>Edited</p>"
    assert len(response.json()["options"]) == 3  # options untouched

    response = await client.patch(
        f"{Q}/{qid}",
        json={"question_type": "true_false", "true_false_answer": False},
        headers=world.admin,
    )
    assert response.status_code == 200
    assert response.json()["true_false_answer"] is False

    response = await client.patch(
        f"{Q}/{qid}", json={"question_type": "single_choice"}, headers=world.admin
    )
    assert response.status_code == 422  # a choice question needs options

    logs = await client.get(
        f"{API}/audit-logs",
        params={"entity_type": "online_exam_question", "entity_id": str(qid)},
        headers=world.admin,
    )
    assert {e["action"] for e in logs.json()["items"]} >= {"create", "update"}


async def test_locked_and_in_use_rules(client: httpx.AsyncClient, world: World) -> None:
    exam = await build_exam(client, world)
    qid = world.questions["single_choice"]["id"]
    # In an exam: cannot be deleted.
    response = await client.delete(f"{Q}/{qid}", headers=world.admin)
    assert response.status_code == 409
    assert error_code(response) == "in_use"
    # No attempts yet: options can still change.
    response = await client.patch(
        f"{Q}/{qid}",
        json={"options": [{"text": "x", "is_correct": True}, {"text": "y"}]},
        headers=world.admin,
    )
    assert response.status_code == 200
    assert response.json()["is_locked"] is False
    paper = await start(client, world, exam["id"])
    assert item_id(paper, "single_choice")
    response = await client.patch(
        f"{Q}/{qid}",
        json={"options": [{"text": "x"}, {"text": "y", "is_correct": True}]},
        headers=world.admin,
    )
    assert response.status_code == 409
    assert error_code(response) == "question_locked"
    # Wording can still be fixed.
    response = await client.patch(
        f"{Q}/{qid}", json={"question_html": "<p>Typo fixed</p>"}, headers=world.admin
    )
    assert response.status_code == 200
    assert response.json()["is_locked"] is True
    # Re-sending the unchanged answer key (a full form save) is not a change.
    same = [{"text": o["text"], "is_correct": o["is_correct"]} for o in response.json()["options"]]
    response = await client.patch(
        f"{Q}/{qid}", json={"options": same, "level": "low"}, headers=world.admin
    )
    assert response.status_code == 200


async def test_delete_unused_question(client: httpx.AsyncClient, world: World) -> None:
    qid = world.questions["descriptive"]["id"]
    assert (await client.delete(f"{Q}/{qid}", headers=world.admin)).status_code == 204
    assert (await client.get(f"{Q}/{qid}", headers=world.admin)).status_code == 404


async def test_image_upload_and_reference(
    client: httpx.AsyncClient, world: World, headers_for: Any, db: AsyncSession
) -> None:
    response = await client.post(
        f"{API}/online-exam-uploads",
        files={"file": ("q.png", PNG_BYTES, "image/png")},
        headers=world.admin,
    )
    assert response.status_code == 201, response.text
    image = response.json()
    assert image["url"]
    response = await client.post(
        Q, json=question_body(world.subject.id, image_file_id=image["file_id"]), headers=world.admin
    )
    assert response.status_code == 201
    assert response.json()["image_url"]

    # A PDF renamed .png and a real PDF are both refused.
    for name, data in (("fake.png", PDF_BYTES), ("doc.pdf", PDF_BYTES)):
        response = await client.post(
            f"{API}/online-exam-uploads", files={"file": (name, data)}, headers=world.admin
        )
        assert response.status_code == 422
        assert error_code(response) == "file_rejected"
    # Another user's file cannot be referenced.
    other = await headers_for("question_bank:add")
    response = await client.post(
        Q, json=question_body(world.subject.id, image_file_id=image["file_id"]), headers=other
    )
    assert response.status_code == 422
    nobody = await headers_for("question_bank:view")
    response = await client.post(
        f"{API}/online-exam-uploads", files={"file": ("q.png", PNG_BYTES)}, headers=nobody
    )
    assert response.status_code == 403


async def test_lookups(client: httpx.AsyncClient, world: World, headers_for: Any) -> None:
    response = await client.get(f"{API}/online-exam-lookups", headers=world.admin)
    assert response.status_code == 200
    assert world.subject.id in [s["id"] for s in response.json()["subjects"]]
    assert (
        await client.get(f"{API}/online-exam-lookups", headers=await headers_for())
    ).status_code == 403


CSV_OK = (
    "question_type,level,question,option_a,option_b,option_c,correct,word_limit\n"
    "single_choice,low,2+2?,3,4,5,B,\n"
    'multichoice,medium,Primes?,2,4,5,"A,C",\n'
    "true_false,low,Sun is a star,,,,true,\n"
    "descriptive,high,Explain,,,,,50\n"
)
CSV_BAD = (
    "question_type,level,question,opt_a,opt_b,correct\n"
    "single_choice,low,Q1,a,b,C\n"
    "riddle,low,Q2,,,\n"
    "true_false,extreme,Q3,,,maybe\n"
    "single_choice,low,,a,b,A\n"
)


async def test_import_template_dry_run_and_commit(
    client: httpx.AsyncClient, world: World, db: AsyncSession
) -> None:
    response = await client.get(f"{Q}/import-template", headers=world.admin)
    assert response.status_code == 200
    assert response.headers["content-disposition"].startswith("attachment")
    assert response.text.lstrip("﻿").startswith("question_type,level,question")

    subject = await make_subject(db)
    form = {"subject_id": str(subject.id), "dry_run": "true"}
    response = await client.post(
        f"{Q}/import", data=form, files={"file": ("q.csv", CSV_OK.encode())}, headers=world.admin
    )
    assert response.status_code == 200, response.text
    report = response.json()
    assert report["total_rows"] == 4
    assert report["valid_rows"] == 4
    assert not report["committed"]

    form["dry_run"] = "false"
    response = await client.post(
        f"{Q}/import", data=form, files={"file": ("q.csv", CSV_OK.encode())}, headers=world.admin
    )
    assert response.json()["created"] == 4
    assert response.json()["committed"] is True
    listed = await client.get(Q, params={"subject_id": subject.id}, headers=world.admin)
    assert listed.json()["total"] == 4
    multi = next(q for q in listed.json()["items"] if q["question_type"] == "multiple_choice")
    assert [o["is_correct"] for o in multi["options"]] == [True, False, True]


async def test_import_reports_every_problem_and_imports_nothing(
    client: httpx.AsyncClient, world: World, db: AsyncSession, headers_for: Any
) -> None:
    subject = await make_subject(db)
    response = await client.post(
        f"{Q}/import",
        data={"subject_id": str(subject.id)},
        files={"file": ("q.csv", CSV_BAD.encode())},
        headers=world.admin,
    )
    assert response.status_code == 200
    report = response.json()
    assert report["committed"] is False
    assert report["created"] == 0
    rows = {(e["row"], e["column"]) for e in report["errors"]}
    assert {
        (2, "correct"),
        (3, "question_type"),
        (4, "level"),
        (4, "correct"),
        (5, "question"),
    } <= rows
    assert (await client.get(Q, params={"subject_id": subject.id}, headers=world.admin)).json()[
        "total"
    ] == 0

    response = await client.post(
        f"{Q}/import",
        data={"subject_id": str(subject.id)},
        files={"file": ("q.csv", b"foo,bar\n1,2\n")},
        headers=world.admin,
    )
    assert response.status_code == 422
    assert error_code(response) == "invalid_columns"
    viewer = await headers_for("question_import:view")
    response = await client.post(
        f"{Q}/import",
        data={"subject_id": str(subject.id)},
        files={"file": ("q.csv", CSV_OK.encode())},
        headers=viewer,
    )
    assert response.status_code == 403
    assert (await client.get(f"{Q}/import-template", headers=viewer)).status_code == 200
