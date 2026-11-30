"""Certificates / ID cards test helpers."""

from __future__ import annotations

from typing import Any

import httpx
import pytest

from app.core import pdf
from app.modules.core_academics.models import ClassSection
from app.modules.core_students.models import Student
from tests.factories import Factory, next_id

API = "/api/v1"
BODY = (
    "<p>This is to certify that <strong>{{ student.full_name }}</strong> "
    "(admission no. {{ student.admission_no }}) studies in {{ student.class_section }} "
    "during {{ academic_year.name }}.</p>"
)


@pytest.fixture
def pdf_html(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """Render the Jinja templates for real but skip WeasyPrint (no Pango on dev machines)."""
    rendered: list[str] = []

    def fake(html: str) -> bytes:
        rendered.append(html)
        return b"%PDF-1.7 fake"

    monkeypatch.setattr(pdf, "_html_to_pdf", fake)
    return rendered


@pytest.fixture
def broken_pdf(monkeypatch: pytest.MonkeyPatch) -> None:
    def broken(html: str) -> bytes:
        raise OSError("cannot load library 'libpango'")

    monkeypatch.setattr(pdf, "_html_to_pdf", broken)


async def create_template(
    client: httpx.AsyncClient, headers: dict[str, str], **overrides: Any
) -> dict[str, Any]:
    body: dict[str, Any] = {
        "name": overrides.pop("name", f"Bonafide {next_id()}"),
        "serial_prefix": overrides.pop("serial_prefix", "BON"),
        "header_html": "<h1>{{ school.name }}</h1>",
        "body_html": BODY,
        "footer_html": "<p>Date: {{ certificate.issued_on }}</p>",
        "signature_label": "Principal",
        **overrides,
    }
    response = await client.post(f"{API}/certificate-templates", json=body, headers=headers)
    assert response.status_code == 201, response.text
    return response.json()


async def enrolled(
    factory: Factory, cs: ClassSection | None = None, roll_no: str | None = None, **fields: Any
) -> Student:
    student = await factory.student(**fields)
    await factory.enrollment(student, class_section=cs, roll_no=roll_no)
    return student
