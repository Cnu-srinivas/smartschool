"""Staff homework API: CRUD, attachments, roster, evaluations."""

from __future__ import annotations

from typing import Any

import httpx
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.communications.models import MessageLog, Notification
from app.modules.homework.models import HomeworkSubmission
from tests.factories import Factory, auth_headers
from tests.modules.homework.helpers import PDF_BYTES, School, error_code, portal_upload

API = "/api/v1"


def homework_body(school: School, **overrides: Any) -> dict[str, Any]:
    body: dict[str, Any] = {
        "class_section_id": school.cs.id,
        "subject_id": school.maths.id,
        "title": "Fractions worksheet",
        "description": "<p>Do <b>page 4</b></p><script>alert(1)</script>",
        "assign_date": school.today.isoformat(),
        "due_date": school.in_year(3).isoformat(),
        "max_marks": "10.00",
    }
    body.update(overrides)
    return body


async def create(
    client: httpx.AsyncClient, headers: dict[str, str], school: School, **overrides: Any
) -> dict[str, Any]:
    response = await client.post(
        f"{API}/homework", headers=headers, json=homework_body(school, **overrides)
    )
    assert response.status_code == 201, response.text
    return dict(response.json())


async def upload_attachment(client: httpx.AsyncClient, headers: dict[str, str]) -> int:
    response = await client.post(
        f"{API}/homework/attachments",
        headers=headers,
        files={"file": ("sheet.pdf", PDF_BYTES, "application/pdf")},
    )
    assert response.status_code == 201, response.text
    return int(response.json()["file_id"])


async def test_create_list_get_notifies_and_audits(
    client: httpx.AsyncClient, db: AsyncSession, school: School, superadmin_headers: dict
) -> None:
    file_id = await upload_attachment(client, superadmin_headers)
    created = await create(
        client,
        superadmin_headers,
        school,
        staff_id=school.teacher.id,
        attachment_file_ids=[file_id],
    )
    assert created["description"] == "<p>Do <b>page 4</b></p>"  # sanitised
    assert created["class_section"]["label"] == school.cs.label
    assert created["subject_group_id"] == school.group.id
    assert created["staff"]["name"] == school.teacher.full_name
    assert created["stats"] == {
        "students": 2,
        "submitted": 0,
        "late": 0,
        "pending": 2,
        "evaluated": 0,
    }
    assert [a["file_id"] for a in created["attachments"]] == [file_id]

    listed = await client.get(
        f"{API}/homework",
        headers=superadmin_headers,
        params={"class_section_id": school.cs.id, "state": "open", "q": "fraction"},
    )
    assert listed.status_code == 200
    assert [h["id"] for h in listed.json()["items"]] == [created["id"]]
    closed = await client.get(
        f"{API}/homework", headers=superadmin_headers, params={"state": "closed"}
    )
    assert created["id"] not in [h["id"] for h in closed.json()["items"]]

    detail = await client.get(f"{API}/homework/{created['id']}", headers=superadmin_headers)
    assert detail.json()["title"] == "Fractions worksheet"
    download = await client.get(
        f"{API}/homework/{created['id']}/attachments/{file_id}", headers=superadmin_headers
    )
    assert download.status_code == 200
    assert download.content == PDF_BYTES
    assert "attachment" in download.headers["content-disposition"]

    # homework_assigned: in-app notifications for the class (student + guardian logins).
    logs = (
        (await db.execute(select(MessageLog).where(MessageLog.event_key == "homework_assigned")))
        .scalars()
        .all()
    )
    assert logs
    assert all(f"homework_assigned:{created['id']}" in (log.dedupe_key or "") for log in logs)
    inbox = (
        (
            await db.execute(
                select(Notification).where(Notification.event_key == "homework_assigned")
            )
        )
        .scalars()
        .all()
    )
    assert inbox
    assert all(n.link == "/portal/homework" for n in inbox)

    audit_logs = await client.get(
        f"{API}/audit-logs",
        headers=superadmin_headers,
        params={"entity_type": "homework", "entity_id": str(created["id"])},
    )
    assert audit_logs.json()["items"][0]["action"] == "create"


async def test_permissions(client: httpx.AsyncClient, school: School, headers_for: Any) -> None:
    nobody = await headers_for()
    viewer = await headers_for("homework:view")
    assert (await client.get(f"{API}/homework", headers=nobody)).status_code == 403
    assert (await client.get(f"{API}/homework", headers=viewer)).status_code == 200
    denied = await client.post(f"{API}/homework", headers=viewer, json=homework_body(school))
    assert denied.status_code == 403
    assert error_code(denied) == "permission_denied"
    assert (await client.patch(f"{API}/homework/1", headers=viewer, json={})).status_code == 403
    assert (await client.delete(f"{API}/homework/1", headers=viewer)).status_code == 403
    assert (
        await client.put(
            f"{API}/homework/1/evaluations",
            headers=viewer,
            json={"evaluated_on": school.today.isoformat(), "items": [{"student_id": 1}]},
        )
    ).status_code == 403
    upload = await client.post(
        f"{API}/homework/attachments",
        headers=viewer,
        files={"file": ("a.pdf", PDF_BYTES, "application/pdf")},
    )
    assert upload.status_code == 403
    options = await client.get(
        f"{API}/homework/subject-options", headers=nobody, params={"class_section_id": 1}
    )
    assert options.status_code == 403
    # Portal accounts never reach staff endpoints.
    assert (await client.get(f"{API}/homework", headers=school.pupil)).status_code == 403


async def test_validation(
    client: httpx.AsyncClient, school: School, superadmin_headers: dict
) -> None:
    bad_dates = await client.post(
        f"{API}/homework",
        headers=superadmin_headers,
        json=homework_body(
            school, assign_date=school.in_year(2).isoformat(), due_date=school.today.isoformat()
        ),
    )
    assert bad_dates.status_code == 422
    assert "due_date" in bad_dates.json()["error"]["details"]
    outside_year = await client.post(
        f"{API}/homework",
        headers=superadmin_headers,
        json=homework_body(school, due_date=school.year.end_date.replace(year=2099).isoformat()),
    )
    assert outside_year.status_code == 422
    not_taught = await client.post(
        f"{API}/homework",
        headers=superadmin_headers,
        json=homework_body(school, subject_id=school.art.id),
    )
    assert not_taught.status_code == 422
    assert "subject_id" in not_taught.json()["error"]["details"]
    unknown_cs = await client.post(
        f"{API}/homework",
        headers=superadmin_headers,
        json=homework_body(school, class_section_id=999999),
    )
    assert unknown_cs.status_code == 422
    empty = await client.post(
        f"{API}/homework",
        headers=superadmin_headers,
        json=homework_body(school, description="<script>x</script>"),
    )
    assert empty.status_code == 422
    extra = await client.post(
        f"{API}/homework", headers=superadmin_headers, json=homework_body(school, nope=1)
    )
    assert extra.status_code == 422
    assert error_code(extra) == "validation_error"
    bad_marks = await client.post(
        f"{API}/homework", headers=superadmin_headers, json=homework_body(school, max_marks="0")
    )
    assert bad_marks.status_code == 422


async def test_attachment_must_be_own_upload(
    client: httpx.AsyncClient, school: School, superadmin_headers: dict, headers_for: Any
) -> None:
    other = await headers_for("homework:add", "homework:view")
    file_id = await upload_attachment(client, superadmin_headers)
    response = await client.post(
        f"{API}/homework",
        headers=other,
        json=homework_body(school, attachment_file_ids=[file_id]),
    )
    assert response.status_code == 422
    assert "attachment_file_ids" in response.json()["error"]["details"]
    # Portal uploads cannot be used as staff attachments either.
    portal_file = await portal_upload(client, school.pupil)
    response = await client.post(
        f"{API}/homework",
        headers=superadmin_headers,
        json=homework_body(school, attachment_file_ids=[portal_file]),
    )
    assert response.status_code == 422
    bad_type = await client.post(
        f"{API}/homework/attachments",
        headers=superadmin_headers,
        files={"file": ("x.html", b"<html></html>", "text/html")},
    )
    assert bad_type.status_code == 422
    assert error_code(bad_type) == "file_rejected"


async def test_update_and_delete_rules(
    client: httpx.AsyncClient, db: AsyncSession, school: School, superadmin_headers: dict
) -> None:
    hw = await create(client, superadmin_headers, school)
    file_id = await upload_attachment(client, superadmin_headers)
    updated = await client.patch(
        f"{API}/homework/{hw['id']}",
        headers=superadmin_headers,
        json={
            "title": "Fractions v2",
            "subject_id": school.science.id,
            "allow_late_submission": True,
            "attachment_file_ids": [file_id],
            "description": "<i>new</i>",
        },
    )
    assert updated.status_code == 200, updated.text
    body = updated.json()
    assert (body["title"], body["subject"]["id"], body["allow_late_submission"]) == (
        "Fractions v2",
        school.science.id,
        True,
    )
    assert body["description"] == "<i>new</i>"
    assert len(body["attachments"]) == 1
    cleared = await client.patch(
        f"{API}/homework/{hw['id']}", headers=superadmin_headers, json={"attachment_file_ids": []}
    )
    assert cleared.json()["attachments"] == []

    # Once a student handed in, the class/subject is fixed and the homework cannot be deleted.
    await client.put(
        f"{API}/portal/students/{school.kid.id}/homework/{hw['id']}/submission",
        headers=school.pupil,
        json={"message": "done"},
    )
    assert (
        await db.execute(
            select(HomeworkSubmission).where(HomeworkSubmission.homework_id == hw["id"])
        )
    ).scalar_one()
    moved = await client.patch(
        f"{API}/homework/{hw['id']}",
        headers=superadmin_headers,
        json={"subject_id": school.maths.id},
    )
    assert moved.status_code == 409
    assert error_code(moved) == "homework_has_submissions"
    blocked = await client.delete(f"{API}/homework/{hw['id']}", headers=superadmin_headers)
    assert blocked.status_code == 409
    assert error_code(blocked) == "in_use"

    fresh = await create(client, superadmin_headers, school, title="Spare")
    assert (
        await client.delete(f"{API}/homework/{fresh['id']}", headers=superadmin_headers)
    ).status_code == 204
    gone = await client.get(f"{API}/homework/{fresh['id']}", headers=superadmin_headers)
    assert gone.status_code == 404


async def test_roster_and_evaluations(
    client: httpx.AsyncClient, school: School, superadmin_headers: dict, factory: Factory
) -> None:
    hw = await create(client, superadmin_headers, school)
    url = f"{API}/portal/students/{school.kid.id}/homework/{hw['id']}/submission"
    file_id = await portal_upload(client, school.pupil)
    submitted = await client.put(
        url, headers=school.pupil, json={"message": "my work", "file_ids": [file_id]}
    )
    assert submitted.status_code == 200, submitted.text
    submission_id = submitted.json()["submission"]["id"]

    roster = await client.get(f"{API}/homework/{hw['id']}/submissions", headers=superadmin_headers)
    assert roster.status_code == 200
    states = {r["student"]["id"]: r["state"] for r in roster.json()["items"]}
    assert states == {school.kid.id: "submitted", school.classmate.id: "pending"}
    pending = await client.get(
        f"{API}/homework/{hw['id']}/submissions",
        headers=superadmin_headers,
        params={"state": "pending"},
    )
    assert [r["student"]["id"] for r in pending.json()["items"]] == [school.classmate.id]
    file = await client.get(
        f"{API}/homework/{hw['id']}/submissions/{submission_id}/files/{file_id}",
        headers=superadmin_headers,
    )
    assert file.status_code == 200
    assert file.content == PDF_BYTES

    evaluator = auth_headers(await factory.user(permissions=["homework_evaluation:add"]))
    too_many = await client.put(
        f"{API}/homework/{hw['id']}/evaluations",
        headers=evaluator,
        json={
            "evaluated_on": school.today.isoformat(),
            "items": [{"student_id": school.kid.id, "marks": "11"}],
        },
    )
    assert too_many.status_code == 422
    assert "items.0.marks" in too_many.json()["error"]["details"]
    outsider = await client.put(
        f"{API}/homework/{hw['id']}/evaluations",
        headers=evaluator,
        json={
            "evaluated_on": school.today.isoformat(),
            "items": [{"student_id": school.stranger.id, "marks": "5"}],
        },
    )
    assert outsider.status_code == 422
    saved = await client.put(
        f"{API}/homework/{hw['id']}/evaluations",
        headers=evaluator,
        json={
            "evaluated_on": school.today.isoformat(),
            "items": [
                {"student_id": school.kid.id, "marks": "8.5", "grade": "B", "remarks": "Good"},
                {"student_id": school.classmate.id, "status": "incomplete"},
            ],
        },
    )
    assert saved.status_code == 200, saved.text
    assert saved.json() == {"homework_id": hw["id"], "created": 2, "updated": 0}
    again = await client.put(
        f"{API}/homework/{hw['id']}/evaluations",
        headers=evaluator,
        json={
            "evaluated_on": school.today.isoformat(),
            "items": [{"student_id": school.kid.id, "marks": "9"}],
        },
    )
    assert again.json()["updated"] == 1

    detail = await client.get(f"{API}/homework/{hw['id']}", headers=superadmin_headers)
    assert detail.json()["stats"] == {
        "students": 2,
        "submitted": 1,
        "late": 0,
        "pending": 0,
        "evaluated": 2,
    }
    lower = await client.patch(
        f"{API}/homework/{hw['id']}", headers=superadmin_headers, json={"max_marks": "5"}
    )
    assert lower.status_code == 422
    assert "max_marks" in lower.json()["error"]["details"]


async def test_subject_options(client: httpx.AsyncClient, school: School, headers_for: Any) -> None:
    headers = await headers_for("daily_assignment:view")
    response = await client.get(
        f"{API}/homework/subject-options",
        headers=headers,
        params={"class_section_id": school.cs.id},
    )
    assert response.status_code == 200
    assert {s["id"] for s in response.json()} == {school.maths.id, school.science.id}
    missing = await client.get(
        f"{API}/homework/subject-options", headers=headers, params={"class_section_id": 999999}
    )
    assert missing.status_code == 404
