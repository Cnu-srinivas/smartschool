"""Issuing certificates: gap-free serials, register, revoke, re-print and verification."""

from __future__ import annotations

from datetime import date

import httpx
import pytest
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import pdf
from app.modules.certificates.models import CertificateIssue, CertificateSerialCounter
from app.modules.settings.models import SchoolSettings
from tests.factories import Factory
from tests.modules.certificates.conftest import API, create_template, enrolled

GENERATE = f"{API}/certificates/generate"
ISSUED = f"{API}/certificates/issued"
PERMS = (
    "student_certificate:view",
    "student_certificate:add",
    "student_certificate:edit",
    "generate_certificate:view",
)


async def _issues(db: AsyncSession) -> int:
    return int((await db.execute(select(func.count()).select_from(CertificateIssue))).scalar_one())


async def test_generate_records_gap_free_serials(
    client: httpx.AsyncClient,
    headers_for,
    factory: Factory,
    pdf_html: list[str],
    superadmin_headers,
):
    headers = await headers_for(*PERMS)
    tpl = await create_template(client, headers, serial_prefix="TC")
    cs = await factory.class_section("Class 9", "B")
    ann = await enrolled(
        factory, cs, roll_no="3", first_name="Ann", last_name="<b>Lee</b>"
    )  # markup in data must be escaped
    bob = await enrolled(factory, cs, roll_no="4", first_name="Bob")
    response = await client.post(
        GENERATE,
        json={"template_id": tpl["id"], "student_ids": [ann.id, bob.id], "issued_on": "2026-06-01"},
        headers=headers,
    )
    assert response.status_code == 200, response.text
    assert response.headers["content-type"] == "application/pdf"
    assert (
        response.headers["content-disposition"]
        == 'attachment; filename="certificates-TC-2026-00001_TC-2026-00002.pdf"'
    )
    html = pdf_html[-1]
    assert html.count('class="page"') == 2
    assert "Ann &lt;b&gt;Lee&lt;/b&gt;" in html
    assert "<b>Lee</b>" not in html
    assert "TC-2026-00001" in html
    assert "TC-2026-00002" in html
    assert cs.label in html

    again = await client.post(
        GENERATE,
        json={"template_id": tpl["id"], "student_ids": [ann.id], "issued_on": "2026-08-01"},
        headers=headers,
    )
    assert again.status_code == 200
    other_year = await client.post(
        GENERATE,
        json={"template_id": tpl["id"], "student_ids": [bob.id], "issued_on": "2027-01-10"},
        headers=headers,
    )
    assert other_year.status_code == 200

    listed = await client.get(ISSUED, headers=headers, params={"template_id": tpl["id"]})
    serials = sorted(i["serial_no"] for i in listed.json()["items"])
    assert serials == ["TC-2026-00001", "TC-2026-00002", "TC-2026-00003", "TC-2027-00001"]
    first = next(i for i in listed.json()["items"] if i["serial_no"] == "TC-2026-00001")
    assert first["student_name"] == "Ann <b>Lee</b>"
    assert first["class_section"] == cs.label
    assert len(first["verification_code"]) == 8

    template = await client.get(f"{API}/certificate-templates/{tpl['id']}", headers=headers)
    assert template.json()["issued_count"] == 4
    locked = await client.patch(
        f"{API}/certificate-templates/{tpl['id']}", json={"serial_prefix": "TX"}, headers=headers
    )
    assert locked.status_code == 409
    assert locked.json()["error"]["code"] == "serial_prefix_locked"
    in_use = await client.delete(
        f"{API}/certificate-templates/{tpl['id']}", headers=superadmin_headers
    )
    assert in_use.status_code == 409
    assert in_use.json()["error"]["code"] == "in_use"

    logs = await client.get(
        f"{API}/audit-logs",
        headers=superadmin_headers,
        params={"entity_type": "certificate_template", "entity_id": str(tpl["id"])},
    )
    assert "issue" in [e["action"] for e in logs.json()["items"]]


async def test_pdf_failure_does_not_consume_numbers(
    client: httpx.AsyncClient,
    headers_for,
    factory: Factory,
    db: AsyncSession,
    monkeypatch: pytest.MonkeyPatch,
):
    headers = await headers_for(*PERMS)
    tpl = await create_template(client, headers, serial_prefix="GAP")
    student = await enrolled(factory)
    await db.commit()  # the failed request rolls its own session back; keep the fixtures

    def broken(html: str) -> bytes:
        raise OSError("no pango")

    monkeypatch.setattr(pdf, "_html_to_pdf", broken)
    body = {"template_id": tpl["id"], "student_ids": [student.id], "issued_on": "2026-03-03"}
    failed = await client.post(GENERATE, json=body, headers=headers)
    assert failed.status_code == 503
    assert failed.json()["error"]["code"] == "pdf_unavailable"
    assert await _issues(db) == 0
    counter = (
        await db.execute(
            select(CertificateSerialCounter.last_number).where(
                CertificateSerialCounter.template_id == tpl["id"]
            )
        )
    ).scalar_one_or_none()
    assert counter in (None, 0)

    monkeypatch.setattr(pdf, "_html_to_pdf", lambda html: b"%PDF-1.7 ok")
    ok = await client.post(GENERATE, json=body, headers=headers)
    assert ok.status_code == 200
    issued = await client.get(ISSUED, headers=headers, params={"template_id": tpl["id"]})
    assert [i["serial_no"] for i in issued.json()["items"]] == ["GAP-2026-00001"]


async def test_generate_validation_and_permissions(
    client: httpx.AsyncClient, headers_for, factory: Factory, pdf_html
):
    headers = await headers_for(*PERMS)
    tpl = await create_template(client, headers, serial_prefix="VAL")
    student = await enrolled(factory)
    designer = await headers_for("student_certificate:view", "student_certificate:add")
    denied = await client.post(
        GENERATE, json={"template_id": tpl["id"], "student_ids": [student.id]}, headers=designer
    )
    assert denied.status_code == 403
    empty = await client.post(
        GENERATE, json={"template_id": tpl["id"], "student_ids": []}, headers=headers
    )
    assert empty.status_code == 422
    unknown = await client.post(
        GENERATE,
        json={"template_id": tpl["id"], "student_ids": [student.id, 987654]},
        headers=headers,
    )
    assert unknown.status_code == 422
    assert unknown.json()["error"]["details"]["ids"] == [987654]
    missing = await client.post(
        GENERATE, json={"template_id": 999999, "student_ids": [student.id]}, headers=headers
    )
    assert missing.status_code == 404
    await client.patch(
        f"{API}/certificate-templates/{tpl['id']}", json={"is_active": False}, headers=headers
    )
    inactive = await client.post(
        GENERATE, json={"template_id": tpl["id"], "student_ids": [student.id]}, headers=headers
    )
    assert inactive.status_code == 422
    assert inactive.json()["error"]["code"] == "template_inactive"


async def test_register_revoke_reprint_and_staff_verify(
    client: httpx.AsyncClient, headers_for, factory: Factory, pdf_html: list[str]
):
    headers = await headers_for(*PERMS)
    tpl = await create_template(client, headers, serial_prefix="REG")
    student = await enrolled(factory, first_name="Cara")
    await client.post(
        GENERATE,
        json={"template_id": tpl["id"], "student_ids": [student.id], "issued_on": "2026-02-02"},
        headers=headers,
    )
    page = (await client.get(ISSUED, headers=headers, params={"q": "REG-2026"})).json()
    assert page["total"] == 1
    issue = page["items"][0]
    by_student = await client.get(ISSUED, headers=headers, params={"student_id": student.id})
    assert by_student.json()["total"] == 1

    found = await client.get(
        f"{API}/certificates/verify", headers=headers, params={"serial_no": "reg-2026-00001"}
    )
    assert found.status_code == 200
    assert found.json()["id"] == issue["id"]
    nothing = await client.get(
        f"{API}/certificates/verify", headers=headers, params={"serial_no": "REG-2026-00099"}
    )
    assert nothing.status_code == 404

    viewer = await headers_for("student_certificate:view")
    no_revoke = await client.post(
        f"{ISSUED}/{issue['id']}/revoke", json={"reason": "Issued in error"}, headers=viewer
    )
    assert no_revoke.status_code == 403
    blank = await client.post(
        f"{ISSUED}/{issue['id']}/revoke", json={"reason": ""}, headers=headers
    )
    assert blank.status_code == 422
    revoked = await client.post(
        f"{ISSUED}/{issue['id']}/revoke", json={"reason": "Issued in error"}, headers=headers
    )
    assert revoked.status_code == 200
    assert revoked.json()["status"] == "revoked"
    twice = await client.post(
        f"{ISSUED}/{issue['id']}/revoke", json={"reason": "again"}, headers=headers
    )
    assert twice.status_code == 409
    assert (await client.get(ISSUED, headers=headers, params={"status": "revoked"})).json()[
        "total"
    ] >= 1

    # Re-print uses the stored rendering even after the template text changes.
    await client.patch(
        f"{API}/certificate-templates/{tpl['id']}",
        json={"body_html": "<p>Changed {{ student.first_name }}</p>"},
        headers=headers,
    )
    reprint = await client.get(f"{ISSUED}/{issue['id']}/pdf", headers=viewer)
    assert reprint.status_code == 200
    assert 'filename="certificate-REG-2026-00001.pdf"' in reprint.headers["content-disposition"]
    assert "This is to certify that" in pdf_html[-1]
    assert "REVOKED" in pdf_html[-1]
    assert (await client.get(f"{ISSUED}/{issue['id']}", headers=viewer)).status_code == 200
    assert (await client.get(f"{ISSUED}/999999", headers=viewer)).status_code == 404
    assert (await client.get(ISSUED, headers=await headers_for())).status_code == 403


async def test_public_verification(
    client: httpx.AsyncClient, headers_for, factory: Factory, db: AsyncSession, pdf_html
):
    headers = await headers_for(*PERMS)
    tpl = await create_template(client, headers, serial_prefix="PUB")
    student = await enrolled(factory, first_name="Dina", email="dina@example.com")
    await client.post(
        GENERATE, json={"template_id": tpl["id"], "student_ids": [student.id]}, headers=headers
    )
    issue = (await client.get(ISSUED, headers=headers)).json()["items"][0]
    url = f"{API}/public/certificates/verify"
    ok = await client.post(
        url, json={"serial_no": issue["serial_no"], "code": issue["verification_code"].lower()}
    )
    assert ok.status_code == 200, ok.text
    body = ok.json()
    assert body["student_name"].startswith("Dina")
    assert body["status"] == "issued"
    assert body["issued_on"] == date.fromisoformat(issue["issued_on"]).isoformat()
    assert set(body) == {
        "serial_no",
        "status",
        "certificate_name",
        "student_name",
        "issued_on",
        "revoked_on",
        "school_name",
    }
    wrong = await client.post(url, json={"serial_no": issue["serial_no"], "code": "ZZZZZZZZ"})
    assert wrong.status_code == 404
    unknown = await client.post(url, json={"serial_no": "PUB-1999-00001", "code": "ZZZZZZZZ"})
    assert unknown.status_code == 404
    assert unknown.json()["error"] == wrong.json()["error"]
    invalid = await client.post(url, json={"serial_no": "", "code": "1"})
    assert invalid.status_code == 422

    settings = (await db.execute(select(SchoolSettings))).scalar_one()
    settings.modules = {**(settings.modules or {}), "certificate": False}
    await db.flush()
    disabled = await client.post(
        url, json={"serial_no": issue["serial_no"], "code": issue["verification_code"]}
    )
    assert disabled.status_code == 404


async def test_public_verification_is_rate_limited(client: httpx.AsyncClient):
    url = f"{API}/public/certificates/verify"
    statuses = [
        (await client.post(url, json={"serial_no": "X-1", "code": "ABCDEFGH"})).status_code
        for _ in range(31)
    ]
    assert statuses[:30] == [404] * 30
    assert statuses[30] == 429


async def test_student_options(client: httpx.AsyncClient, headers_for, factory: Factory):
    cs = await factory.class_section("Class 3", "C")
    a = await enrolled(factory, cs, roll_no="1", first_name="Eve")
    await enrolled(factory, first_name="Elsewhere")
    headers = await headers_for("generate_id_card:view")
    page = await client.get(
        f"{API}/certificates/student-options",
        headers=headers,
        params={"class_section_id": cs.id, "sort": "roll_no"},
    )
    assert page.status_code == 200
    assert [s["id"] for s in page.json()["items"]] == [a.id]
    assert page.json()["items"][0]["class_section_label"] == cs.label
    bad_sort = await client.get(
        f"{API}/certificates/student-options", headers=headers, params={"sort": "password"}
    )
    assert bad_sort.status_code == 422
    denied = await client.get(
        f"{API}/certificates/student-options", headers=await headers_for("student_certificate:view")
    )
    assert denied.status_code == 403
