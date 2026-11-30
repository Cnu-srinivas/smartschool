"""Print header/footer endpoints and the public ``get_print_template`` helper."""

from __future__ import annotations

import base64
from collections.abc import Callable
from pathlib import Path
from typing import Any

from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.pdf import render_html
from app.core.storage import LocalStorage
from app.modules.system_config.print_templates import clean_print_html, get_print_template
from tests.modules.system_config.conftest import API

PNG = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNkYPhfDwAChwGA60e6kgAAAABJRU5ErkJggg=="
)


def test_clean_print_html_strips_scripts_styles_and_images() -> None:
    dirty = (
        '<p onclick="x()">Hi <b>there</b></p><script>alert(1)</script>'
        '<img src="http://169.254.169.254/latest"><style>p{}</style><a href="javascript:x">l</a>'
    )
    cleaned = clean_print_html(dirty)
    assert cleaned == "<p>Hi <b>there</b></p><a>l</a>"


async def test_list_has_every_kind(client: AsyncClient, superadmin_headers: dict[str, str]) -> None:
    response = await client.get(f"{API}/print-templates", headers=superadmin_headers)
    assert response.status_code == 200
    kinds = [t["kind"] for t in response.json()]
    assert kinds == [
        "fee_receipt",
        "payslip",
        "marksheet",
        "admit_card",
        "certificate",
        "general",
    ]
    assert all(not t["is_configured"] for t in response.json())


async def test_permissions(client: AsyncClient, headers_for: Callable[..., Any]) -> None:
    nobody = await headers_for()
    assert (await client.get(f"{API}/print-templates", headers=nobody)).status_code == 403
    viewer = await headers_for("print_header_footer:view")
    assert (await client.get(f"{API}/print-templates/payslip", headers=viewer)).status_code == 200
    response = await client.put(
        f"{API}/print-templates/payslip", headers=viewer, json={"header_html": "<p>x</p>"}
    )
    assert response.status_code == 403
    upload = await client.post(
        f"{API}/print-templates/payslip/header-image",
        headers=viewer,
        files={"file": ("h.png", PNG, "image/png")},
    )
    assert upload.status_code == 403


async def test_update_sanitises_and_audits(
    client: AsyncClient, headers_for: Callable[..., Any], superadmin_headers: dict[str, str]
) -> None:
    editor = await headers_for("print_header_footer:view", "print_header_footer:edit")
    response = await client.put(
        f"{API}/print-templates/fee_receipt",
        headers=editor,
        json={
            "header_html": "<h2>Green Valley</h2><script>x</script>",
            "footer_html": "<p>Thank you</p><iframe src='x'></iframe>",
        },
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["header_html"] == "<h2>Green Valley</h2>"
    assert body["footer_html"] == "<p>Thank you</p>"
    assert body["is_configured"] is True
    logs = await client.get(
        f"{API}/audit-logs", headers=superadmin_headers, params={"entity_type": "print_template"}
    )
    assert logs.json()["total"] == 1


async def test_unknown_kind_and_validation(
    client: AsyncClient, superadmin_headers: dict[str, str]
) -> None:
    missing = await client.get(f"{API}/print-templates/poster", headers=superadmin_headers)
    assert missing.status_code == 404
    too_long = await client.put(
        f"{API}/print-templates/general",
        headers=superadmin_headers,
        json={"header_html": "x" * 20001},
    )
    assert too_long.status_code == 422
    bad_image = await client.put(
        f"{API}/print-templates/general",
        headers=superadmin_headers,
        json={"header_image_file_id": 999999},
    )
    assert bad_image.status_code == 422
    assert bad_image.json()["error"]["details"]["field"] == "header_image_file_id"


async def test_header_image_upload_and_pdf_context(
    client: AsyncClient,
    superadmin_headers: dict[str, str],
    db: AsyncSession,
    storage_dir: Path,
) -> None:
    upload = await client.post(
        f"{API}/print-templates/payslip/header-image",
        headers=superadmin_headers,
        files={"file": ("header.png", PNG, "image/png")},
    )
    assert upload.status_code == 200, upload.text
    body = upload.json()
    assert body["header_image_file_id"] is not None
    assert body["header_image_url"].startswith("http")
    rejected = await client.post(
        f"{API}/print-templates/payslip/header-image",
        headers=superadmin_headers,
        files={"file": ("x.svg", b"<svg/>", "image/svg+xml")},
    )
    assert rejected.status_code == 422
    assert rejected.json()["error"]["code"] == "file_rejected"

    await client.put(
        f"{API}/print-templates/payslip",
        headers=superadmin_headers,
        json={
            "header_html": "<p>Payslip header</p>",
            "footer_html": "<p>Signature</p>",
            "header_image_file_id": body["header_image_file_id"],
        },
    )
    context = await get_print_template(db, "payslip", LocalStorage(storage_dir))
    assert context.header_image is not None
    assert context.header_image.startswith("data:image/png;base64,")
    html = render_html(
        "system_config/print_header.html", {"print_template": context}
    ) + render_html("system_config/print_footer.html", {"print_template": context})
    assert "<p>Payslip header</p>" in html
    assert "<p>Signature</p>" in html
    assert "data:image/png;base64," in html


async def test_get_print_template_falls_back_to_general(
    client: AsyncClient, superadmin_headers: dict[str, str], db: AsyncSession
) -> None:
    empty = await get_print_template(db, "marksheet")
    assert not empty.has_header
    assert not empty.has_footer
    assert render_html("system_config/print_header.html", {"print_template": empty}).strip() == ""
    assert render_html("system_config/print_header.html", {}).strip() == ""

    await client.put(
        f"{API}/print-templates/general",
        headers=superadmin_headers,
        json={"header_html": "<p>General</p>", "footer_html": ""},
    )
    fallback = await get_print_template(db, "marksheet")
    assert fallback.header_html == "<p>General</p>"
    assert fallback.kind.value == "marksheet"
