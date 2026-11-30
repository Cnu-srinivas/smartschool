"""Categories/houses/disable reasons, enrollments and the promotion workflow."""

from __future__ import annotations

import httpx
import pytest

from app.modules.core_students.models import EnrollmentStatus
from tests.factories import Factory

API = "/api/v1"


@pytest.mark.parametrize(
    ("path", "resource", "field"),
    [
        ("student-categories", "student_category", "category_id"),
        ("student-houses", "student_house", "house_id"),
    ],
)
async def test_lookup_crud_and_delete_guard(
    client: httpx.AsyncClient,
    factory: Factory,
    superadmin_headers,
    headers_for,
    path: str,
    resource: str,
    field: str,
):
    url = f"{API}/{path}"
    created = await client.post(url, headers=superadmin_headers, json={"name": "Red"})
    assert created.status_code == 201
    row_id = created.json()["id"]
    dup = await client.post(url, headers=superadmin_headers, json={"name": "red"})
    assert dup.status_code == 409
    blank = await client.post(url, headers=superadmin_headers, json={"name": ""})
    assert blank.status_code == 422
    renamed = await client.patch(
        f"{url}/{row_id}", headers=superadmin_headers, json={"name": "Crimson"}
    )
    assert renamed.json()["name"] == "Crimson"

    kid = await factory.student(**{field: row_id})
    listed = await client.get(url, headers=superadmin_headers, params={"q": "crim"})
    assert listed.json()["items"][0]["student_count"] == 1
    refused = await client.delete(f"{url}/{row_id}", headers=superadmin_headers)
    assert refused.status_code == 409
    assert refused.json()["error"]["code"] == "in_use"

    await client.patch(f"{API}/students/{kid.id}", headers=superadmin_headers, json={field: None})
    assert (await client.delete(f"{url}/{row_id}", headers=superadmin_headers)).status_code == 204

    # student:add users may read the list (admission form) but not change it
    clerk = await headers_for("student:add")
    assert (await client.get(url, headers=clerk)).status_code == 200
    assert (await client.post(url, headers=clerk, json={"name": "Blue"})).status_code == 403
    nobody = await headers_for()
    assert (await client.get(url, headers=nobody)).status_code == 403
    own = await headers_for(f"{resource}:add")
    assert (await client.post(url, headers=own, json={"name": "Blue"})).status_code == 201


async def test_disable_reason_permissions(client: httpx.AsyncClient, headers_for):
    viewer = await headers_for("disable_student:view")
    assert (await client.get(f"{API}/disable-reasons", headers=viewer)).status_code == 200
    denied = await client.post(f"{API}/disable-reasons", headers=viewer, json={"name": "X"})
    assert denied.status_code == 403


async def test_enrollment_crud(client: httpx.AsyncClient, factory: Factory, superadmin_headers):
    year = await factory.current_academic_year()
    other_year = await factory.academic_year()
    cs = await factory.class_section("E1")
    cs2 = await factory.class_section("E2")
    kid = await factory.student()
    mate = await factory.student()
    await factory.enrollment(mate, year=year, class_section=cs, roll_no="9")

    created = await client.post(
        f"{API}/enrollments",
        headers=superadmin_headers,
        json={"student_id": kid.id, "class_section_id": cs.id, "roll_no": "3"},
    )
    assert created.status_code == 201, created.text
    enrollment = created.json()
    assert enrollment["academic_year_id"] == year.id
    again = await client.post(
        f"{API}/enrollments",
        headers=superadmin_headers,
        json={"student_id": kid.id, "class_section_id": cs2.id},
    )
    assert again.status_code == 409
    assert again.json()["error"]["code"] == "already_enrolled"

    older = await client.post(
        f"{API}/enrollments",
        headers={**superadmin_headers, "X-Academic-Year": str(other_year.id)},
        json={"student_id": kid.id, "class_section_id": cs2.id},
    )
    assert older.status_code == 201

    roll_clash = await client.patch(
        f"{API}/enrollments/{enrollment['id']}", headers=superadmin_headers, json={"roll_no": "9"}
    )
    assert roll_clash.status_code == 409
    moved = await client.patch(
        f"{API}/enrollments/{enrollment['id']}",
        headers=superadmin_headers,
        json={"class_section_id": cs2.id, "roll_no": "9"},
    )
    assert moved.status_code == 200
    assert moved.json()["class_section_label"] == cs2.label
    left = await client.patch(
        f"{API}/enrollments/{enrollment['id']}", headers=superadmin_headers, json={"status": "left"}
    )
    assert left.json()["status"] == "left"
    assert left.json()["left_on"] is not None

    history = await client.get(f"{API}/students/{kid.id}/enrollments", headers=superadmin_headers)
    assert len(history.json()) == 2

    deleted = await client.delete(
        f"{API}/enrollments/{older.json()['id']}", headers=superadmin_headers
    )
    assert deleted.status_code == 204
    missing = await client.delete(f"{API}/enrollments/99999999", headers=superadmin_headers)
    assert missing.status_code == 404


async def test_enrollment_permissions(client: httpx.AsyncClient, factory: Factory, headers_for):
    kid = await factory.student()
    cs = await factory.class_section()
    viewer = await headers_for("student:view")
    denied = await client.post(
        f"{API}/enrollments", headers=viewer, json={"student_id": kid.id, "class_section_id": cs.id}
    )
    assert denied.status_code == 403
    assert (
        await client.get(f"{API}/students/{kid.id}/enrollments", headers=viewer)
    ).status_code == 200


async def _promotion_setup(factory: Factory):
    source_year = await factory.current_academic_year()
    target_year = await factory.academic_year()
    source = await factory.class_section("P5")
    target = await factory.class_section("P6")
    kids = [await factory.student(first_name=f"Kid{i}") for i in range(3)]
    for i, kid in enumerate(kids):
        await factory.enrollment(kid, year=source_year, class_section=source, roll_no=str(i + 1))
    scope = {
        "from_academic_year_id": source_year.id,
        "from_class_section_id": source.id,
        "to_academic_year_id": target_year.id,
        "to_class_section_id": target.id,
    }
    return scope, kids, source, target, target_year


async def test_promotion_preview_apply_and_idempotency(
    client: httpx.AsyncClient, factory: Factory, superadmin_headers
):
    scope, kids, source, target, target_year = await _promotion_setup(factory)
    preview = await client.post(
        f"{API}/enrollments/promote/preview", headers=superadmin_headers, json=scope
    )
    assert preview.status_code == 200, preview.text
    candidates = preview.json()["candidates"]
    assert [c["student_id"] for c in candidates] == [k.id for k in kids]
    assert not any(c["already_processed"] for c in candidates)

    body = {
        **scope,
        "students": [
            {"student_id": kids[0].id, "action": "promote", "roll_no": "1"},
            {"student_id": kids[1].id, "action": "repeat"},
            {"student_id": kids[2].id, "action": "leave"},
        ],
    }
    applied = await client.post(f"{API}/enrollments/promote", headers=superadmin_headers, json=body)
    assert applied.status_code == 200, applied.text
    result = applied.json()
    assert result["applied"] == 3

    history0 = (
        await client.get(f"{API}/students/{kids[0].id}/enrollments", headers=superadmin_headers)
    ).json()
    by_year = {h["academic_year_id"]: h for h in history0}
    assert by_year[target_year.id]["class_section_id"] == target.id
    assert by_year[scope["from_academic_year_id"]]["status"] == EnrollmentStatus.PROMOTED.value
    history1 = (
        await client.get(f"{API}/students/{kids[1].id}/enrollments", headers=superadmin_headers)
    ).json()
    assert {h["academic_year_id"]: h for h in history1}[target_year.id]["class_section_id"] == (
        source.id
    )
    history2 = (
        await client.get(f"{API}/students/{kids[2].id}/enrollments", headers=superadmin_headers)
    ).json()
    assert [h["status"] for h in history2] == ["left"]

    replay = await client.post(f"{API}/enrollments/promote", headers=superadmin_headers, json=body)
    assert replay.status_code == 200
    assert replay.json() == {**replay.json(), "applied": 0, "unchanged": 3}

    again = await client.post(
        f"{API}/enrollments/promote/preview", headers=superadmin_headers, json=scope
    )
    assert all(c["already_processed"] for c in again.json()["candidates"])

    logs = await client.get(
        f"{API}/audit-logs",
        headers=superadmin_headers,
        params={"entity_type": "enrollment", "action": "promote"},
    )
    assert logs.json()["total"] >= 1


async def test_promotion_is_all_or_nothing(
    client: httpx.AsyncClient, factory: Factory, superadmin_headers
):
    scope, kids, _source, target, target_year = await _promotion_setup(factory)
    elsewhere = await factory.class_section("P7")
    await factory.enrollment(kids[1], year=target_year, class_section=elsewhere)
    body = {
        **scope,
        "students": [
            {"student_id": kids[0].id, "action": "promote"},
            {"student_id": kids[1].id, "action": "promote"},
        ],
    }
    refused = await client.post(f"{API}/enrollments/promote", headers=superadmin_headers, json=body)
    assert refused.status_code == 409
    error = refused.json()["error"]
    assert error["code"] == "promotion_conflict"
    assert [p["student_id"] for p in error["details"]["students"]] == [kids[1].id]
    # nothing was applied for kids[0]
    history = (
        await client.get(f"{API}/students/{kids[0].id}/enrollments", headers=superadmin_headers)
    ).json()
    assert [h["status"] for h in history] == ["active"]

    outsider = await factory.student()
    not_in_source = await client.post(
        f"{API}/enrollments/promote",
        headers=superadmin_headers,
        json={**scope, "students": [{"student_id": outsider.id, "action": "promote"}]},
    )
    assert not_in_source.status_code == 409
    assert target.id


async def test_promotion_validation_and_permissions(
    client: httpx.AsyncClient, factory: Factory, superadmin_headers, headers_for
):
    scope, kids, *_ = await _promotion_setup(factory)
    same_year = {**scope, "to_academic_year_id": scope["from_academic_year_id"]}
    assert (
        await client.post(
            f"{API}/enrollments/promote/preview", headers=superadmin_headers, json=same_year
        )
    ).status_code == 422
    dupes = {
        **scope,
        "students": [
            {"student_id": kids[0].id, "action": "promote"},
            {"student_id": kids[0].id, "action": "leave"},
        ],
    }
    assert (
        await client.post(f"{API}/enrollments/promote", headers=superadmin_headers, json=dupes)
    ).status_code == 422
    bad_action = {**scope, "students": [{"student_id": kids[0].id, "action": "graduate"}]}
    assert (
        await client.post(f"{API}/enrollments/promote", headers=superadmin_headers, json=bad_action)
    ).status_code == 422

    viewer = await headers_for("promote_student:view")
    assert (
        await client.post(f"{API}/enrollments/promote/preview", headers=viewer, json=scope)
    ).status_code == 200
    denied = await client.post(
        f"{API}/enrollments/promote",
        headers=viewer,
        json={**scope, "students": [{"student_id": kids[0].id, "action": "promote"}]},
    )
    assert denied.status_code == 403
