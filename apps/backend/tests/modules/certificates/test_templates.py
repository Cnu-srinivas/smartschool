"""Certificate templates: CRUD, placeholder validation, sanitising, images, previews."""

from __future__ import annotations

import httpx

from tests.core.test_storage import PNG_BYTES
from tests.modules.certificates.conftest import API, BODY, create_template

URL = f"{API}/certificate-templates"


async def test_create_sanitises_and_audits(
    client: httpx.AsyncClient, headers_for, superadmin_headers
):
    headers = await headers_for("student_certificate:view", "student_certificate:add")
    tpl = await create_template(
        client,
        headers,
        name="Bonafide",
        serial_prefix="bon",
        body_html=BODY + '<script>alert(1)</script><p onclick="x()">Signed</p>',
    )
    assert tpl["serial_prefix"] == "BON"
    assert "<script>" not in tpl["body_html"]
    assert "onclick" not in tpl["body_html"]
    assert "{{ student.full_name }}" in tpl["body_html"]
    assert tpl["issued_count"] == 0

    logs = await client.get(
        f"{API}/audit-logs",
        headers=superadmin_headers,
        params={"entity_type": "certificate_template", "entity_id": str(tpl["id"])},
    )
    assert [e["action"] for e in logs.json()["items"]] == ["create"]

    listed = await client.get(URL, headers=headers, params={"q": "bonaf"})
    assert [t["id"] for t in listed.json()["items"]] == [tpl["id"]]
    got = await client.get(f"{URL}/{tpl['id']}", headers=headers)
    assert got.json()["name"] == "Bonafide"


async def test_permissions(client: httpx.AsyncClient, headers_for):
    nobody = await headers_for()
    assert (await client.get(URL, headers=nobody)).status_code == 403
    viewer = await headers_for("student_certificate:view")
    response = await client.post(
        URL, json={"name": "X", "serial_prefix": "X", "body_html": "<p>x</p>"}, headers=viewer
    )
    assert response.status_code == 403
    assert response.json()["error"]["code"] == "permission_denied"
    # The generate page may list templates without the design permission.
    generator = await headers_for("generate_certificate:view")
    assert (await client.get(URL, headers=generator)).status_code == 200
    assert (
        await client.get(f"{API}/certificates/placeholders", headers=generator)
    ).status_code == 403


async def test_placeholder_validation(client: httpx.AsyncClient, headers_for):
    headers = await headers_for("student_certificate:add")
    cases = [
        ("<p>{{ student.password }}</p>", "unknown_placeholders"),
        ("<p>{{ user.password_hash }}</p>", "unsupported_template_syntax"),
        ("<p>{{ student.full_name.__class__ }}</p>", "unsupported_template_syntax"),
        ("<p>{% for x in y %}{{ x }}{% endfor %}</p>", "unsupported_template_syntax"),
        ("<p>{{ student.full_name | attr('x') }}</p>", "unsupported_template_syntax"),
        ("<p>{{ student.full_name </p>", "template_syntax_error"),
    ]
    for body, code in cases:
        response = await client.post(
            URL, json={"name": "Bad", "serial_prefix": "BAD", "body_html": body}, headers=headers
        )
        assert response.status_code == 422, body
        assert response.json()["error"]["code"] == code, body
        assert response.json()["error"]["details"]["field"] == "body_html"
    bad_prefix = await client.post(
        URL, json={"name": "Bad", "serial_prefix": "B-1", "body_html": "<p>x</p>"}, headers=headers
    )
    assert bad_prefix.status_code == 422
    assert bad_prefix.json()["error"]["code"] == "validation_error"
    empty = await client.post(
        URL,
        json={"name": "Bad", "serial_prefix": "B", "body_html": "<script>x</script>"},
        headers=headers,
    )
    assert empty.status_code == 422


async def test_unique_name_and_prefix(client: httpx.AsyncClient, headers_for):
    headers = await headers_for(
        "student_certificate:view", "student_certificate:add", "student_certificate:delete"
    )
    tpl = await create_template(client, headers, name="Character", serial_prefix="CHR")
    same_name = await client.post(
        URL,
        json={"name": "character", "serial_prefix": "OTHER", "body_html": "<p>x</p>"},
        headers=headers,
    )
    assert same_name.status_code == 409
    assert same_name.json()["error"]["code"] == "name_taken"
    same_prefix = await client.post(
        URL,
        json={"name": "Other", "serial_prefix": "chr", "body_html": "<p>x</p>"},
        headers=headers,
    )
    assert same_prefix.status_code == 409
    assert same_prefix.json()["error"]["code"] == "serial_prefix_taken"
    # A deleted template keeps its prefix reserved (old serial numbers stay unambiguous).
    assert (await client.delete(f"{URL}/{tpl['id']}", headers=headers)).status_code == 204
    again = await client.post(
        URL,
        json={"name": "Character", "serial_prefix": "CHR", "body_html": "<p>x</p>"},
        headers=headers,
    )
    assert again.status_code == 409
    assert again.json()["error"]["code"] == "serial_prefix_taken"
    assert (await client.get(f"{URL}/{tpl['id']}", headers=headers)).status_code == 404


async def test_update(client: httpx.AsyncClient, headers_for):
    headers = await headers_for("student_certificate:add", "student_certificate:edit")
    tpl = await create_template(client, headers, name="Sports", serial_prefix="SPT")
    response = await client.patch(
        f"{URL}/{tpl['id']}",
        json={
            "orientation": "portrait",
            "page_size": "a5",
            "serial_prefix": "SPO",
            "is_active": False,
        },
        headers=headers,
    )
    assert response.status_code == 200
    body = response.json()
    assert (body["orientation"], body["page_size"], body["serial_prefix"]) == (
        "portrait",
        "a5",
        "SPO",
    )
    assert body["is_active"] is False
    bad = await client.patch(
        f"{URL}/{tpl['id']}", json={"footer_html": "{{ secret }}"}, headers=headers
    )
    assert bad.status_code == 422
    null_name = await client.patch(f"{URL}/{tpl['id']}", json={"name": None}, headers=headers)
    assert null_name.status_code == 422
    viewer = await headers_for("student_certificate:view")
    denied = await client.patch(f"{URL}/{tpl['id']}", json={"name": "x"}, headers=viewer)
    assert denied.status_code == 403
    missing = await client.patch(f"{URL}/999999", json={"name": "x"}, headers=headers)
    assert missing.status_code == 404


async def test_placeholders_and_live_preview(client: httpx.AsyncClient, headers_for):
    headers = await headers_for("student_certificate:view")
    placeholders = (await client.get(f"{API}/certificates/placeholders", headers=headers)).json()
    keys = {p["key"] for p in placeholders}
    assert {"student.full_name", "school.name", "certificate.serial_no", "today"} <= keys
    assert not any("password" in k for k in keys)

    response = await client.post(
        f"{URL}/preview",
        json={
            "body_html": "<p>Dear {{ student.first_name|upper }} <img src=x onerror=alert(1)></p>",
            "header_html": "<h1>{{ school.name }}</h1>",
        },
        headers=headers,
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["body_html"] == '<p>Dear ANN <img src="x"></p>'
    assert "<h1>" in body["header_html"]
    assert "Dear ANN" in body["document"]
    assert "onerror" not in body["document"]
    bad = await client.post(f"{URL}/preview", json={"body_html": "{{ x }}"}, headers=headers)
    assert bad.status_code == 422
    assert bad.json()["error"]["code"] == "unknown_placeholders"
    denied = await client.post(f"{URL}/preview", json={}, headers=await headers_for())
    assert denied.status_code == 403


async def test_images(client: httpx.AsyncClient, headers_for, pdf_html):
    headers = await headers_for(
        "student_certificate:view", "student_certificate:add", "student_certificate:edit"
    )
    tpl = await create_template(client, headers, serial_prefix="IMG")
    response = await client.put(
        f"{URL}/{tpl['id']}/images/background",
        files={"file": ("bg.png", PNG_BYTES, "image/png")},
        headers=headers,
    )
    assert response.status_code == 200, response.text
    assert response.json()["background_file_id"] is not None
    assert response.json()["background_url"].startswith("http://testserver/api/v1/files/signed/")
    invalid = await client.put(
        f"{URL}/{tpl['id']}/images/signature",
        files={"file": ("sig.png", b"<svg onload=alert(1)>", "image/png")},
        headers=headers,
    )
    assert invalid.status_code == 422
    unknown_slot = await client.put(
        f"{URL}/{tpl['id']}/images/logo",
        files={"file": ("x.png", PNG_BYTES, "image/png")},
        headers=headers,
    )
    assert unknown_slot.status_code == 422

    pdf = await client.get(f"{URL}/{tpl['id']}/preview.pdf", headers=headers)
    assert pdf.status_code == 200
    assert pdf.headers["content-type"] == "application/pdf"
    assert "attachment" in pdf.headers["content-disposition"]
    assert "data:image/png;base64," in pdf_html[-1]
    assert "IMG-PREVIEW" in pdf_html[-1]

    removed = await client.delete(f"{URL}/{tpl['id']}/images/background", headers=headers)
    assert removed.json()["background_file_id"] is None
    viewer = await headers_for("student_certificate:view")
    denied = await client.delete(f"{URL}/{tpl['id']}/images/background", headers=viewer)
    assert denied.status_code == 403


async def test_preview_pdf_unavailable(client: httpx.AsyncClient, headers_for, broken_pdf):
    headers = await headers_for("student_certificate:view", "student_certificate:add")
    tpl = await create_template(client, headers, serial_prefix="NOPDF")
    response = await client.get(f"{URL}/{tpl['id']}/preview.pdf", headers=headers)
    assert response.status_code == 503
    assert response.json()["error"]["code"] == "pdf_unavailable"
