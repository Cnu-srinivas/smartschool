"""Daily assignments: portal create/edit/delete, staff list and evaluation."""

from __future__ import annotations

from typing import Any

import httpx

from tests.modules.homework.helpers import PDF_BYTES, School, error_code, portal_upload

API = "/api/v1"


def base(school: School, student_id: int | None = None) -> str:
    return f"{API}/portal/students/{student_id or school.kid.id}/daily-assignments"


async def submit(client: httpx.AsyncClient, school: School, **overrides: Any) -> dict[str, Any]:
    body: dict[str, Any] = {
        "subject_id": school.maths.id,
        "title": "Times tables",
        "description": "Pages 1-2",
    }
    body.update(overrides)
    response = await client.post(base(school), headers=school.pupil, json=body)
    assert response.status_code == 201, response.text
    return dict(response.json())


async def test_portal_flow(client: httpx.AsyncClient, school: School) -> None:
    subjects = await client.get(
        f"{API}/portal/students/{school.kid.id}/homework-subjects", headers=school.parent
    )
    assert {s["id"] for s in subjects.json()} == {school.maths.id, school.science.id}
    file_id = await portal_upload(client, school.pupil)
    created = await submit(client, school, attachment_file_id=file_id)
    assert created["status"] == "submitted"
    assert created["assignment_date"] == school.today.isoformat()
    assert created["attachment"]["file_id"] == file_id
    assert created["student"]["roll_no"] == "1"

    listed = await client.get(base(school), headers=school.parent)
    assert [r["id"] for r in listed.json()["items"]] == [created["id"]]
    download = await client.get(f"{base(school)}/{created['id']}/attachment", headers=school.pupil)
    assert download.content == PDF_BYTES

    edited = await client.patch(
        f"{base(school)}/{created['id']}",
        headers=school.pupil,
        json={"title": "Times tables (fixed)", "subject_id": school.science.id},
    )
    assert edited.status_code == 200
    assert edited.json()["subject"]["id"] == school.science.id
    removed = await client.delete(f"{base(school)}/{created['id']}", headers=school.pupil)
    assert removed.status_code == 204
    assert (await client.get(base(school), headers=school.pupil)).json()["total"] == 0


async def test_portal_validation_and_ownership(client: httpx.AsyncClient, school: School) -> None:
    not_taught = await client.post(
        base(school), headers=school.pupil, json={"subject_id": school.art.id, "title": "x"}
    )
    assert not_taught.status_code == 422
    future = await client.post(
        base(school),
        headers=school.pupil,
        json={
            "subject_id": school.maths.id,
            "title": "x",
            "assignment_date": school.in_year(30).isoformat(),
        },
    )
    if school.in_year(30) > school.today:
        assert future.status_code == 422
        assert "assignment_date" in future.json()["error"]["details"]
    foreign = await portal_upload(client, school.classmate_pupil)
    stolen = await client.post(
        base(school),
        headers=school.pupil,
        json={"subject_id": school.maths.id, "title": "x", "attachment_file_id": foreign},
    )
    assert stolen.status_code == 422
    created = await submit(client, school)
    assert (await client.get(base(school), headers=school.stranger_pupil)).status_code == 404
    other = await client.patch(
        f"{base(school, school.classmate.id)}/{created['id']}",
        headers=school.classmate_pupil,
        json={"title": "mine"},
    )
    assert other.status_code == 404
    missing_title = await client.post(
        base(school), headers=school.pupil, json={"subject_id": school.maths.id}
    )
    assert missing_title.status_code == 422


async def test_staff_list_and_evaluate(
    client: httpx.AsyncClient, school: School, headers_for: Any
) -> None:
    created = await submit(client, school)
    viewer = await headers_for("daily_assignment:view")
    editor = await headers_for("daily_assignment:view", "daily_assignment:edit")
    nobody = await headers_for()
    assert (await client.get(f"{API}/daily-assignments", headers=nobody)).status_code == 403
    listed = await client.get(
        f"{API}/daily-assignments",
        headers=viewer,
        params={"class_section_id": school.cs.id, "status": "submitted", "q": "Ann"},
    )
    assert listed.status_code == 200
    assert [r["id"] for r in listed.json()["items"]] == [created["id"]]
    bad_range = await client.get(
        f"{API}/daily-assignments",
        headers=viewer,
        params={"date_from": school.in_year(2).isoformat(), "date_to": school.today.isoformat()},
    )
    if school.in_year(2) > school.today:
        assert bad_range.status_code == 422
    denied = await client.put(
        f"{API}/daily-assignments/{created['id']}/evaluation",
        headers=viewer,
        json={"remark": "Good"},
    )
    assert denied.status_code == 403
    empty = await client.put(
        f"{API}/daily-assignments/{created['id']}/evaluation", headers=editor, json={"remark": ""}
    )
    assert empty.status_code == 422
    done = await client.put(
        f"{API}/daily-assignments/{created['id']}/evaluation",
        headers=editor,
        json={"remark": "Well done"},
    )
    assert done.status_code == 200
    assert (done.json()["status"], done.json()["remark"]) == ("evaluated", "Well done")
    assert done.json()["evaluated_by_name"]
    no_file = await client.get(
        f"{API}/daily-assignments/{created['id']}/attachment", headers=viewer
    )
    assert no_file.status_code == 404
    # Evaluated work is frozen for the student.
    frozen = await client.patch(
        f"{base(school)}/{created['id']}", headers=school.pupil, json={"title": "change"}
    )
    assert frozen.status_code == 409
    assert error_code(frozen) == "daily_assignment_evaluated"
    assert (
        await client.delete(f"{base(school)}/{created['id']}", headers=school.pupil)
    ).status_code == 409
    missing = await client.get(f"{API}/daily-assignments/999999", headers=viewer)
    assert missing.status_code == 404
