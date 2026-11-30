"""Evaluation, results with competition ranks, result publishing, the portal review and the
four reports (JSON + CSV)."""

from __future__ import annotations

from typing import Any

import httpx
from sqlalchemy.ext.asyncio import AsyncSession

from tests.modules.online_exams.conftest import (
    API,
    PORTAL,
    World,
    build_exam,
    close_window,
    error_code,
    item_id,
    option_id,
    start,
)

E = f"{API}/online-exams"
R = f"{API}/online-exam-reports"


async def _take(
    client: httpx.AsyncClient,
    w: World,
    exam_id: int,
    *,
    headers: dict[str, str],
    student_id: int,
    single: str,
    essay: str | None = None,
) -> int:
    response = await client.post(
        f"{PORTAL}/{student_id}/online-exams/{exam_id}/attempts", headers=headers
    )
    assert response.status_code == 201, response.text
    paper = response.json()
    aid = paper["attempt_id"]
    base = f"{PORTAL}/{student_id}/online-exams/{exam_id}/attempts/{aid}"
    await client.put(
        f"{base}/answers/{item_id(paper, 'single_choice')}",
        json={"selected_option_ids": [option_id(paper, "single_choice", single)]},
        headers=headers,
    )
    if essay is not None:
        await client.put(
            f"{base}/answers/{item_id(paper, 'descriptive')}",
            json={"answer_text": essay},
            headers=headers,
        )
    assert (await client.post(f"{base}/submit", headers=headers)).status_code == 200
    return int(aid)


async def test_evaluation_rules(client: httpx.AsyncClient, world: World, headers_for: Any) -> None:
    exam = await build_exam(client, world, kinds=("single_choice", "descriptive"), marks="5")
    aid = await _take(
        client,
        world,
        exam["id"],
        headers=world.pupil,
        student_id=world.kid.id,
        single="Beta",
        essay="My essay",
    )
    detail = (await client.get(f"{E}/{exam['id']}/attempts/{aid}", headers=world.admin)).json()
    assert detail["pending_evaluation"] is True
    assert detail["score"] == "5.00"
    essay = next(i for i in detail["items"] if i["question_type"] == "descriptive")
    single = next(i for i in detail["items"] if i["question_type"] == "single_choice")
    assert essay["needs_evaluation"] is True
    assert essay["answer_text"] == "My essay"
    assert any(o["is_correct"] and o["selected"] for o in single["options"])  # staff see keys

    path = f"{E}/{exam['id']}/attempts/{aid}/items"
    too_many = await client.put(
        f"{path}/{essay['item_id']}/evaluation", json={"marks": "6"}, headers=world.admin
    )
    assert too_many.status_code == 422
    negative = await client.put(
        f"{path}/{essay['item_id']}/evaluation", json={"marks": "-1"}, headers=world.admin
    )
    assert negative.status_code == 422
    objective = await client.put(
        f"{path}/{single['item_id']}/evaluation", json={"marks": "1"}, headers=world.admin
    )
    assert objective.status_code == 409
    assert error_code(objective) == "not_descriptive"
    viewer = await client.put(
        f"{path}/{essay['item_id']}/evaluation",
        json={"marks": "1"},
        headers=await headers_for("online_exam:view"),
    )
    assert viewer.status_code == 403

    response = await client.put(
        f"{path}/{essay['item_id']}/evaluation",
        json={"marks": "3.5", "remark": "Good"},
        headers=world.admin,
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["pending_evaluation"] is False
    assert body["score"] == "8.50"
    assert body["percentage"] == "85.00"
    assert next(i for i in body["items"] if i["item_id"] == essay["item_id"])["remark"] == "Good"


async def test_in_progress_attempt_cannot_be_evaluated(
    client: httpx.AsyncClient, world: World
) -> None:
    exam = await build_exam(client, world, kinds=("descriptive",))
    paper = await start(client, world, exam["id"])
    response = await client.put(
        f"{E}/{exam['id']}/attempts/{paper['attempt_id']}/items/{item_id(paper, 'descriptive')}"
        "/evaluation",
        json={"marks": "1"},
        headers=world.admin,
    )
    assert response.status_code == 409
    assert error_code(response) == "attempt_in_progress"


async def test_results_ranks_publish_and_portal_review(
    client: httpx.AsyncClient, world: World, db: AsyncSession, factory: Any
) -> None:
    # A third student in the class-section so we get a tie and a skipped rank.
    third = await factory.student(first_name="Dee")
    await factory.enrollment(third, year=world.year, class_section=world.cs, roll_no="3")
    from app.modules.users.models import UserType
    from tests.factories import auth_headers

    third_headers = auth_headers(await factory.user(user_type=UserType.STUDENT, student=third))
    exam = await build_exam(client, world, kinds=("single_choice", "true_false"), marks="5")
    await _take(
        client, world, exam["id"], headers=world.pupil, student_id=world.kid.id, single="Beta"
    )
    await _take(
        client,
        world,
        exam["id"],
        headers=world.sibling_pupil,
        student_id=world.sibling.id,
        single="Beta",
    )
    await _take(
        client, world, exam["id"], headers=third_headers, student_id=third.id, single="Alpha"
    )

    response = await client.get(f"{E}/{exam['id']}/results", headers=world.admin)
    assert response.status_code == 200
    rows = response.json()["rows"]
    ranks = {r["student_id"]: (r["rank"], r["status"], r["score"]) for r in rows}
    assert ranks[world.kid.id] == (1, "pass", "5.00")
    assert ranks[world.sibling.id] == (1, "pass", "5.00")
    assert ranks[third.id] == (3, "fail", "0.00")
    summary = response.json()["summary"]
    assert summary["passed"] == 2
    assert summary["failed"] == 1
    assert summary["assigned"] == 3

    # Publishing waits for the window to close.
    response = await client.post(f"{E}/{exam['id']}/results/publish", headers=world.admin)
    assert response.status_code == 409
    assert error_code(response) == "exam_not_finished"
    await close_window(db, exam["id"])
    response = await client.post(f"{E}/{exam['id']}/results/publish", headers=world.admin)
    assert response.status_code == 200, response.text
    assert response.json()["status"] == "results_published"

    # Portal: the kid's result with rank and per-question review (answers shown now).
    listed = await client.get(f"{PORTAL}/{world.kid.id}/online-exams", headers=world.parent)
    row = next(e for e in listed.json()["items"] if e["id"] == exam["id"])
    assert row["result"]["rank"] == 1
    assert row["result"]["passed"] is True
    review = await client.get(
        f"{PORTAL}/{world.kid.id}/online-exams/{exam['id']}/result", headers=world.pupil
    )
    assert review.status_code == 200, review.text
    body = review.json()
    assert body["result"]["score"] == "5.00"
    assert body["result"]["percentage"] == "50.00"
    tf = next(i for i in body["items"] if i["question_type"] == "true_false")
    assert tf["answered"] is False
    assert tf["marks_awarded"] == "0.00"
    assert any(o["is_correct"] for o in tf["options"])
    # Another family cannot read it.
    other = await client.get(
        f"{PORTAL}/{world.kid.id}/online-exams/{exam['id']}/result", headers=world.stranger_pupil
    )
    assert other.status_code == 404

    # Published results freeze evaluation and the exam; unpublish reopens them.
    response = await client.patch(f"{E}/{exam['id']}", json={"title": "x"}, headers=world.admin)
    assert response.status_code == 409
    assert error_code(response) == "results_published"
    response = await client.post(f"{E}/{exam['id']}/results/unpublish", headers=world.admin)
    assert response.status_code == 200
    assert response.json()["results_published"] is False
    hidden = await client.get(
        f"{PORTAL}/{world.kid.id}/online-exams/{exam['id']}/result", headers=world.pupil
    )
    assert hidden.status_code == 409


async def test_publish_requires_evaluation(
    client: httpx.AsyncClient, world: World, db: AsyncSession
) -> None:
    exam = await build_exam(client, world, kinds=("single_choice", "descriptive"))
    aid = await _take(
        client,
        world,
        exam["id"],
        headers=world.pupil,
        student_id=world.kid.id,
        single="Beta",
        essay="Essay",
    )
    await close_window(db, exam["id"])
    response = await client.post(f"{E}/{exam['id']}/results/publish", headers=world.admin)
    assert response.status_code == 409
    assert error_code(response) == "evaluation_pending"
    results = (await client.get(f"{E}/{exam['id']}/results", headers=world.admin)).json()
    kid = next(r for r in results["rows"] if r["student_id"] == world.kid.id)
    assert kid["status"] == "pending_evaluation"
    assert kid["rank"] is None
    pending = await client.get(
        f"{E}/{exam['id']}/attempts", params={"pending_evaluation": True}, headers=world.admin
    )
    assert [a["id"] for a in pending.json()["items"]] == [aid]
    detail = (await client.get(f"{E}/{exam['id']}/attempts/{aid}", headers=world.admin)).json()
    essay = next(i for i in detail["items"] if i["question_type"] == "descriptive")
    await client.put(
        f"{E}/{exam['id']}/attempts/{aid}/items/{essay['item_id']}/evaluation",
        json={"marks": "1"},
        headers=world.admin,
    )
    response = await client.post(f"{E}/{exam['id']}/results/publish", headers=world.admin)
    assert response.status_code == 200
    logs = await client.get(
        f"{API}/audit-logs",
        params={"entity_type": "online_exam", "entity_id": str(exam["id"])},
        headers=world.admin,
    )
    assert "publish_results" in {e["action"] for e in logs.json()["items"]}


async def test_reports_json_csv_and_permissions(
    client: httpx.AsyncClient, world: World, headers_for: Any
) -> None:
    exam = await build_exam(client, world, kinds=("single_choice",))
    await _take(
        client, world, exam["id"], headers=world.pupil, student_id=world.kid.id, single="Beta"
    )
    cases = [
        ("exam-wise", {"exam_id": exam["id"]}, "online_exam_wise_report:view"),
        ("exams", {}, "online_exams_report:view"),
        ("attempts", {"exam_id": exam["id"]}, "online_exams_attempt_report:view"),
        ("ranks", {"exam_id": exam["id"]}, "online_exams_rank_report:view"),
    ]
    nobody = await headers_for("online_exam:view")
    for name, params, permission in cases:
        allowed = await headers_for(permission)
        response = await client.get(f"{R}/{name}", params=params, headers=allowed)
        assert response.status_code == 200, (name, response.text)
        csv_response = await client.get(
            f"{R}/{name}", params={**params, "format": "csv"}, headers=allowed
        )
        assert csv_response.status_code == 200
        assert csv_response.headers["content-type"].startswith("text/csv")
        assert csv_response.headers["content-disposition"].startswith("attachment;")
        denied = await client.get(f"{R}/{name}", params=params, headers=nobody)
        assert denied.status_code == 403, name

    exams = (await client.get(f"{R}/exams", headers=world.admin)).json()["rows"]
    row = next(r for r in exams if r["exam_id"] == exam["id"])
    assert row["attempted"] == 1
    assert row["passed"] == 1
    assert row["assigned"] == 2
    attempts = (
        await client.get(f"{R}/attempts", params={"exam_id": exam["id"]}, headers=world.admin)
    ).json()
    assert len(attempts["rows"]) == 1
    assert attempts["truncated"] is False
    ranks = (
        await client.get(f"{R}/ranks", params={"exam_id": exam["id"]}, headers=world.admin)
    ).json()
    assert [r["student_id"] for r in ranks["rows"]] == [world.kid.id]
    wise = await client.get(
        f"{R}/exam-wise",
        params={"exam_id": exam["id"], "class_section_id": world.other_cs.id},
        headers=world.admin,
    )
    assert wise.json()["rows"] == []
    csv_text = (
        await client.get(
            f"{R}/exam-wise", params={"exam_id": exam["id"], "format": "csv"}, headers=world.admin
        )
    ).text
    assert "rank,admission_no,student" in csv_text
    assert world.kid.admission_no in csv_text
    missing = await client.get(f"{R}/exam-wise", headers=world.admin)
    assert missing.status_code == 422


async def test_exam_picker_for_report_users(
    client: httpx.AsyncClient, world: World, headers_for: Any
) -> None:
    exam = await build_exam(client, world, kinds=("single_choice",))
    reporter = await headers_for("online_exams_rank_report:view")
    response = await client.get(f"{API}/online-exam-lookups/exams", headers=reporter)
    assert response.status_code == 200
    assert {"id": exam["id"], "name": exam["title"]} in response.json()
    denied = await client.get(f"{API}/online-exam-lookups/exams", headers=await headers_for())
    assert denied.status_code == 403
