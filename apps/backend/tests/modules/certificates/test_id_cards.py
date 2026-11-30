"""Student and staff ID card templates and PDF sheets."""

from __future__ import annotations

from typing import Any

import httpx

from app.modules.core_staff.models import Department, Designation
from tests.core.test_storage import PNG_BYTES
from tests.factories import Factory
from tests.modules.certificates.conftest import API, enrolled

STUDENT_T = f"{API}/id-cards/student-templates"
STAFF_T = f"{API}/id-cards/staff-templates"
STUDENT_PERMS = (
    "student_id_card:view",
    "student_id_card:add",
    "student_id_card:edit",
    "student_id_card:delete",
    "generate_id_card:view",
)
STAFF_PERMS = (
    "staff_id_card:view",
    "staff_id_card:add",
    "staff_id_card:edit",
    "staff_id_card:delete",
    "generate_staff_id_card:view",
)


async def _create(
    client: httpx.AsyncClient, url: str, headers: dict[str, str], **body: Any
) -> dict[str, Any]:
    payload = {"name": "Default card", "title": "Identity card", **body}
    response = await client.post(url, json=payload, headers=headers)
    assert response.status_code == 201, response.text
    return response.json()


async def test_student_template_crud(client: httpx.AsyncClient, headers_for, superadmin_headers):
    headers = await headers_for(*STUDENT_PERMS)
    fields = await client.get(f"{API}/id-cards/fields", headers=headers)
    assert fields.status_code == 200
    assert "admission_no" in {f["key"] for f in fields.json()["student"]}
    assert "employee_id" in {f["key"] for f in fields.json()["staff"]}

    tpl = await _create(client, STUDENT_T, headers, header_color="#ff0000")
    assert tpl["kind"] == "student"
    assert tpl["header_color"] == "#FF0000"
    assert tpl["fields"] == ["admission_no", "class_section", "father_name", "guardian_phone"]

    updated = await client.patch(
        f"{STUDENT_T}/{tpl['id']}",
        json={"fields": ["roll_no", "blood_group", "roll_no"], "layout": "vertical"},
        headers=headers,
    )
    assert updated.status_code == 200
    assert updated.json()["fields"] == ["roll_no", "blood_group"]
    assert updated.json()["layout"] == "vertical"

    duplicate = await client.post(
        STUDENT_T, json={"name": "default CARD", "title": "x"}, headers=headers
    )
    assert duplicate.status_code == 409
    # The same name is fine for the other kind.
    staff_headers = await headers_for(*STAFF_PERMS)
    await _create(client, STAFF_T, staff_headers)

    unknown = await client.post(
        STUDENT_T, json={"name": "X", "title": "x", "fields": ["password"]}, headers=headers
    )
    assert unknown.status_code == 422
    assert unknown.json()["error"]["code"] == "unknown_fields"
    staff_field = await client.patch(
        f"{STUDENT_T}/{tpl['id']}", json={"fields": ["employee_id"]}, headers=headers
    )
    assert staff_field.status_code == 422
    bad_color = await client.post(
        STUDENT_T, json={"name": "X", "title": "x", "header_color": "red;}"}, headers=headers
    )
    assert bad_color.status_code == 422

    listed = await client.get(STUDENT_T, headers=headers)
    assert [t["id"] for t in listed.json()["items"]] == [tpl["id"]]
    # A student template is not reachable through the staff path.
    assert (
        await client.get(f"{STAFF_T}/{tpl['id']}", headers=superadmin_headers)
    ).status_code == 404

    logs = await client.get(
        f"{API}/audit-logs",
        headers=superadmin_headers,
        params={"entity_type": "student_id_card_template", "entity_id": str(tpl["id"])},
    )
    assert {e["action"] for e in logs.json()["items"]} == {"create", "update"}

    assert (await client.delete(f"{STUDENT_T}/{tpl['id']}", headers=headers)).status_code == 204
    assert (await client.get(f"{STUDENT_T}/{tpl['id']}", headers=headers)).status_code == 404


async def test_permissions(client: httpx.AsyncClient, headers_for):
    student_only = await headers_for("student_id_card:view")
    assert (await client.get(STUDENT_T, headers=student_only)).status_code == 200
    assert (await client.get(STAFF_T, headers=student_only)).status_code == 403
    denied = await client.post(STUDENT_T, json={"name": "X", "title": "x"}, headers=student_only)
    assert denied.status_code == 403
    assert denied.json()["error"]["code"] == "permission_denied"
    nobody = await headers_for()
    assert (await client.get(f"{API}/id-cards/fields", headers=nobody)).status_code == 403
    assert (
        await client.get(f"{API}/id-cards/staff-options", headers=student_only)
    ).status_code == 403


async def test_generate_student_cards(
    client: httpx.AsyncClient,
    headers_for,
    factory: Factory,
    pdf_html: list[str],
    superadmin_headers,
):
    headers = await headers_for(*STUDENT_PERMS)
    tpl = await _create(
        client,
        STUDENT_T,
        headers,
        show_barcode=True,
        valid_until="2027-03-31",
        fields=["admission_no", "class_section", "guardian_phone"],
        signature_label="Principal",
    )
    image = await client.put(
        f"{STUDENT_T}/{tpl['id']}/images/signature",
        files={"file": ("sig.png", PNG_BYTES, "image/png")},
        headers=headers,
    )
    assert image.status_code == 200
    cs = await factory.class_section("Class 2", "A")
    students = [
        await enrolled(factory, cs, roll_no=str(i), first_name=f"Kid{i}") for i in range(11)
    ]
    evil = students[0]
    evil.first_name = "<i>Evil</i>"
    await factory.guardian(children=[evil], guardian_phone="+1 555 0123")
    response = await client.post(
        f"{API}/id-cards/students/generate",
        json={"template_id": tpl["id"], "student_ids": [s.id for s in students]},
        headers=headers,
    )
    assert response.status_code == 200, response.text
    assert response.headers["content-type"] == "application/pdf"
    html = pdf_html[-1]
    assert html.count('class="sheet horizontal"') == 2  # 10 cards per A4 + 1
    assert html.count('class="card"') == 11
    assert "&lt;i&gt;Evil&lt;/i&gt;" in html
    assert "<i>Evil</i>" not in html
    assert "+1 555 0123" in html
    assert "<svg" in html
    assert "Valid until 2027-03-31" in html
    assert "data:image/png;base64," in html
    assert cs.label in html

    logs = await client.get(
        f"{API}/audit-logs",
        headers=superadmin_headers,
        params={"entity_type": "student_id_card_template", "entity_id": str(tpl["id"])},
    )
    assert "generate" in [e["action"] for e in logs.json()["items"]]

    designer = await headers_for("student_id_card:view")
    denied = await client.post(
        f"{API}/id-cards/students/generate",
        json={"template_id": tpl["id"], "student_ids": [evil.id]},
        headers=designer,
    )
    assert denied.status_code == 403
    too_many = await client.post(
        f"{API}/id-cards/students/generate",
        json={"template_id": tpl["id"], "student_ids": list(range(1, 202))},
        headers=headers,
    )
    assert too_many.status_code == 422
    preview = await client.get(f"{STUDENT_T}/{tpl['id']}/preview.pdf", headers=designer)
    assert preview.status_code == 200
    assert "ADM00042" in pdf_html[-1]


async def test_generate_staff_cards(
    client: httpx.AsyncClient, headers_for, factory: Factory, pdf_html: list[str], db
):
    headers = await headers_for(*STAFF_PERMS)
    tpl = await _create(
        client, STAFF_T, headers, layout="vertical", fields=["employee_id", "designation"]
    )
    dept = Department(name="Science Dept X")
    desig = Designation(name="Senior Teacher X")
    db.add_all([dept, desig])
    await db.flush()
    maria = await factory.staff(
        first_name="Maria", department_id=dept.id, designation_id=desig.id, employee_id="EMP-77"
    )
    await factory.staff(first_name="Other")
    options = await client.get(
        f"{API}/id-cards/staff-options", headers=headers, params={"department_id": dept.id}
    )
    assert options.status_code == 200
    assert [o["id"] for o in options.json()["items"]] == [maria.id]
    assert options.json()["items"][0]["designation"] == "Senior Teacher X"

    response = await client.post(
        f"{API}/id-cards/staff/generate",
        json={"template_id": tpl["id"], "staff_ids": [maria.id]},
        headers=headers,
    )
    assert response.status_code == 200
    html = pdf_html[-1]
    assert 'class="sheet vertical"' in html
    assert "Senior Teacher X" in html
    assert "EMP-77" in html
    missing = await client.post(
        f"{API}/id-cards/staff/generate",
        json={"template_id": tpl["id"], "staff_ids": [maria.id, 99999]},
        headers=headers,
    )
    assert missing.status_code == 422
    await client.patch(f"{STAFF_T}/{tpl['id']}", json={"is_active": False}, headers=headers)
    inactive = await client.post(
        f"{API}/id-cards/staff/generate",
        json={"template_id": tpl["id"], "staff_ids": [maria.id]},
        headers=headers,
    )
    assert inactive.status_code == 422
    assert inactive.json()["error"]["code"] == "template_inactive"


async def test_card_pdf_unavailable(client: httpx.AsyncClient, headers_for, broken_pdf):
    headers = await headers_for(*STAFF_PERMS)
    tpl = await _create(client, STAFF_T, headers)
    response = await client.get(f"{STAFF_T}/{tpl['id']}/preview.pdf", headers=headers)
    assert response.status_code == 503
    assert response.json()["error"]["code"] == "pdf_unavailable"
