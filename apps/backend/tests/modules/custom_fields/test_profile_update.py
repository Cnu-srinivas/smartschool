"""Student profile self-service: settings, portal edit (direct / queued), approval queue."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import httpx
import pytest

from app.modules.core_students.models import Guardian, Student
from app.modules.users.models import UserType
from tests.factories import Factory, auth_headers

API = "/api/v1"


@dataclass
class Family:
    kid: Student
    sibling: Student
    stranger: Student
    guardian: Guardian
    pupil: dict[str, str]
    parent: dict[str, str]
    stranger_pupil: dict[str, str]


@pytest.fixture
async def family(factory: Factory) -> Family:
    year = await factory.current_academic_year()
    cs = await factory.class_section("Grade 6")
    kid = await factory.student(first_name="Ann", gender="female", mobile_no="+100")
    sibling = await factory.student(first_name="Bo")
    stranger = await factory.student(first_name="Cy")
    for s in (kid, sibling, stranger):
        await factory.enrollment(s, year=year, class_section=cs)
    guardian = await factory.guardian(children=[kid, sibling], father_name="Sam")
    await factory.guardian(children=[stranger])
    pupil = auth_headers(await factory.user(user_type=UserType.STUDENT, student=kid))
    parent = auth_headers(await factory.user(user_type=UserType.PARENT, guardian=guardian))
    stranger_pupil = auth_headers(await factory.user(user_type=UserType.STUDENT, student=stranger))
    return Family(kid, sibling, stranger, guardian, pupil, parent, stranger_pupil)


async def configure(
    client: httpx.AsyncClient, headers: dict[str, str], **body: Any
) -> dict[str, Any]:
    response = await client.put(
        f"{API}/student-profile-update/settings", headers=headers, json=body
    )
    assert response.status_code == 200, response.text
    return response.json()


async def test_settings_endpoints(
    client: httpx.AsyncClient, superadmin_headers: dict[str, str], headers_for: Any
) -> None:
    read = await client.get(f"{API}/student-profile-update/settings", headers=superadmin_headers)
    assert read.status_code == 200
    data = read.json()
    assert data["student_enabled"] is False
    assert data["requires_approval"] is True
    keys = {f["key"] for f in data["available_fields"]}
    assert {"mobile_no", "father_phone", "first_name"} <= keys
    assert "admission_no" not in keys
    assert "category_id" not in keys

    bad = await client.put(
        f"{API}/student-profile-update/settings",
        headers=superadmin_headers,
        json={"student_fields": ["mobile_no", "admission_no"]},
    )
    assert bad.status_code == 422

    saved = await configure(
        client, superadmin_headers, student_enabled=True, student_fields=["mobile_no", "mobile_no"]
    )
    assert saved["student_fields"] == ["mobile_no"]

    viewer = await headers_for("student_profile_update:view")
    assert (
        await client.get(f"{API}/student-profile-update/settings", headers=viewer)
    ).status_code == 200
    denied = await client.put(
        f"{API}/student-profile-update/settings", headers=viewer, json={"student_enabled": True}
    )
    assert denied.status_code == 403
    assert (
        await client.get(f"{API}/student-profile-update/requests", headers=await headers_for())
    ).status_code == 403


async def test_direct_edit_and_ownership(
    client: httpx.AsyncClient, family: Family, superadmin_headers: dict[str, str], db: Any
) -> None:
    sid = family.kid.id
    disabled = await client.patch(
        f"{API}/portal/students/{sid}/profile",
        headers=family.pupil,
        json={"fields": {"mobile_no": "+200"}},
    )
    assert disabled.status_code == 403
    assert disabled.json()["error"]["code"] == "profile_edit_disabled"

    await configure(
        client, superadmin_headers, student_enabled=True, requires_approval=False,
        student_fields=["mobile_no", "religion", "father_phone"],
    )  # fmt: skip
    info = await client.get(f"{API}/portal/students/{sid}/profile-update", headers=family.pupil)
    assert info.status_code == 200, info.text
    body = info.json()
    assert body["can_edit"] is True
    assert body["requires_approval"] is False
    assert {f["key"]: f["value"] for f in body["fields"]}["mobile_no"] == "+100"

    applied = await client.patch(
        f"{API}/portal/students/{sid}/profile",
        headers=family.pupil,
        json={"fields": {"mobile_no": "+300", "father_phone": "+999"}},
    )
    assert applied.status_code == 200, applied.text
    assert applied.json() == {"status": "applied", "request": None}
    await db.refresh(family.kid)
    await db.refresh(family.guardian)
    assert family.kid.mobile_no == "+300"
    assert family.guardian.father_phone == "+999"

    not_editable = await client.patch(
        f"{API}/portal/students/{sid}/profile",
        headers=family.pupil,
        json={"fields": {"first_name": "Hacker"}},
    )
    assert not_editable.status_code == 422
    assert not_editable.json()["error"]["code"] == "field_not_editable"
    invalid = await client.patch(
        f"{API}/portal/students/{sid}/profile",
        headers=family.pupil,
        json={"fields": {"mobile_no": "call me"}},
    )
    assert invalid.status_code == 422
    assert invalid.json()["error"]["details"][0]["loc"] == ["body", "fields", "mobile_no"]
    unchanged = await client.patch(
        f"{API}/portal/students/{sid}/profile",
        headers=family.pupil,
        json={"fields": {"mobile_no": "+300"}},
    )
    assert unchanged.status_code == 422
    assert unchanged.json()["error"]["code"] == "no_changes"

    # ownership: another student's profile, and a parent's non-child, are 404
    for headers, target in (
        (family.pupil, family.sibling.id),
        (family.stranger_pupil, sid),
        (family.parent, family.stranger.id),
    ):
        response = await client.patch(
            f"{API}/portal/students/{target}/profile",
            headers=headers,
            json={"fields": {"mobile_no": "+1"}},
        )
        assert response.status_code == 404
        assert (
            await client.get(f"{API}/portal/students/{target}/profile-update", headers=headers)
        ).status_code == 404
    # the parent panel is still off
    parent = await client.patch(
        f"{API}/portal/students/{sid}/profile",
        headers=family.parent,
        json={"fields": {"mobile_no": "+1"}},
    )
    assert parent.status_code == 403
    staff = await client.get(
        f"{API}/portal/students/{sid}/profile-update", headers=superadmin_headers
    )
    assert staff.status_code == 403

    logs = await client.get(
        f"{API}/audit-logs",
        headers=superadmin_headers,
        params={"entity_type": "student", "entity_id": str(sid)},
    )
    assert any(e["action"] == "update" for e in logs.json()["items"])


async def test_queued_edit_approve_reject_cancel(
    client: httpx.AsyncClient,
    family: Family,
    superadmin_headers: dict[str, str],
    headers_for: Any,
    db: Any,
) -> None:
    custom = await client.post(
        f"{API}/custom-fields",
        headers=superadmin_headers,
        json={"entity": "student", "label": "Allergies", "field_type": "text",
              "visible_on_portal": True},
    )  # fmt: skip
    assert custom.status_code == 201
    await configure(
        client, superadmin_headers, parent_enabled=True, requires_approval=True,
        parent_fields=["mobile_no", "guardian_phone", "custom:allergies"],
    )  # fmt: skip
    sid = family.kid.id
    submitted = await client.patch(
        f"{API}/portal/students/{sid}/profile",
        headers=family.parent,
        json={"fields": {"mobile_no": "+555", "custom:allergies": "Peanuts"}},
    )
    assert submitted.status_code == 200, submitted.text
    result = submitted.json()
    assert result["status"] == "pending"
    request = result["request"]
    assert request["requester_type"] == "parent"
    assert request["changes"] == {
        "mobile_no": {"from": "+100", "to": "+555"},
        "custom:allergies": {"from": None, "to": "Peanuts"},
    }
    await db.refresh(family.kid)
    assert family.kid.mobile_no == "+100"  # not applied yet

    again = await client.patch(
        f"{API}/portal/students/{sid}/profile",
        headers=family.parent,
        json={"fields": {"guardian_phone": "+111"}},
    )
    assert again.status_code == 409
    assert again.json()["error"]["code"] == "pending_request_exists"

    queue = await client.get(
        f"{API}/student-profile-update/requests",
        headers=superadmin_headers,
        params={"status": "pending"},
    )
    assert queue.status_code == 200
    assert queue.json()["total"] == 1

    viewer = await headers_for("student_profile_update:view")
    denied = await client.post(
        f"{API}/student-profile-update/requests/{request['id']}/approve", headers=viewer
    )
    assert denied.status_code == 403

    approved = await client.post(
        f"{API}/student-profile-update/requests/{request['id']}/approve",
        headers=superadmin_headers,
        json={"note": "ok"},
    )
    assert approved.status_code == 200, approved.text
    assert approved.json()["status"] == "approved"
    assert approved.json()["reviewed_by"] == "root"
    await db.refresh(family.kid)
    assert family.kid.mobile_no == "+555"
    assert family.kid.custom_fields == {"allergies": "Peanuts"}
    twice = await client.post(
        f"{API}/student-profile-update/requests/{request['id']}/approve",
        headers=superadmin_headers,
    )
    assert twice.status_code == 409
    assert twice.json()["error"]["code"] == "not_pending"

    # visible_on_portal custom fields are shown to the family
    info = await client.get(f"{API}/portal/students/{sid}/profile-update", headers=family.parent)
    assert info.json()["custom_fields"] == [
        {"key": "allergies", "label": "Allergies", "field_type": "text", "value": "Peanuts"}
    ]
    assert info.json()["last_request"]["status"] == "approved"

    second = await client.patch(
        f"{API}/portal/students/{sid}/profile",
        headers=family.parent,
        json={"fields": {"guardian_phone": "+42"}},
    )
    second_id = second.json()["request"]["id"]
    rejected = await client.post(
        f"{API}/student-profile-update/requests/{second_id}/reject",
        headers=superadmin_headers,
        json={"note": "Call the office"},
    )
    assert rejected.status_code == 200
    assert rejected.json()["review_note"] == "Call the office"
    await db.refresh(family.guardian)
    assert family.guardian.guardian_phone != "+42"

    third = await client.patch(
        f"{API}/portal/students/{sid}/profile",
        headers=family.parent,
        json={"fields": {"guardian_phone": "+43"}},
    )
    third_id = third.json()["request"]["id"]
    # a stranger cannot cancel it; the family can
    foreign = await client.post(
        f"{API}/portal/students/{family.stranger.id}/profile-update/requests/{third_id}/cancel",
        headers=family.stranger_pupil,
    )
    assert foreign.status_code == 404
    cancelled = await client.post(
        f"{API}/portal/students/{sid}/profile-update/requests/{third_id}/cancel",
        headers=family.parent,
    )
    assert cancelled.status_code == 200
    assert cancelled.json()["status"] == "cancelled"
