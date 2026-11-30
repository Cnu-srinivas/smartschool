"""Student CV: settings, staff CV builder, PDFs and the portal (ownership + toggles)."""

from __future__ import annotations

import httpx
import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import pdf
from app.modules.settings.models import SchoolSettings
from app.modules.users.models import UserType
from tests.factories import Factory, auth_headers

API = "/api/v1"
URL = f"{API}/student-cv"
CV = {
    "objective": "Become a <b>doctor</b>.\nHelp people.",
    "education": [{"course": "Grade 12", "institution": "Green Valley", "year": "2026"}],
    "experience": [{"organisation": "City Clinic", "role": "Volunteer", "period": "2025"}],
    "skills": [{"name": "First aid", "detail": "Certified"}],
    "achievements": [{"title": "Science fair winner", "year": "2025"}],
    "languages": [{"language": "English", "proficiency": "Fluent"}],
    "hobbies": ["Chess", "<script>alert(1)</script>"],
    "references": [{"name": "Dr. Kay", "relation": "Mentor", "contact": "kay@example.com"}],
}


@pytest.fixture
def pdf_html(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    rendered: list[str] = []

    def fake(html: str) -> bytes:
        rendered.append(html)
        return b"%PDF-1.7 fake"

    monkeypatch.setattr(pdf, "_html_to_pdf", fake)
    return rendered


async def _enrolled(factory: Factory, **fields):  # type: ignore[no-untyped-def]
    student = await factory.student(**fields)
    await factory.enrollment(student)
    return student


async def test_settings(client: httpx.AsyncClient, headers_for, superadmin_headers):
    viewer = await headers_for("cv_build:view")
    current = await client.get(f"{URL}/settings", headers=viewer)
    assert current.status_code == 200
    assert current.json()["portal_edit"] is False
    assert "education" in current.json()["sections"]
    denied = await client.put(f"{URL}/settings", json={"portal_edit": True}, headers=viewer)
    assert denied.status_code == 403
    editor = await headers_for("cv_setting:view", "cv_setting:edit")
    updated = await client.put(
        f"{URL}/settings",
        json={"sections": ["skills", "education", "skills"], "portal_download": True},
        headers=editor,
    )
    assert updated.status_code == 200
    assert updated.json()["sections"] == ["skills", "education"]
    assert updated.json()["portal_download"] is True
    bad = await client.put(f"{URL}/settings", json={"sections": ["salary"]}, headers=editor)
    assert bad.status_code == 422
    assert (await client.get(f"{URL}/settings", headers=await headers_for())).status_code == 403
    logs = await client.get(
        f"{API}/audit-logs",
        headers=superadmin_headers,
        params={"entity_type": "student_cv_settings"},
    )
    assert logs.json()["total"] == 1


async def test_build_cv(
    client: httpx.AsyncClient, headers_for, factory: Factory, superadmin_headers
):
    cs = await factory.class_section("Class 10", "A")
    student = await factory.student(first_name="Nia")
    await factory.enrollment(student, class_section=cs, roll_no="5")
    other = await _enrolled(factory, first_name="Other")
    builder = await headers_for("cv_build:view", "cv_build:add", "cv_build:delete")

    empty = await client.get(f"{URL}/students/{student.id}", headers=builder)
    assert empty.status_code == 200
    assert empty.json()["exists"] is False
    assert empty.json()["education"] == []
    assert empty.json()["student"]["class_section_label"] == cs.label

    saved = await client.put(f"{URL}/students/{student.id}", json=CV, headers=builder)
    assert saved.status_code == 200, saved.text
    assert saved.json()["exists"] is True
    assert saved.json()["skills"][0]["name"] == "First aid"
    listed = await client.get(
        f"{URL}/students", headers=builder, params={"class_section_id": cs.id}
    )
    assert [(r["student_id"], r["has_cv"]) for r in listed.json()["items"]] == [(student.id, True)]
    without = await client.get(f"{URL}/students", headers=builder, params={"has_cv": False})
    assert other.id in [r["student_id"] for r in without.json()["items"]]
    assert student.id not in [r["student_id"] for r in without.json()["items"]]

    cases = [
        {"education": [{"course": ""}]},
        {"education": [{"course": "x", "salary": 1}]},
        {"hobbies": ["x"] * 21},
        {"objective": "x" * 2001},
    ]
    for body in cases:
        response = await client.put(f"{URL}/students/{student.id}", json=body, headers=builder)
        assert response.status_code == 422, body
        assert response.json()["error"]["code"] == "validation_error"
    missing = await client.put(f"{URL}/students/999999", json=CV, headers=builder)
    assert missing.status_code == 404
    viewer = await headers_for("cv_build:view")
    assert (
        await client.put(f"{URL}/students/{student.id}", json=CV, headers=viewer)
    ).status_code == 403
    assert (await client.get(f"{URL}/students", headers=await headers_for())).status_code == 403

    logs = await client.get(
        f"{API}/audit-logs",
        headers=superadmin_headers,
        params={"entity_type": "student_cv", "entity_id": str(student.id)},
    )
    assert [e["action"] for e in logs.json()["items"]] == ["create"]
    assert (await client.delete(f"{URL}/students/{student.id}", headers=viewer)).status_code == 403
    assert (await client.delete(f"{URL}/students/{student.id}", headers=builder)).status_code == 204
    assert (await client.delete(f"{URL}/students/{student.id}", headers=builder)).status_code == 404


async def test_cv_pdf_escapes_and_respects_sections(
    client: httpx.AsyncClient, headers_for, factory: Factory, pdf_html: list[str]
):
    student = await _enrolled(factory, first_name="Ola", email="ola@example.com")
    builder = await headers_for("cv_build:add")
    await client.put(f"{URL}/students/{student.id}", json=CV, headers=builder)
    downloader = await headers_for("cv_download:view")
    response = await client.get(f"{URL}/students/{student.id}/pdf", headers=downloader)
    assert response.status_code == 200
    assert response.headers["content-disposition"] == f'attachment; filename="cv-{student.id}.pdf"'
    html = pdf_html[-1]
    assert "&lt;script&gt;" in html
    assert "<script>alert" not in html
    assert "Become a &lt;b&gt;doctor&lt;/b&gt;." in html
    assert "City Clinic" in html
    assert "ola@example.com" in html

    settings = await headers_for("cv_setting:edit")
    await client.put(
        f"{URL}/settings",
        json={"sections": ["education"], "show_contact": False},
        headers=settings,
    )
    await client.get(f"{URL}/students/{student.id}/pdf", headers=downloader)
    html = pdf_html[-1]
    assert "Grade 12" in html
    assert "City Clinic" not in html
    assert "ola@example.com" not in html

    other = await _enrolled(factory, first_name="Pat")
    bulk = await client.post(
        f"{URL}/download", json={"student_ids": [student.id, other.id]}, headers=downloader
    )
    assert bulk.status_code == 200
    assert pdf_html[-1].count('class="cv"') == 2
    assert (
        await client.get(f"{URL}/students/{student.id}/pdf", headers=builder)
    ).status_code == 403
    assert (await client.get(f"{URL}/students/999999/pdf", headers=downloader)).status_code == 404


async def test_cv_pdf_unavailable(
    client: httpx.AsyncClient, headers_for, factory: Factory, monkeypatch: pytest.MonkeyPatch
):
    def broken(html: str) -> bytes:
        raise OSError("no pango")

    monkeypatch.setattr(pdf, "_html_to_pdf", broken)
    student = await _enrolled(factory)
    response = await client.get(
        f"{URL}/students/{student.id}/pdf", headers=await headers_for("cv_download:view")
    )
    assert response.status_code == 503
    assert response.json()["error"]["code"] == "pdf_unavailable"


async def _settings(db: AsyncSession, **values: object) -> None:
    row = (await db.execute(select(SchoolSettings))).scalar_one()
    extra = dict(row.extra or {})
    extra["student_cv"] = {**(extra.get("student_cv") or {}), **values}
    row.extra = extra
    await db.flush()


async def test_portal(
    client: httpx.AsyncClient, factory: Factory, db: AsyncSession, pdf_html, headers_for
):
    kid = await _enrolled(factory, first_name="Kim")
    sibling = await _enrolled(factory, first_name="Sam")
    stranger = await _enrolled(factory, first_name="Stranger")
    family = await factory.guardian(children=[kid, sibling])
    parent = auth_headers(await factory.user(user_type=UserType.PARENT, guardian=family))
    pupil = auth_headers(await factory.user(user_type=UserType.STUDENT, student=kid))
    portal = f"{API}/portal/students"

    disabled = await client.get(f"{portal}/{kid.id}/cv", headers=pupil)
    assert disabled.status_code == 403
    assert disabled.json()["error"]["code"] == "feature_disabled"

    await _settings(db, portal_edit=True)
    view = await client.get(f"{portal}/{kid.id}/cv", headers=pupil)
    assert view.status_code == 200
    assert view.json()["can_edit"] is True
    assert view.json()["can_download"] is False
    saved = await client.put(f"{portal}/{kid.id}/cv", json=CV, headers=pupil)
    assert saved.status_code == 200, saved.text
    assert saved.json()["cv"]["exists"] is True
    # A student can only see their own CV; a parent only their children's.
    assert (await client.get(f"{portal}/{sibling.id}/cv", headers=pupil)).status_code == 404
    assert (
        await client.put(f"{portal}/{sibling.id}/cv", json=CV, headers=pupil)
    ).status_code == 404
    assert (await client.get(f"{portal}/{stranger.id}/cv", headers=parent)).status_code == 404
    parent_view = await client.get(f"{portal}/{kid.id}/cv", headers=parent)
    assert parent_view.status_code == 200
    assert parent_view.json()["can_edit"] is False
    assert parent_view.json()["cv"]["skills"][0]["name"] == "First aid"
    parent_edit = await client.put(f"{portal}/{kid.id}/cv", json=CV, headers=parent)
    assert parent_edit.status_code == 403
    assert parent_edit.json()["error"]["code"] == "cv_edit_disabled"

    no_download = await client.get(f"{portal}/{kid.id}/cv/pdf", headers=parent)
    assert no_download.status_code == 403
    assert no_download.json()["error"]["code"] == "cv_download_disabled"
    await _settings(db, portal_download=True)
    download = await client.get(f"{portal}/{kid.id}/cv/pdf", headers=parent)
    assert download.status_code == 200
    assert "Kim" in pdf_html[-1]
    assert (await client.get(f"{portal}/{stranger.id}/cv/pdf", headers=pupil)).status_code == 404

    staff = await headers_for("cv_build:view")
    assert (await client.get(f"{portal}/{kid.id}/cv", headers=staff)).status_code == 403

    row = (await db.execute(select(SchoolSettings))).scalar_one()
    row.modules = {**(row.modules or {}), "student_cv": False}
    await db.flush()
    off = await client.get(f"{portal}/{kid.id}/cv", headers=pupil)
    assert off.status_code == 403
    assert off.json()["error"]["code"] == "feature_disabled"
