"""Admit cards, portal uploads and leave documents."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any

import httpx
import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.pdf import render_html
from app.modules.exams import results_service
from app.modules.users.models import UserType
from tests.core.test_storage import PDF_BYTES, PNG_BYTES
from tests.factories import Factory, auth_headers
from tests.modules.exams.conftest import build as build_exam
from tests.modules.portal.conftest import API, Family, error_code, set_portal


@pytest.fixture
def rendered(monkeypatch: pytest.MonkeyPatch) -> list[tuple[str, str]]:
    """Render the Jinja template for real but skip WeasyPrint (needs system Pango)."""
    calls: list[tuple[str, str]] = []

    async def fake_render(template: str, context: dict[str, Any]) -> bytes:
        calls.append((template, render_html(template, context)))
        return b"%PDF-1.7 fake"

    monkeypatch.setattr(results_service, "render_pdf", fake_render)
    return calls


async def test_admit_cards_list_and_pdf(
    client: httpx.AsyncClient,
    factory: Factory,
    superadmin_headers: dict[str, str],
    rendered: list[tuple[str, str]],
    db: AsyncSession,
):
    sc = await build_exam(client, factory, superadmin_headers)
    kid, other = sc.students[0], sc.students[1]
    guardian = await factory.guardian(children=[kid])
    parent = auth_headers(await factory.user(user_type=UserType.PARENT, guardian=guardian))
    base = f"{API}/students/{kid.id}/admit-cards"

    listed = await client.get(base, headers=parent)
    assert listed.status_code == 200, listed.text
    assert listed.json() == [
        {
            "exam_id": sc.exam["id"],
            "exam_name": "Term 1",
            "exam_group_name": sc.group["name"],
            "first_date": "2030-03-01",
            "last_date": "2030-03-01",
            "papers": 2,
        }
    ]

    pdf = await client.get(f"{base}/{sc.exam['id']}/admit-card.pdf", headers=parent)
    assert pdf.status_code == 200
    assert pdf.headers["content-type"] == "application/pdf"
    template, html = rendered[-1]
    assert template == "exams/admit_card.html"
    assert kid.full_name in html
    assert other.full_name not in html  # only the child's own card

    assert (await client.get(f"{base}/999999/admit-card.pdf", headers=parent)).status_code == 404
    other_base = f"{API}/students/{other.id}/admit-cards"
    assert (await client.get(other_base, headers=parent)).status_code == 404
    assert (
        await client.get(f"{other_base}/{sc.exam['id']}/admit-card.pdf", headers=parent)
    ).status_code == 404
    assert (await client.get(base, headers=superadmin_headers)).status_code == 403

    await set_portal(db, "parent", examinations=False)
    off = await client.get(base, headers=parent)
    assert off.status_code == 403
    assert error_code(off.json()) == "feature_disabled"


async def _upload(
    client: httpx.AsyncClient, headers: dict[str, str], name: str, data: bytes, ctype: str
) -> httpx.Response:
    return await client.post(f"{API}/uploads", headers=headers, files={"file": (name, data, ctype)})


async def test_upload_validation_and_permissions(
    client: httpx.AsyncClient, family: Family, superadmin_headers: dict[str, str]
):
    ok = await _upload(client, family.parent, "note.pdf", PDF_BYTES, "application/pdf")
    assert ok.status_code == 201, ok.text
    assert ok.json()["original_name"] == "note.pdf"
    image = await _upload(client, family.pupil, "note.png", PNG_BYTES, "image/png")
    assert image.status_code == 201

    fake = await _upload(client, family.parent, "note.pdf", b"<html>x</html>", "application/pdf")
    assert fake.status_code == 422
    assert error_code(fake.json()) == "file_rejected"
    csv = await _upload(client, family.parent, "a.csv", b"a,b\n1,2\n", "text/csv")
    assert csv.status_code == 422
    missing = await client.post(f"{API}/uploads", headers=family.parent)
    assert missing.status_code == 422
    assert error_code(missing.json()) == "validation_error"

    staff = await _upload(client, superadmin_headers, "note.pdf", PDF_BYTES, "application/pdf")
    assert staff.status_code == 403


async def test_leave_document_visible_to_family_only(
    client: httpx.AsyncClient, family: Family, db: AsyncSession
):
    uploaded = await _upload(client, family.parent, "sick.pdf", PDF_BYTES, "application/pdf")
    file_id = uploaded.json()["id"]
    start = (datetime.now(UTC).date() + timedelta(days=3)).isoformat()
    leaves = f"/api/v1/portal/students/{family.kid.id}/leave-requests"
    created = await client.post(
        leaves,
        headers=family.parent,
        json={
            "from_date": start,
            "to_date": start,
            "reason": "Doctor",
            "document_file_id": file_id,
        },
    )
    assert created.status_code == 201, created.text
    leave_id = created.json()["id"]

    doc_url = f"{API}/students/{family.kid.id}/leave-requests/{leave_id}/document"
    # The student sees the document the parent uploaded.
    download = await client.get(doc_url, headers=family.pupil)
    assert download.status_code == 200
    assert download.content == PDF_BYTES

    # Wrong student in the path, or another family -> 404.
    wrong = f"{API}/students/{family.sibling.id}/leave-requests/{leave_id}/document"
    assert (await client.get(wrong, headers=family.parent)).status_code == 404
    assert (await client.get(doc_url, headers=family.stranger_pupil)).status_code == 404

    await set_portal(db, "student", apply_leave=False)
    assert (await client.get(doc_url, headers=family.pupil)).status_code == 403
