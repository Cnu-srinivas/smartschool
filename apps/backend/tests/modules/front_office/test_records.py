"""Visitor book, phone call log, postal dispatch/receive and complaints."""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from datetime import date, timedelta
from typing import Any

import httpx
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.files.models import StoredFile
from tests.factories import Factory
from tests.modules.front_office.conftest import (
    API,
    PDF,
    PNG,
    FrontOfficeFactory,
    audit_actions,
    code,
)

Headers = Callable[..., Awaitable[dict[str, str]]]
TODAY = date.today()
ALL = ("view", "add", "edit", "delete")


def perms(resource: str, actions: tuple[str, ...] = ALL) -> list[str]:
    return [f"{resource}:{a}" for a in actions]


# --- Visitors ---------------------------------------------------------------------------------


async def test_visitor_crud_meeting_targets_and_check_out(
    client: httpx.AsyncClient,
    headers_for: Headers,
    superadmin_headers: dict[str, str],
    fo: FrontOfficeFactory,
    factory: Factory,
) -> None:
    headers = await headers_for(*perms("visitor_book"))
    purpose = await fo.purpose("Parent meeting")
    staff = await factory.staff(first_name="Ada")
    kid = await factory.student(first_name="Kai")
    cs = await factory.class_section("Grade 3", "C")
    await factory.enrollment(kid, class_section=cs)

    res = await client.post(
        f"{API}/visitors",
        json={
            "purpose_id": purpose.id,
            "name": "Mr Visitor",
            "phone": "+44 20 7946 0000",
            "id_proof": "Passport X123",
            "number_of_persons": 2,
            "visit_date": TODAY.isoformat(),
            "check_in_time": "09:30",
            "meeting_with": "student",
            "student_id": kid.id,
        },
        headers=headers,
    )
    assert res.status_code == 201, res.text
    visitor = res.json()
    assert visitor["purpose"]["name"] == "Parent meeting"
    assert visitor["student"]["class_section_label"] == cs.label
    assert visitor["staff"] is None
    assert visitor["id_proof_file"] is None

    # Inconsistent targets are rejected (schema and merged update).
    bad = await client.post(
        f"{API}/visitors",
        json={"name": "X", "visit_date": TODAY.isoformat(), "meeting_with": "staff"},
        headers=headers,
    )
    assert bad.status_code == 422
    unknown = await client.post(
        f"{API}/visitors",
        json={
            "name": "X",
            "visit_date": TODAY.isoformat(),
            "meeting_with": "staff",
            "staff_id": 987654,
        },
        headers=headers,
    )
    assert unknown.status_code == 422
    assert unknown.json()["error"]["details"][0]["loc"] == ["body", "staff_id"]

    # Switching to staff clears the student.
    res = await client.patch(
        f"{API}/visitors/{visitor['id']}",
        json={"meeting_with": "staff", "staff_id": staff.id},
        headers=headers,
    )
    assert res.status_code == 200, res.text
    assert res.json()["student"] is None
    assert res.json()["staff"]["id"] == staff.id
    res = await client.patch(
        f"{API}/visitors/{visitor['id']}", json={"meeting_with": "student"}, headers=headers
    )
    assert res.status_code == 422

    early = await client.post(
        f"{API}/visitors/{visitor['id']}/check-out", json={"check_out_time": "08:00"},
        headers=headers,
    )  # fmt: skip
    assert early.status_code == 422
    res = await client.post(
        f"{API}/visitors/{visitor['id']}/check-out",
        json={"check_out_time": "10:15"},
        headers=headers,
    )
    assert res.status_code == 200
    assert res.json()["check_out_time"] == "10:15:00"
    again = await client.post(f"{API}/visitors/{visitor['id']}/check-out", json={}, headers=headers)
    assert again.status_code == 409

    listing = await client.get(
        f"{API}/visitors",
        params={"checked_out": "true", "staff_id": staff.id},
        headers=headers,
    )
    assert [v["id"] for v in listing.json()["items"]] == [visitor["id"]]

    res = await client.delete(f"{API}/visitors/{visitor['id']}", headers=headers)
    assert res.status_code == 204
    actions = await audit_actions(client, superadmin_headers, "front_office_visitor", visitor["id"])
    assert {"create", "update", "delete"} <= set(actions)


async def test_visitor_id_proof_upload_is_validated_and_access_controlled(
    client: httpx.AsyncClient,
    headers_for: Headers,
    db: AsyncSession,
) -> None:
    clerk = await headers_for(*perms("visitor_book"))
    res = await client.post(
        f"{API}/visitors",
        json={"name": "V", "visit_date": TODAY.isoformat()},
        headers=clerk,
    )
    visitor_id = res.json()["id"]

    evil = await client.post(
        f"{API}/visitors/{visitor_id}/id-proof",
        files={"file": ("proof.html", b"<html><script>x</script>", "text/html")},
        headers=clerk,
    )
    assert evil.status_code == 422
    fake = await client.post(
        f"{API}/visitors/{visitor_id}/id-proof",
        files={"file": ("proof.png", b"not really a png", "image/png")},
        headers=clerk,
    )
    assert fake.status_code == 422

    res = await client.post(
        f"{API}/visitors/{visitor_id}/id-proof",
        files={"file": ("passport.png", PNG, "image/png")},
        headers=clerk,
    )
    assert res.status_code == 200, res.text
    first = res.json()["id_proof_file"]
    assert first["original_name"] == "passport.png"

    download = await client.get(f"{API}/visitors/{visitor_id}/id-proof", headers=clerk)
    assert download.status_code == 200
    assert download.content == PNG
    assert "attachment" in download.headers["content-disposition"]

    # Holding no visitor_book permission (even file:view-less staff) cannot fetch it here.
    outsider = await headers_for("phone_call_log:view")
    assert (
        await client.get(f"{API}/visitors/{visitor_id}/id-proof", headers=outsider)
    ).status_code == 403
    viewer = await headers_for("visitor_book:view")
    replace = await client.post(
        f"{API}/visitors/{visitor_id}/id-proof",
        files={"file": ("p.pdf", PDF, "application/pdf")},
        headers=viewer,
    )
    assert replace.status_code == 403

    # Replacing deletes the old file record.
    res = await client.post(
        f"{API}/visitors/{visitor_id}/id-proof",
        files={"file": ("scan.pdf", PDF, "application/pdf")},
        headers=clerk,
    )
    assert res.json()["id_proof_file"]["original_name"] == "scan.pdf"
    assert await db.get(StoredFile, first["id"]) is None

    res = await client.delete(f"{API}/visitors/{visitor_id}/id-proof", headers=clerk)
    assert res.status_code == 200
    assert res.json()["id_proof_file"] is None
    missing = await client.get(f"{API}/visitors/{visitor_id}/id-proof", headers=clerk)
    assert missing.status_code == 404


# --- Phone calls ------------------------------------------------------------------------------


async def test_phone_calls(
    client: httpx.AsyncClient, headers_for: Headers, superadmin_headers: dict[str, str]
) -> None:
    headers = await headers_for(*perms("phone_call_log"))
    res = await client.post(
        f"{API}/phone-calls",
        json={
            "call_type": "incoming",
            "name": "Caller",
            "phone": "555-0101",
            "call_date": (TODAY - timedelta(days=3)).isoformat(),
            "follow_up_date": (TODAY - timedelta(days=1)).isoformat(),
            "duration_minutes": 4,
            "description": "Asked about fees",
        },
        headers=headers,
    )
    assert res.status_code == 201, res.text
    call = res.json()
    other = await client.post(
        f"{API}/phone-calls",
        json={"call_type": "outgoing", "phone": "555-0102", "call_date": TODAY.isoformat()},
        headers=headers,
    )
    assert other.status_code == 201

    due = await client.get(f"{API}/phone-calls", params={"follow_up_due": "true"}, headers=headers)
    assert [c["id"] for c in due.json()["items"]] == [call["id"]]
    outgoing = await client.get(
        f"{API}/phone-calls", params={"call_type": "outgoing"}, headers=headers
    )
    assert [c["id"] for c in outgoing.json()["items"]] == [other.json()["id"]]

    bad = await client.patch(
        f"{API}/phone-calls/{call['id']}",
        json={"follow_up_date": (TODAY - timedelta(days=30)).isoformat()},
        headers=headers,
    )
    assert bad.status_code == 422
    invalid = await client.post(
        f"{API}/phone-calls",
        json={"call_type": "fax", "phone": "1", "call_date": TODAY.isoformat()},
        headers=headers,
    )
    assert invalid.status_code == 422

    res = await client.patch(
        f"{API}/phone-calls/{call['id']}", json={"follow_up_date": None}, headers=headers
    )
    assert res.json()["follow_up_date"] is None
    assert (
        await client.delete(f"{API}/phone-calls/{call['id']}", headers=headers)
    ).status_code == 204
    actions = await audit_actions(client, superadmin_headers, "front_office_phone_call", call["id"])
    assert actions.count("delete") == 1

    viewer = await headers_for("phone_call_log:view")
    denied = await client.post(
        f"{API}/phone-calls",
        json={"call_type": "incoming", "phone": "1234", "call_date": TODAY.isoformat()},
        headers=viewer,
    )
    assert denied.status_code == 403


# --- Postal -----------------------------------------------------------------------------------


async def test_postal_registers_are_isolated_by_kind(
    client: httpx.AsyncClient, headers_for: Headers
) -> None:
    dispatcher = await headers_for(*perms("postal_dispatch"))
    receiver = await headers_for(*perms("postal_receive"))

    missing_to = await client.post(
        f"{API}/postal/dispatch", json={"postal_date": TODAY.isoformat()}, headers=dispatcher
    )
    assert missing_to.status_code == 422
    assert missing_to.json()["error"]["details"][0]["loc"] == ["body", "to_title"]

    res = await client.post(
        f"{API}/postal/dispatch",
        json={
            "to_title": "District office",
            "reference_no": "D-1",
            "postal_date": TODAY.isoformat(),
        },
        headers=dispatcher,
    )
    assert res.status_code == 201, res.text
    dispatch = res.json()
    assert dispatch["kind"] == "dispatch"
    res = await client.post(
        f"{API}/postal/receive",
        json={"from_title": "Ministry", "postal_date": TODAY.isoformat()},
        headers=receiver,
    )
    assert res.status_code == 201, res.text
    receive = res.json()

    # A dispatch permission cannot reach the receive register at all...
    assert (await client.get(f"{API}/postal/receive", headers=dispatcher)).status_code == 403
    # ...and a receive id never resolves on the dispatch endpoints (legacy deleted it).
    super_dispatch = await headers_for(*perms("postal_dispatch"), *perms("postal_receive"))
    cross = await client.delete(f"{API}/postal/dispatch/{receive['id']}", headers=super_dispatch)
    assert cross.status_code == 404
    still = await client.get(f"{API}/postal/receive/{receive['id']}", headers=receiver)
    assert still.status_code == 200

    listing = await client.get(f"{API}/postal/dispatch", headers=dispatcher)
    assert [r["id"] for r in listing.json()["items"]] == [dispatch["id"]]

    cleared = await client.patch(
        f"{API}/postal/dispatch/{dispatch['id']}", json={"to_title": ""}, headers=dispatcher
    )
    assert cleared.status_code == 422  # the addressee cannot be cleared

    upload = await client.post(
        f"{API}/postal/receive/{receive['id']}/attachment",
        files={"file": ("letter.pdf", PDF, "application/pdf")},
        headers=receiver,
    )
    assert upload.status_code == 200, upload.text
    assert upload.json()["attachment"]["original_name"] == "letter.pdf"
    file = await client.get(f"{API}/postal/receive/{receive['id']}/attachment", headers=receiver)
    assert file.status_code == 200
    assert file.content == PDF
    wrong = await client.get(
        f"{API}/postal/dispatch/{receive['id']}/attachment", headers=super_dispatch
    )
    assert wrong.status_code == 404

    assert (
        await client.delete(f"{API}/postal/receive/{receive['id']}", headers=receiver)
    ).status_code == 204


# --- Complaints -------------------------------------------------------------------------------


async def test_complaints_resolution_and_attachment(
    client: httpx.AsyncClient,
    headers_for: Headers,
    superadmin_headers: dict[str, str],
    fo: FrontOfficeFactory,
    factory: Factory,
) -> None:
    headers = await headers_for(*perms("complaint"))
    ctype = await fo.complaint_type("Transport")
    staff = await factory.staff(first_name="Ravi")
    payload: dict[str, Any] = {
        "complaint_type_id": ctype.id,
        "complainant_name": "<img src=x onerror=alert(1)>",
        "complaint_date": (TODAY - timedelta(days=2)).isoformat(),
        "description": "<b>Bus late</b>",
        "assigned_staff_id": staff.id,
    }
    res = await client.post(f"{API}/complaints", json=payload, headers=headers)
    assert res.status_code == 201, res.text
    complaint = res.json()
    assert complaint["status"] == "open"
    assert complaint["resolved_on"] is None
    assert complaint["complainant_name"] == payload["complainant_name"]  # verbatim, UI escapes
    assert complaint["complaint_type"]["name"] == "Transport"

    res = await client.patch(
        f"{API}/complaints/{complaint['id']}",
        json={"status": "resolved", "action_taken": "Spoke to the driver"},
        headers=headers,
    )
    assert res.status_code == 200, res.text
    assert res.json()["resolved_on"] == TODAY.isoformat()
    too_early = await client.patch(
        f"{API}/complaints/{complaint['id']}",
        json={"resolved_on": (TODAY - timedelta(days=10)).isoformat()},
        headers=headers,
    )
    assert too_early.status_code == 422
    reopened = await client.patch(
        f"{API}/complaints/{complaint['id']}", json={"status": "in_progress"}, headers=headers
    )
    assert reopened.json()["resolved_on"] is None

    filtered = await client.get(
        f"{API}/complaints", params={"status": "in_progress"}, headers=headers
    )
    assert [c["id"] for c in filtered.json()["items"]] == [complaint["id"]]

    res = await client.post(
        f"{API}/complaints/{complaint['id']}/attachment",
        files={"file": ("photo.png", PNG, "image/png")},
        headers=headers,
    )
    assert res.status_code == 200
    file_id = res.json()["attachment"]["id"]
    res = await client.delete(f"{API}/complaints/{complaint['id']}", headers=headers)
    assert res.status_code == 204
    # The attachment is removed with the complaint (legacy left it behind).
    files = await client.get(f"/api/v1/files/{file_id}", headers=superadmin_headers)
    assert files.status_code == 404

    viewer = await headers_for("complaint:view")
    denied = await client.post(f"{API}/complaints", json=payload, headers=viewer)
    assert denied.status_code == 403
    invalid = await client.post(
        f"{API}/complaints", json={**payload, "email": "nope"}, headers=headers
    )
    assert invalid.status_code == 422
    assert code(invalid) == "validation_error"


async def test_public_complaint_helper(db: AsyncSession) -> None:
    from app.modules.front_office.models import FrontOfficeComplaint
    from app.modules.front_office.service import record_public_complaint

    complaint_id = await record_public_complaint(
        db, complainant_name="  Web user ", description="<script>x</script>", email="a@b.co"
    )
    row = await db.get(FrontOfficeComplaint, complaint_id)
    assert row is not None
    assert row.complainant_name == "Web user"
    assert row.description == "<script>x</script>"
