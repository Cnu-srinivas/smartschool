"""Admission enquiries: CRUD, follow-ups, conversion, stats and widgets."""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from datetime import date, timedelta
from typing import Any

import httpx
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.admissions.models import AdmissionStatus, OnlineAdmission
from tests.factories import Factory
from tests.modules.front_office.conftest import (
    API,
    FrontOfficeFactory,
    audit_actions,
    code,
    set_modules,
)

Headers = Callable[..., Awaitable[dict[str, str]]]
TODAY = date.today()


async def make_enquiry(
    client: httpx.AsyncClient, headers: dict[str, str], **fields: Any
) -> dict[str, Any]:
    body = {"name": "Maya Rao", "phone": "+91 98450 00001", "enquiry_date": TODAY.isoformat()}
    body.update(fields)
    res = await client.post(f"{API}/enquiries", json=body, headers=headers)
    assert res.status_code == 201, res.text
    return dict(res.json())


async def test_enquiry_crud_and_filters(
    client: httpx.AsyncClient,
    superadmin_headers: dict[str, str],
    fo: FrontOfficeFactory,
    factory: Factory,
) -> None:
    source = await fo.source("Website")
    reference = await fo.reference("Alumni")
    cs = await factory.class_section("Grade 4", "A")
    staff = await factory.staff(first_name="Tom")
    created = await make_enquiry(
        client,
        superadmin_headers,
        email="maya@example.com",
        class_id=cs.class_id,
        source_id=source.id,
        reference_id=reference.id,
        assigned_staff_id=staff.id,
        next_follow_up_date=(TODAY + timedelta(days=3)).isoformat(),
        no_of_children=2,
        description="<script>alert(1)</script> wants a seat",
    )
    assert created["status"] == "active"
    assert created["school_class"]["name"] == "Grade 4"
    assert created["source"]["name"] == "Website"
    assert created["assigned_staff"]["id"] == staff.id
    assert created["created_by"] == "root"
    # Stored and returned verbatim (the UI escapes it); never interpreted.
    assert created["description"] == "<script>alert(1)</script> wants a seat"
    other = await make_enquiry(client, superadmin_headers, name="Other", phone="+1 222")

    listing = await client.get(
        f"{API}/enquiries", params={"source_id": source.id}, headers=superadmin_headers
    )
    assert [i["id"] for i in listing.json()["items"]] == [created["id"]]
    listing = await client.get(
        f"{API}/enquiries", params={"q": "other", "sort": "name"}, headers=superadmin_headers
    )
    assert [i["id"] for i in listing.json()["items"]] == [other["id"]]
    listing = await client.get(
        f"{API}/enquiries", params={"phone": "+1 222"}, headers=superadmin_headers
    )
    assert [i["id"] for i in listing.json()["items"]] == [other["id"]]

    res = await client.patch(
        f"{API}/enquiries/{created['id']}",
        json={"status": "passive", "note": "call back later", "assigned_staff_id": None},
        headers=superadmin_headers,
    )
    assert res.status_code == 200, res.text
    assert res.json()["status"] == "passive"
    assert res.json()["assigned_staff"] is None

    bad = await client.patch(
        f"{API}/enquiries/{created['id']}",
        json={"next_follow_up_date": (TODAY - timedelta(days=10)).isoformat()},
        headers=superadmin_headers,
    )
    assert bad.status_code == 422

    res = await client.delete(f"{API}/enquiries/{other['id']}", headers=superadmin_headers)
    assert res.status_code == 204
    assert (
        await client.get(f"{API}/enquiries/{other['id']}", headers=superadmin_headers)
    ).status_code == 404
    actions = await audit_actions(client, superadmin_headers, "front_office_enquiry", created["id"])
    assert {"create", "update"} <= set(actions)


async def test_enquiry_validation_and_permissions(
    client: httpx.AsyncClient, headers_for: Headers, fo: FrontOfficeFactory
) -> None:
    viewer = await headers_for("admission_enquiry:view")
    adder = await headers_for("admission_enquiry:add", "admission_enquiry:view")
    denied = await client.post(
        f"{API}/enquiries",
        json={"name": "A", "phone": "123", "enquiry_date": TODAY.isoformat()},
        headers=viewer,
    )
    assert denied.status_code == 403
    assert (await client.get(f"{API}/enquiries", headers=await headers_for())).status_code == 403

    invalid = await client.post(
        f"{API}/enquiries",
        json={"name": "A", "phone": "not a phone!", "enquiry_date": TODAY.isoformat()},
        headers=adder,
    )
    assert invalid.status_code == 422
    assert code(invalid) == "validation_error"

    inactive = await fo.source("Old", is_active=False)
    res = await client.post(
        f"{API}/enquiries",
        json={
            "name": "A",
            "phone": "123",
            "enquiry_date": TODAY.isoformat(),
            "source_id": inactive.id,
        },
        headers=adder,
    )
    assert res.status_code == 422
    assert res.json()["error"]["details"][0]["loc"] == ["body", "source_id"]

    created = await make_enquiry(client, adder)
    no_edit = await client.patch(
        f"{API}/enquiries/{created['id']}", json={"status": "dead"}, headers=adder
    )
    assert no_edit.status_code == 403
    no_delete = await client.delete(f"{API}/enquiries/{created['id']}", headers=adder)
    assert no_delete.status_code == 403


async def test_follow_ups_move_next_date_and_overdue(
    client: httpx.AsyncClient, headers_for: Headers
) -> None:
    headers = await headers_for(
        "admission_enquiry:view",
        "admission_enquiry:add",
        "admission_enquiry_follow_up:view",
        "admission_enquiry_follow_up:add",
        "admission_enquiry_follow_up:delete",
    )
    enquiry = await make_enquiry(
        client,
        headers,
        enquiry_date=(TODAY - timedelta(days=10)).isoformat(),
        next_follow_up_date=(TODAY - timedelta(days=2)).isoformat(),
    )
    assert enquiry["is_overdue"] is True
    due = await client.get(f"{API}/enquiries", params={"follow_up_due": "true"}, headers=headers)
    assert enquiry["id"] in [i["id"] for i in due.json()["items"]]

    first_next = TODAY + timedelta(days=5)
    res = await client.post(
        f"{API}/enquiries/{enquiry['id']}/follow-ups",
        json={
            "follow_up_date": (TODAY - timedelta(days=1)).isoformat(),
            "next_follow_up_date": (TODAY + timedelta(days=1)).isoformat(),
            "response": "Interested",
        },
        headers=headers,
    )
    assert res.status_code == 201, res.text
    res = await client.post(
        f"{API}/enquiries/{enquiry['id']}/follow-ups",
        json={
            "follow_up_date": TODAY.isoformat(),
            "next_follow_up_date": first_next.isoformat(),
            "response": "Visiting the campus",
            "note": "with grandparents",
        },
        headers=headers,
    )
    body = res.json()
    assert body["next_follow_up_date"] == first_next.isoformat()
    assert body["is_overdue"] is False
    assert body["follow_up_count"] == 2
    assert body["last_follow_up_date"] == TODAY.isoformat()

    timeline = await client.get(f"{API}/enquiries/{enquiry['id']}/follow-ups", headers=headers)
    items = timeline.json()["items"]
    assert [i["response"] for i in items] == ["Visiting the campus", "Interested"]
    assert items[0]["created_by"] is not None

    # A status change with the follow-up needs admission_enquiry:edit.
    denied = await client.post(
        f"{API}/enquiries/{enquiry['id']}/follow-ups",
        json={"follow_up_date": TODAY.isoformat(), "response": "Lost", "status": "lost"},
        headers=headers,
    )
    assert denied.status_code == 403

    invalid = await client.post(
        f"{API}/enquiries/{enquiry['id']}/follow-ups",
        json={
            "follow_up_date": TODAY.isoformat(),
            "next_follow_up_date": (TODAY - timedelta(days=1)).isoformat(),
            "response": "x",
        },
        headers=headers,
    )
    assert invalid.status_code == 422

    # Deleting the latest follow-up falls back to the previous one's next date.
    res = await client.delete(
        f"{API}/enquiries/{enquiry['id']}/follow-ups/{items[0]['id']}", headers=headers
    )
    assert res.status_code == 204
    after = await client.get(f"{API}/enquiries/{enquiry['id']}", headers=headers)
    assert after.json()["next_follow_up_date"] == (TODAY + timedelta(days=1)).isoformat()
    missing = await client.delete(
        f"{API}/enquiries/{enquiry['id']}/follow-ups/{items[0]['id']}", headers=headers
    )
    assert missing.status_code == 404

    viewer = await headers_for("admission_enquiry:view")
    assert (
        await client.get(f"{API}/enquiries/{enquiry['id']}/follow-ups", headers=viewer)
    ).status_code == 403


def convert_body(cs_id: int, **fields: Any) -> dict[str, Any]:
    body: dict[str, Any] = {
        "class_section_id": cs_id,
        "first_name": "Ira",
        "last_name": "Rao",
        "gender": "female",
        "date_of_birth": "2018-05-04",
        "guardian_name": "Maya Rao",
        "guardian_phone": "+91 98450 00001",
        "guardian_is": "mother",
    }
    body.update(fields)
    return body


async def test_convert_creates_admission_application(
    client: httpx.AsyncClient,
    headers_for: Headers,
    superadmin_headers: dict[str, str],
    factory: Factory,
    db: AsyncSession,
) -> None:
    cs = await factory.class_section("Grade 1", "A")
    editor = await headers_for(
        "admission_enquiry:view", "admission_enquiry:add", "admission_enquiry:edit",
        "admission_enquiry:delete",
    )  # fmt: skip
    enquiry = await make_enquiry(
        client, editor, next_follow_up_date=(TODAY + timedelta(days=2)).isoformat()
    )

    invalid = await client.post(
        f"{API}/enquiries/{enquiry['id']}/convert",
        json=convert_body(cs.id, gender=None),
        headers=editor,
    )
    assert invalid.status_code == 422
    unknown_cs = await client.post(
        f"{API}/enquiries/{enquiry['id']}/convert",
        json=convert_body(999_999),
        headers=editor,
    )
    assert unknown_cs.status_code == 422

    res = await client.post(
        f"{API}/enquiries/{enquiry['id']}/convert", json=convert_body(cs.id), headers=editor
    )
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["status"] == "won"
    assert body["converted_at"] is not None
    assert body["next_follow_up_date"] is None
    admission = body["admission"]
    assert admission["status"] == "submitted"
    assert len(admission["reference_no"]) == 10

    application = await db.get(OnlineAdmission, admission["id"])
    assert application is not None
    assert application.status is AdmissionStatus.SUBMITTED
    assert application.class_section_id == cs.id
    assert application.guardian_name == "Maya Rao"

    # It shows up in online admission for review.
    listing = await client.get("/api/v1/admissions", headers=superadmin_headers)
    assert admission["id"] in [a["id"] for a in listing.json()["items"]]

    again = await client.post(
        f"{API}/enquiries/{enquiry['id']}/convert", json=convert_body(cs.id), headers=editor
    )
    assert again.status_code == 409
    assert code(again) == "already_converted"
    locked = await client.patch(
        f"{API}/enquiries/{enquiry['id']}", json={"status": "lost"}, headers=editor
    )
    assert locked.status_code == 409
    kept = await client.delete(f"{API}/enquiries/{enquiry['id']}", headers=editor)
    assert kept.status_code == 409
    assert code(kept) == "enquiry_converted"
    actions = await audit_actions(client, superadmin_headers, "front_office_enquiry", enquiry["id"])
    assert "convert" in actions


async def test_convert_rules(
    client: httpx.AsyncClient, headers_for: Headers, factory: Factory, db: AsyncSession
) -> None:
    cs = await factory.class_section()
    viewer = await headers_for("admission_enquiry:view", "admission_enquiry:add")
    editor = await headers_for("admission_enquiry:view", "admission_enquiry:edit")
    enquiry = await make_enquiry(client, viewer)
    denied = await client.post(
        f"{API}/enquiries/{enquiry['id']}/convert", json=convert_body(cs.id), headers=viewer
    )
    assert denied.status_code == 403

    lost = await make_enquiry(client, viewer, phone="+1 333")
    await client.patch(f"{API}/enquiries/{lost['id']}", json={"status": "lost"}, headers=editor)
    res = await client.post(
        f"{API}/enquiries/{lost['id']}/convert", json=convert_body(cs.id), headers=editor
    )
    assert res.status_code == 409
    assert code(res) == "enquiry_closed"

    await set_modules(db, online_admission=False)
    res = await client.post(
        f"{API}/enquiries/{enquiry['id']}/convert", json=convert_body(cs.id), headers=editor
    )
    assert res.status_code == 409
    assert code(res) == "module_disabled"


async def test_stats_and_widgets(
    client: httpx.AsyncClient, superadmin_headers: dict[str, str], headers_for: Headers
) -> None:
    first = await make_enquiry(client, superadmin_headers)
    await make_enquiry(client, superadmin_headers, phone="+1 1")
    await client.patch(
        f"{API}/enquiries/{first['id']}", json={"status": "won"}, headers=superadmin_headers
    )
    stats = await client.get(f"{API}/enquiries/stats", headers=superadmin_headers)
    assert stats.status_code == 200
    body = stats.json()
    assert body["total"] >= 2
    assert body["by_status"]["won"] >= 1
    assert set(body["by_status"]) == {"active", "passive", "won", "lost", "dead"}

    widgets = await client.get(
        "/api/v1/dashboard/widgets",
        params=[("keys", "enquiry_overview_widget"), ("keys", "converted_leads_widget")],
        headers=superadmin_headers,
    )
    assert widgets.status_code == 200, widgets.text
    by_key = {w["key"]: w for w in widgets.json()["widgets"]}
    overview = by_key["enquiry_overview_widget"]["data"]
    assert overview["value"] == body["total"]
    assert {s["label"] for s in overview["series"]} == {"Active", "Passive", "Won", "Lost", "Dead"}
    converted = by_key["converted_leads_widget"]["data"]
    assert converted["value"] == body["by_status"]["won"]
    assert converted["hint_value"] == body["total"]

    # Widgets need their own permission.
    limited = await headers_for("converted_leads_widget:view")
    widgets = await client.get("/api/v1/dashboard/widgets", headers=limited)
    keys = {w["key"] for w in widgets.json()["widgets"]}
    assert "converted_leads_widget" in keys
    assert "enquiry_overview_widget" not in keys
