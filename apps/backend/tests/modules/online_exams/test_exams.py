"""Online exams (staff): CRUD, window validation, questions with marks, students, publishing
and the rules that freeze an exam once it has attempts."""

from __future__ import annotations

from datetime import timedelta
from typing import Any

import httpx

from app.core.db import utcnow
from tests.modules.online_exams.conftest import (
    API,
    World,
    build_exam,
    error_code,
    exam_body,
    start,
)

E = f"{API}/online-exams"


async def test_create_list_get_update(client: httpx.AsyncClient, world: World) -> None:
    response = await client.post(E, json=exam_body(title="Unit test 1"), headers=world.admin)
    assert response.status_code == 201, response.text
    exam = response.json()
    assert exam["status"] == "draft"
    assert exam["academic_year_id"] == world.year.id
    assert exam["question_count"] == 0
    assert exam["total_marks"] == "0.00"

    listed = await client.get(E, params={"q": "Unit test", "status": "draft"}, headers=world.admin)
    assert [e["id"] for e in listed.json()["items"]] == [exam["id"]]

    response = await client.patch(
        f"{E}/{exam['id']}",
        json={"title": "Renamed", "attempts_allowed": 3, "instructions_html": "<script>x</script>"},
        headers=world.admin,
    )
    assert response.status_code == 200
    assert response.json()["title"] == "Renamed"
    assert response.json()["attempts_allowed"] == 3
    assert response.json()["instructions_html"] is None
    assert (await client.get(f"{E}/{exam['id']}", headers=world.admin)).json()["title"] == "Renamed"
    assert (await client.get(f"{E}/999999", headers=world.admin)).status_code == 404


async def test_window_and_field_validation(client: httpx.AsyncClient, world: World) -> None:
    now = utcnow()
    cases: list[dict[str, Any]] = [
        exam_body(starts_at=now.isoformat(), ends_at=(now - timedelta(hours=1)).isoformat()),
        exam_body(
            starts_at=now.isoformat(),
            ends_at=(now + timedelta(minutes=20)).isoformat(),
            duration_minutes=30,
        ),
        exam_body(passing_percent="101"),
        exam_body(attempts_allowed=0),
        exam_body(duration_minutes=0),
        exam_body(starts_at="2030-01-01T10:00:00"),  # naive datetime
        exam_body(title=""),
    ]
    for body in cases:
        response = await client.post(E, json=body, headers=world.admin)
        assert response.status_code == 422, body
    response = await client.post(E, json=cases[1], headers=world.admin)
    assert error_code(response) == "duration_exceeds_window"
    exam = (await client.post(E, json=exam_body(), headers=world.admin)).json()
    response = await client.patch(f"{E}/{exam['id']}", json={"title": None}, headers=world.admin)
    assert response.status_code == 422


async def test_permissions(client: httpx.AsyncClient, world: World, headers_for: Any) -> None:
    exam = await build_exam(client, world, publish=False)
    nobody = await headers_for()
    for method, path, body in (
        ("get", E, None),
        ("post", E, exam_body()),
        ("patch", f"{E}/{exam['id']}", {"title": "x"}),
        ("delete", f"{E}/{exam['id']}", None),
        ("post", f"{E}/{exam['id']}/publish", None),
        ("get", f"{E}/{exam['id']}/items", None),
        ("post", f"{E}/{exam['id']}/items", {"question_ids": [1]}),
        ("get", f"{E}/{exam['id']}/students", None),
        ("post", f"{E}/{exam['id']}/students", {"class_section_ids": [world.cs.id]}),
        ("get", f"{E}/{exam['id']}/attempts", None),
        ("get", f"{E}/{exam['id']}/results", None),
    ):
        response = await client.request(method, path, json=body, headers=nobody)
        assert response.status_code == 403, (method, path)
        assert error_code(response) == "permission_denied"
    # Each sub-resource has its own key.
    items_only = await headers_for("online_exam_question:view", "online_exam_question:edit")
    assert (await client.get(f"{E}/{exam['id']}/items", headers=items_only)).status_code == 200
    assert (await client.get(f"{E}/{exam['id']}/students", headers=items_only)).status_code == 403
    assert (await client.get(f"{E}/{exam['id']}", headers=items_only)).status_code == 200
    students_only = await headers_for("online_exam_student:view")
    response = await client.post(
        f"{E}/{exam['id']}/students",
        json={"class_section_ids": [world.cs.id]},
        headers=students_only,
    )
    assert response.status_code == 403


async def test_items_marks_and_ordering(client: httpx.AsyncClient, world: World) -> None:
    exam = await build_exam(client, world, publish=False, kinds=("single_choice",))
    url = f"{E}/{exam['id']}/items"
    response = await client.post(
        url,
        json={
            "question_ids": [
                world.questions["true_false"]["id"],
                world.questions["single_choice"]["id"],
            ],
            "marks": "3",
            "negative_marks": "1",
        },
        headers=world.admin,
    )
    items = response.json()
    assert [i["question"]["question_type"] for i in items] == ["single_choice", "true_false"]
    assert items[1]["marks"] == "3.00"
    assert items[1]["negative_marks"] == "1.00"

    bad = await client.post(
        url,
        json={
            "question_ids": [world.questions["descriptive"]["id"]],
            "marks": "1",
            "negative_marks": "2",
        },
        headers=world.admin,
    )
    assert bad.status_code == 422
    bad = await client.post(url, json={"question_ids": [999999]}, headers=world.admin)
    assert bad.status_code == 422

    response = await client.patch(
        f"{url}/{items[1]['id']}", json={"marks": "5", "sort_order": 0}, headers=world.admin
    )
    assert response.status_code == 200
    updated = next(i for i in response.json() if i["id"] == items[1]["id"])
    assert updated["marks"] == "5.00"
    assert updated["sort_order"] == 0
    response = await client.patch(
        f"{url}/{items[1]['id']}", json={"negative_marks": "6"}, headers=world.admin
    )
    assert response.status_code == 422
    exam_read = (await client.get(f"{E}/{exam['id']}", headers=world.admin)).json()
    assert exam_read["question_count"] == 2
    assert exam_read["total_marks"] == "7.00"

    assert (await client.delete(f"{url}/{items[0]['id']}", headers=world.admin)).status_code == 204
    assert len((await client.get(url, headers=world.admin)).json()) == 1


async def test_students_assign_list_remove(
    client: httpx.AsyncClient, world: World, factory: Any
) -> None:
    exam = await build_exam(client, world, publish=False)
    url = f"{E}/{exam['id']}/students"
    listed = await client.get(url, headers=world.admin)
    assert listed.json()["total"] == 2  # kid + sibling (class-section A)
    row = listed.json()["items"][0]
    assert row["status"] == "not_attempted"
    assert row["attempts_used"] == 0

    response = await client.post(
        url, json={"class_section_ids": [world.cs.id]}, headers=world.admin
    )
    assert response.json() == {"added": 0, "already_assigned": 2}
    other_year = await factory.academic_year()
    outsider = await factory.student()
    stale = await factory.enrollment(outsider, year=other_year, class_section=world.cs)
    response = await client.post(url, json={"enrollment_ids": [stale.id]}, headers=world.admin)
    assert response.status_code == 422
    response = await client.post(url, json={}, headers=world.admin)
    assert response.status_code == 422

    response = await client.delete(f"{url}/{row['id']}", headers=world.admin)
    assert response.status_code == 204
    assert (await client.get(url, headers=world.admin)).json()["total"] == 1


async def test_publish_requires_questions_and_students(
    client: httpx.AsyncClient, world: World
) -> None:
    exam = (await client.post(E, json=exam_body(), headers=world.admin)).json()
    response = await client.post(f"{E}/{exam['id']}/publish", headers=world.admin)
    assert response.status_code == 409
    assert error_code(response) == "exam_incomplete"
    assert set(response.json()["error"]["details"]["missing"]) == {"questions", "students"}
    full = await build_exam(client, world)
    assert full["is_published"] is True
    assert full["status"] == "open"
    response = await client.post(f"{E}/{full['id']}/unpublish", headers=world.admin)
    assert response.status_code == 200
    assert response.json()["status"] == "draft"


async def test_exam_with_attempts_is_frozen(client: httpx.AsyncClient, world: World) -> None:
    exam = await build_exam(client, world)
    await start(client, world, exam["id"])
    eid = exam["id"]
    checks = [
        await client.post(
            f"{E}/{eid}/items",
            json={"question_ids": [world.questions["single_choice"]["id"]]},
            headers=world.admin,
        ),
        await client.patch(f"{E}/{eid}", json={"negative_marking": True}, headers=world.admin),
        await client.delete(f"{E}/{eid}", headers=world.admin),
        await client.post(f"{E}/{eid}/unpublish", headers=world.admin),
    ]
    items = (await client.get(f"{E}/{eid}/items", headers=world.admin)).json()
    checks.append(
        await client.patch(
            f"{E}/{eid}/items/{items[0]['id']}", json={"marks": "9"}, headers=world.admin
        )
    )
    checks.append(await client.delete(f"{E}/{eid}/items/{items[0]['id']}", headers=world.admin))
    for response in checks:
        assert response.status_code == 409, response.text
        assert error_code(response) == "exam_has_attempts"
    students = (await client.get(f"{E}/{eid}/students", headers=world.admin)).json()["items"]
    mine = next(s for s in students if s["student_id"] == world.kid.id)
    assert mine["status"] == "in_progress"
    assert mine["attempts_used"] == 1
    response = await client.delete(f"{E}/{eid}/students/{mine['id']}", headers=world.admin)
    assert response.status_code == 409
    assert error_code(response) == "student_has_attempts"
    # Title and window extension remain editable.
    response = await client.patch(
        f"{E}/{eid}", json={"title": "Still editable"}, headers=world.admin
    )
    assert response.status_code == 200


async def test_delete_without_attempts_and_audit(client: httpx.AsyncClient, world: World) -> None:
    exam = await build_exam(client, world)
    assert (await client.delete(f"{E}/{exam['id']}", headers=world.admin)).status_code == 204
    assert (await client.get(f"{E}/{exam['id']}", headers=world.admin)).status_code == 404
    logs = await client.get(
        f"{API}/audit-logs",
        params={"entity_type": "online_exam", "entity_id": str(exam["id"])},
        headers=world.admin,
    )
    actions = {e["action"] for e in logs.json()["items"]}
    assert {"create", "add_questions", "assign_students", "publish", "delete"} <= actions
