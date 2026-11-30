"""Online admission: public form/submit/status (rate limits, validation), admin review."""

from __future__ import annotations

import json
from typing import Any

import httpx

from app.modules.core_academics.models import ClassSection
from tests.core.test_storage import PDF_BYTES, PNG_BYTES
from tests.factories import Factory

API = "/api/v1"
PUBLIC = f"{API}/public/admissions"


async def _open(client: httpx.AsyncClient, headers: dict[str, str], **extra: Any) -> None:
    response = await client.put(
        f"{API}/admissions/settings", headers=headers, json={"is_open": True, **extra}
    )
    assert response.status_code == 200, response.text


def _application(cs: ClassSection, **overrides: Any) -> dict[str, Any]:
    body: dict[str, Any] = {
        "class_section_id": cs.id,
        "first_name": "Nia",
        "last_name": "Okafor",
        "gender": "female",
        "date_of_birth": "2016-03-04",
        "guardian_name": "Ada Okafor",
        "guardian_phone": "+2348000000",
        "guardian_email": "ada@example.com",
        "accept_terms": True,
    }
    body.update(overrides)
    return body


async def _submit(client: httpx.AsyncClient, body: dict[str, Any], files: list | None = None):
    return await client.post(PUBLIC, data={"data": json.dumps(body)}, files=files or [])


async def test_closed_by_default_and_form(
    client: httpx.AsyncClient, factory: Factory, superadmin_headers
):
    cs = await factory.class_section("OA1")
    form = await client.get(f"{PUBLIC}/form")
    assert form.status_code == 200
    assert form.json()["is_open"] is False
    closed = await _submit(client, _application(cs))
    assert closed.status_code == 409
    assert closed.json()["error"]["code"] == "admission_closed"

    await _open(client, superadmin_headers, class_section_ids=[cs.id], instructions="Bring docs")
    form = (await client.get(f"{PUBLIC}/form")).json()
    assert form["is_open"] is True
    assert form["class_sections"] == [{"id": cs.id, "name": cs.label}]
    assert form["fields"]["guardian_phone"] == "required"


async def test_submit_status_approve_flow(
    client: httpx.AsyncClient, factory: Factory, superadmin_headers, email_outbox
):
    cs = await factory.class_section("OA2")
    await _open(client, superadmin_headers)
    submitted = await _submit(
        client,
        _application(cs),
        files=[
            ("photo", ("nia.png", PNG_BYTES, "image/png")),
            ("documents", ("birth.pdf", PDF_BYTES, "application/pdf")),
        ],
    )
    assert submitted.status_code == 201, submitted.text
    reference = submitted.json()["reference_no"]
    assert len(reference) == 10
    assert any(reference in m.text_body for m in email_outbox)

    wrong_dob = await client.post(
        f"{PUBLIC}/status", json={"reference_no": reference, "date_of_birth": "2016-03-05"}
    )
    assert wrong_dob.status_code == 404
    unknown = await client.post(
        f"{PUBLIC}/status", json={"reference_no": "NOPE123456", "date_of_birth": "2016-03-04"}
    )
    assert unknown.json()["error"]["message"] == wrong_dob.json()["error"]["message"]
    status = await client.post(
        f"{PUBLIC}/status", json={"reference_no": reference.lower(), "date_of_birth": "2016-03-04"}
    )
    assert status.status_code == 200
    assert status.json()["status"] == "submitted"

    listed = await client.get(
        f"{API}/admissions", headers=superadmin_headers, params={"q": reference}
    )
    item = listed.json()["items"][0]
    detail = await client.get(f"{API}/admissions/{item['id']}", headers=superadmin_headers)
    assert detail.json()["documents"][0]["original_name"] == "birth.pdf"
    assert detail.json()["photo_url"]

    edited = await client.patch(
        f"{API}/admissions/{item['id']}", headers=superadmin_headers, json={"middle_name": "A"}
    )
    assert edited.json()["full_name"] == "Nia A Okafor"

    approved = await client.post(
        f"{API}/admissions/{item['id']}/approve",
        headers=superadmin_headers,
        json={"admission_no": "OA-0001", "roll_no": "4"},
    )
    assert approved.status_code == 200, approved.text
    result = approved.json()
    assert result["admission"]["status"] == "approved"
    assert {c["kind"] for c in result["credentials"]} == {"student", "parent"}
    student = (
        await client.get(f"{API}/students/{result['student_id']}", headers=superadmin_headers)
    ).json()
    assert student["admission_no"] == "OA-0001"
    assert student["enrollment"]["class_section_id"] == cs.id
    assert student["enrollment"]["roll_no"] == "4"
    assert student["guardian"]["guardian_name"] == "Ada Okafor"
    assert student["photo_file_id"] is not None
    docs = await client.get(
        f"{API}/students/{result['student_id']}/documents", headers=superadmin_headers
    )
    assert [d["original_name"] for d in docs.json()] == ["birth.pdf"]

    twice = await client.post(
        f"{API}/admissions/{item['id']}/approve", headers=superadmin_headers, json={}
    )
    assert twice.status_code == 409
    public = await client.post(
        f"{PUBLIC}/status", json={"reference_no": reference, "date_of_birth": "2016-03-04"}
    )
    assert public.json()["admission_no"] == "OA-0001"
    kept = await client.delete(f"{API}/admissions/{item['id']}", headers=superadmin_headers)
    assert kept.status_code == 409


async def test_submit_validation(client: httpx.AsyncClient, factory: Factory, superadmin_headers):
    cs = await factory.class_section("OA3")
    other = await factory.class_section("OA4")
    await _open(client, superadmin_headers, class_section_ids=[cs.id], max_documents=1)
    cases = [
        _application(cs, accept_terms=False),
        _application(cs, guardian_phone=None),
        _application(cs, gender="x"),
        _application(cs, date_of_birth="2999-01-01"),
        _application(other),
        _application(cs, email="bad"),
    ]
    for body in cases:
        response = await _submit(client, body)
        assert response.status_code == 422, (body, response.text)
        assert response.json()["error"]["code"] == "validation_error"
    not_json = await client.post(PUBLIC, data={"data": "{not json"})
    assert not_json.status_code == 422
    too_many = await _submit(
        client,
        _application(cs),
        files=[
            ("documents", ("a.pdf", PDF_BYTES, "application/pdf")),
            ("documents", ("b.pdf", PDF_BYTES, "application/pdf")),
        ],
    )
    assert too_many.status_code == 422
    bad_file = await _submit(
        client, _application(cs), files=[("documents", ("evil.pdf", b"<html>x", "application/pdf"))]
    )
    assert bad_file.status_code == 422
    # honeypot: looks accepted, nothing stored
    bot = await _submit(client, _application(cs, website="http://spam"))
    assert bot.status_code == 201
    listed = await client.get(f"{API}/admissions", headers=superadmin_headers)
    assert listed.json()["total"] == 0


async def test_rate_limits(client: httpx.AsyncClient, factory: Factory, superadmin_headers):
    cs = await factory.class_section("OA5")
    await _open(client, superadmin_headers)
    for _ in range(5):
        assert (await _submit(client, _application(cs))).status_code == 201
    limited = await _submit(client, _application(cs))
    assert limited.status_code == 429
    assert limited.json()["error"]["code"] == "rate_limited"
    for _ in range(20):
        await client.post(
            f"{PUBLIC}/status", json={"reference_no": "NOPE123456", "date_of_birth": "2016-03-04"}
        )
    status = await client.post(
        f"{PUBLIC}/status", json={"reference_no": "NOPE123456", "date_of_birth": "2016-03-04"}
    )
    assert status.status_code == 429


async def test_reject_and_delete(client: httpx.AsyncClient, factory: Factory, superadmin_headers):
    cs = await factory.class_section("OA6")
    await _open(client, superadmin_headers)
    reference = (await _submit(client, _application(cs))).json()["reference_no"]
    admission_id = (
        await client.get(f"{API}/admissions", headers=superadmin_headers, params={"q": reference})
    ).json()["items"][0]["id"]
    short = await client.post(
        f"{API}/admissions/{admission_id}/reject", headers=superadmin_headers, json={"reason": ""}
    )
    assert short.status_code == 422
    rejected = await client.post(
        f"{API}/admissions/{admission_id}/reject",
        headers=superadmin_headers,
        json={"reason": "Class is full"},
    )
    assert rejected.json()["status"] == "rejected"
    status = await client.post(
        f"{PUBLIC}/status", json={"reference_no": reference, "date_of_birth": "2016-03-04"}
    )
    assert status.json()["rejection_reason"] == "Class is full"
    no_approve = await client.post(
        f"{API}/admissions/{admission_id}/approve", headers=superadmin_headers, json={}
    )
    assert no_approve.status_code == 409
    by_status = await client.get(
        f"{API}/admissions", headers=superadmin_headers, params={"status": "rejected"}
    )
    assert by_status.json()["total"] == 1
    deleted = await client.delete(f"{API}/admissions/{admission_id}", headers=superadmin_headers)
    assert deleted.status_code == 204
    assert (
        await client.get(f"{API}/admissions/{admission_id}", headers=superadmin_headers)
    ).status_code == 404


async def test_approve_conflicts(client: httpx.AsyncClient, factory: Factory, superadmin_headers):
    cs = await factory.class_section("OA7")
    await factory.student(admission_no="TAKEN-9")
    await _open(client, superadmin_headers)
    reference = (await _submit(client, _application(cs))).json()["reference_no"]
    admission_id = (
        await client.get(f"{API}/admissions", headers=superadmin_headers, params={"q": reference})
    ).json()["items"][0]["id"]
    taken = await client.post(
        f"{API}/admissions/{admission_id}/approve",
        headers=superadmin_headers,
        json={"admission_no": "TAKEN-9"},
    )
    assert taken.status_code == 409
    # nothing half-created: still pending
    detail = await client.get(f"{API}/admissions/{admission_id}", headers=superadmin_headers)
    assert detail.json()["status"] == "submitted"


async def test_admin_permissions(client: httpx.AsyncClient, headers_for):
    nobody = await headers_for()
    assert (await client.get(f"{API}/admissions", headers=nobody)).status_code == 403
    viewer = await headers_for("online_admission:view")
    assert (await client.get(f"{API}/admissions", headers=viewer)).status_code == 200
    assert (await client.get(f"{API}/admissions/settings", headers=viewer)).status_code == 200
    denied = await client.put(f"{API}/admissions/settings", headers=viewer, json={"is_open": True})
    assert denied.status_code == 403
    assert (
        await client.post(f"{API}/admissions/1/reject", headers=viewer, json={"reason": "no no"})
    ).status_code == 403
    assert (await client.delete(f"{API}/admissions/1", headers=viewer)).status_code == 403


async def test_settings_validation(client: httpx.AsyncClient, superadmin_headers):
    unknown = await client.put(
        f"{API}/admissions/settings",
        headers=superadmin_headers,
        json={"fields": {"password": "required"}},
    )
    assert unknown.status_code == 422
    bad_mode = await client.put(
        f"{API}/admissions/settings",
        headers=superadmin_headers,
        json={"fields": {"email": "maybe"}},
    )
    assert bad_mode.status_code == 422
    ok = await client.put(
        f"{API}/admissions/settings",
        headers=superadmin_headers,
        json={"fields": {"email": "required", "photo": "hidden"}},
    )
    assert ok.json()["fields"]["email"] == "required"
    assert ok.json()["fields"]["photo"] == "hidden"
