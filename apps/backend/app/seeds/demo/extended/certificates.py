"""Certificates (Transfer, Bonafide, Character) with a few issued serials, and ID card
templates for students and staff.

Issuing goes through ``certificates.service.generate`` (gap-free serials, audit, stored
snapshot). That call also renders the PDF; where WeasyPrint's system libraries are missing
(local macOS without Pango) the PDF step raises 503 and the issue is rolled back, so the
seeder retries with the renderer swapped for a stub *for that call only*: every issue row,
serial and audit entry is still written by the service, and reprints render normally once
Pango is available (the Docker image has it).
"""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from datetime import timedelta
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import ServiceUnavailable
from app.modules.certificates import id_cards
from app.modules.certificates import service as svc
from app.modules.certificates.models import CertificateOrientation, IdCardKind, IdCardLayout
from app.modules.certificates.schemas import (
    CertificateGenerate,
    CertificateTemplateCreate,
    IdCardTemplateCreate,
)
from app.seeds.demo.context import DemoContext
from app.seeds.demo.extended._common import admin_actor, current_year, storage
from app.seeds.demo.extended._people import demo_student_id, in_class, pupils

TEMPLATES = [
    (
        "Transfer Certificate",
        "TC",
        CertificateOrientation.PORTRAIT,
        "<h1>Transfer Certificate</h1>",
        "<p>This is to certify that <strong>{{ student.full_name }}</strong> "
        "(Admission No. {{ student.admission_no }}), son/daughter of {{ student.father_name }}, "
        "was a bonafide student of {{ school.name }} in {{ student.class_section }} during "
        "{{ academic_year.name }}. Date of birth: {{ student.date_of_birth }}.</p>"
        "<p>All dues have been cleared. We wish the student success in the future.</p>",
    ),
    (
        "Bonafide Certificate",
        "BON",
        CertificateOrientation.LANDSCAPE,
        "<h1>Bonafide Certificate</h1>",
        "<p>Certified that <strong>{{ student.full_name }}</strong> is a bonafide student of "
        "{{ school.name }}, studying in {{ student.class_section }} "
        "(Roll No. {{ student.roll_no }}) "
        "in the academic year {{ academic_year.name }}.</p>",
    ),
    (
        "Character Certificate",
        "CHR",
        CertificateOrientation.LANDSCAPE,
        "<h1>Character Certificate</h1>",
        "<p>This is to certify that <strong>{{ student.full_name }}</strong> of "
        "{{ student.class_section }} bears a good moral character and has been regular and "
        "disciplined during the stay at {{ school.name }}.</p>",
    ),
]


@contextmanager
def _stub_renderer() -> Iterator[None]:
    original = svc.render_pdf_or_503

    async def stub(template: str, context: dict[str, Any]) -> bytes:
        return b"%PDF-1.4\n% demo seed: PDF rendering unavailable\n%%EOF\n"

    svc.render_pdf_or_503 = stub  # type: ignore[assignment]
    try:
        yield
    finally:
        svc.render_pdf_or_503 = original  # type: ignore[assignment]


async def _issue(db: AsyncSession, ctx: DemoContext, data: CertificateGenerate) -> None:
    actor = await admin_actor(db, ctx)
    year = await current_year(db, ctx)
    try:
        await svc.generate(db, storage(ctx), actor, year, data)
    except ServiceUnavailable:
        # generate() rolled back: reload the (expired) actor and year before retrying.
        actor = await admin_actor(db, ctx)
        year = await current_year(db, ctx)
        with _stub_renderer():
            await svc.generate(db, storage(ctx), actor, year, data)


async def seed_certificates(db: AsyncSession, ctx: DemoContext) -> dict[str, int]:
    actor = await admin_actor(db, ctx)
    templates = []
    for name, prefix, orientation, header, body in TEMPLATES:
        templates.append(
            await svc.create_template(
                db,
                actor,
                CertificateTemplateCreate(
                    name=name,
                    orientation=orientation,
                    header_html=header,
                    body_html=body,
                    footer_html="<p>Serial: {{ certificate.serial_no }} · Verify with code "
                    "{{ certificate.verification_code }} · Issued {{ certificate.issued_on }}</p>",
                    serial_prefix=prefix,
                    show_photo=name != "Transfer Certificate",
                    signature_label="Principal",
                ),
            )
        )
    rows = await pupils(db, ctx)
    demo_sid = demo_student_id(ctx)
    class10 = in_class(rows, "Class 10")
    others = [p.student_id for p in rows if p.student_id != demo_sid]
    issued = 0
    # Bonafide for demo.student + two classmates (one call -> consecutive serials).
    bonafide = [s for s in [demo_sid, *others[:2]] if s]
    await _issue(
        db,
        ctx,
        CertificateGenerate(
            template_id=templates[1].id,
            student_ids=bonafide,
            issued_on=ctx.today - timedelta(days=12),
        ),
    )
    issued += len(bonafide)
    # Character certificates for two Class 10 students, transfer certificate for one alumnus-
    # to-be (a Class 10 student who is leaving).
    char_ids = [p.student_id for p in class10[:2]] or others[2:4]
    await _issue(
        db,
        ctx,
        CertificateGenerate(
            template_id=templates[2].id,
            student_ids=char_ids,
            issued_on=ctx.today - timedelta(days=5),
        ),
    )
    issued += len(char_ids)
    tc_ids = [p.student_id for p in class10[2:3]] or others[4:5]
    await _issue(
        db,
        ctx,
        CertificateGenerate(
            template_id=templates[0].id, student_ids=tc_ids, issued_on=ctx.today - timedelta(days=1)
        ),
    )
    issued += len(tc_ids)

    cards = [
        await id_cards.create_template(
            db,
            actor,
            IdCardKind.STUDENT,
            IdCardTemplateCreate(
                name="Student ID card 2026-27",
                title="STUDENT IDENTITY CARD",
                layout=IdCardLayout.VERTICAL,
                school_name="Green Valley Public School",
                school_address="Greenfield, Karnataka",
                fields=[
                    "admission_no",
                    "class_section",
                    "date_of_birth",
                    "blood_group",
                    "guardian_phone",
                ],
                show_barcode=True,
                valid_until=(await current_year(db, ctx)).end_date,
                signature_label="Principal",
            ),
        ),
        await id_cards.create_template(
            db,
            actor,
            IdCardKind.STAFF,
            IdCardTemplateCreate(
                name="Staff ID card",
                title="STAFF IDENTITY CARD",
                layout=IdCardLayout.HORIZONTAL,
                school_name="Green Valley Public School",
                header_color="#065F46",
                fields=["employee_id", "designation", "department", "phone"],
                signature_label="Principal",
            ),
        ),
    ]
    await db.commit()
    return {
        "certificate_templates": len(templates),
        "certificates_issued": issued,
        "id_card_templates": len(cards),
    }
