"""Certificate templates, issuing (gap-free serial numbers), re-prints, revocation, verification.

Rules (fixing legacy docs/23 §5 and fixes ACA-30):
- template text is allowlist-sanitised and its placeholders validated on save; rendering is
  sandboxed with autoescape and only registry values reach the template (no passwords);
- every generated certificate is recorded in ``certificate_issues`` with a serial number
  ``<PREFIX>-<YEAR>-<NNNNN>``: numbers are allocated per template and calendar year of the
  issue date under a row lock, in the same transaction as the register rows and the PDF; if
  the PDF cannot be rendered the transaction is rolled back, so no number is ever skipped;
- the serial prefix is unique (deleted templates included) and frozen once a certificate
  was issued; issued certificates are never deleted, only revoked;
- a template is soft deleted and refused while certificates reference it.
"""

from __future__ import annotations

import secrets
from typing import Any

from fastapi import UploadFile
from markupsafe import Markup
from sqlalchemy import Select, func, or_, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import audit
from app.core.db import utcnow
from app.core.deps import CurrentUser
from app.core.errors import Conflict, NotFound, ValidationFailed
from app.core.pagination import Page, PageParams, apply_sort, like_pattern, paginate
from app.core.rate_limit import RateLimiter
from app.core.storage import Storage
from app.modules.academic_years.models import AcademicYear
from app.modules.certificates import people, placeholders
from app.modules.certificates.models import (
    CertificateIssue,
    CertificateIssueStatus,
    CertificateOrientation,
    CertificatePageSize,
    CertificateSerialCounter,
    CertificateTemplate,
)
from app.modules.certificates.rendering import (
    format_date,
    image_data_uri,
    render_html,
    render_pdf_or_503,
    save_image,
    school_branding,
    school_date_format,
    signed_url,
)
from app.modules.certificates.schemas import (
    CertificateGenerate,
    CertificateIssueRead,
    CertificatePlaceholderRead,
    CertificatePreviewRead,
    CertificatePreviewRequest,
    CertificatePublicVerifyRead,
    CertificatePublicVerifyRequest,
    CertificateTemplateCreate,
    CertificateTemplateRead,
    CertificateTemplateUpdate,
)
from app.modules.core_students.models import Student
from app.modules.dashboard.service import school_today
from app.modules.settings import service as settings_service
from app.modules.users.models import User

CODE_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
CODE_LENGTH = 8
VERIFY_LIMIT = (30, 15 * 60)  # attempts per IP per 15 minutes
PDF_TEMPLATE = "certificates/certificate.html"
IMAGE_SLOTS = ("background", "signature")
_FRAGMENTS = ("header_html", "body_html", "footer_html")
_PAGE_SIZES = {
    CertificatePageSize.A4: "A4",
    CertificatePageSize.A5: "A5",
    CertificatePageSize.LETTER: "letter",
}
_AUDIT_FIELDS = (
    "name",
    "page_size",
    "orientation",
    "header_html",
    "body_html",
    "footer_html",
    "serial_prefix",
    "show_photo",
    "show_logo",
    "signature_label",
    "is_active",
)


def placeholder_list() -> list[CertificatePlaceholderRead]:
    return [
        CertificatePlaceholderRead(key=p.key, label=p.label, sample=p.sample)
        for p in placeholders.PLACEHOLDERS
    ]


# --- Templates -------------------------------------------------------------------------------

TEMPLATE_SORT = {
    "name": CertificateTemplate.name,
    "created_at": CertificateTemplate.created_at,
    "id": CertificateTemplate.id,
}


async def _issued_counts(db: AsyncSession, ids: list[int]) -> dict[int, int]:
    if not ids:
        return {}
    rows = await db.execute(
        select(CertificateIssue.template_id, func.count())
        .where(CertificateIssue.template_id.in_(ids))
        .group_by(CertificateIssue.template_id)
    )
    return {template_id: int(count) for template_id, count in rows.all()}


def _read(tpl: CertificateTemplate, issued: int) -> CertificateTemplateRead:
    out = CertificateTemplateRead.model_validate(tpl)
    out.background_url = signed_url(tpl.background_file_id)
    out.signature_url = signed_url(tpl.signature_file_id)
    out.issued_count = issued
    return out


async def read_template(db: AsyncSession, tpl: CertificateTemplate) -> CertificateTemplateRead:
    return _read(tpl, (await _issued_counts(db, [tpl.id])).get(tpl.id, 0))


async def list_templates(
    db: AsyncSession, params: PageParams, is_active: bool | None
) -> Page[CertificateTemplateRead]:
    stmt = select(CertificateTemplate).where(CertificateTemplate.deleted_at.is_(None))
    if is_active is not None:
        stmt = stmt.where(CertificateTemplate.is_active.is_(is_active))
    if params.search:
        stmt = stmt.where(
            or_(
                CertificateTemplate.name.ilike(like_pattern(params.search), escape="\\"),
                CertificateTemplate.serial_prefix.ilike(like_pattern(params.search), escape="\\"),
            )
        )
    stmt = apply_sort(stmt, params.sort, TEMPLATE_SORT, [CertificateTemplate.name])
    rows, total = await paginate(db, stmt, params)
    counts = await _issued_counts(db, [r.id for r in rows])
    return Page[CertificateTemplateRead](
        items=[_read(r, counts.get(r.id, 0)) for r in rows],
        total=total,
        page=params.page,
        size=params.size,
    )


async def template_or_404(db: AsyncSession, template_id: int) -> CertificateTemplate:
    tpl = await db.get(CertificateTemplate, template_id)
    if tpl is None or tpl.deleted_at is not None:
        raise NotFound("Certificate template not found")
    return tpl


async def _ensure_unique(
    db: AsyncSession, *, name: str | None, prefix: str | None, exclude_id: int | None
) -> None:
    if name is not None:
        stmt = select(CertificateTemplate.id).where(
            func.lower(CertificateTemplate.name) == name.lower(),
            CertificateTemplate.deleted_at.is_(None),
        )
        if exclude_id is not None:
            stmt = stmt.where(CertificateTemplate.id != exclude_id)
        if (await db.execute(stmt.limit(1))).first():
            raise Conflict(
                "A certificate template with this name already exists",
                code="name_taken",
                details={"field": "name"},
            )
    if prefix is not None:
        stmt = select(CertificateTemplate.id).where(
            func.lower(CertificateTemplate.serial_prefix) == prefix.lower()
        )
        if exclude_id is not None:
            stmt = stmt.where(CertificateTemplate.id != exclude_id)
        if (await db.execute(stmt.limit(1))).first():
            raise Conflict(
                "This serial prefix is already used by another template",
                code="serial_prefix_taken",
                details={"field": "serial_prefix"},
            )


def _clean_fragments(values: dict[str, Any]) -> None:
    for field in _FRAGMENTS:
        if values.get(field) is not None:
            values[field] = placeholders.clean_source(values[field], field)
    if "body_html" in values and not (values["body_html"] or "").strip():
        raise ValidationFailed(
            "The certificate body cannot be empty", details={"field": "body_html"}
        )


async def create_template(
    db: AsyncSession, actor: CurrentUser, data: CertificateTemplateCreate
) -> CertificateTemplateRead:
    values = data.model_dump()
    _clean_fragments(values)
    await _ensure_unique(db, name=data.name, prefix=data.serial_prefix, exclude_id=None)
    tpl = CertificateTemplate(**values)
    db.add(tpl)
    await db.flush()
    await audit.record(
        db, actor, "create", "certificate_template", tpl.id, audit.snapshot(tpl, _AUDIT_FIELDS)
    )
    await db.commit()
    return _read(tpl, 0)


async def update_template(
    db: AsyncSession, actor: CurrentUser, template_id: int, data: CertificateTemplateUpdate
) -> CertificateTemplateRead:
    tpl = await template_or_404(db, template_id)
    changes = data.model_dump(exclude_unset=True)
    for required in ("name", "page_size", "orientation", "body_html", "serial_prefix"):
        if required in changes and changes[required] is None:
            raise ValidationFailed(f"{required} cannot be empty", details={"field": required})
    for flag in ("show_photo", "show_logo", "is_active", "header_html", "footer_html"):
        if flag in changes and changes[flag] is None:
            changes.pop(flag)
    _clean_fragments(changes)
    issued = (await _issued_counts(db, [tpl.id])).get(tpl.id, 0)
    new_prefix = changes.get("serial_prefix")
    if new_prefix is not None and new_prefix != tpl.serial_prefix and issued:
        raise Conflict(
            "The serial prefix cannot change once certificates were issued",
            code="serial_prefix_locked",
            details={"field": "serial_prefix"},
        )
    await _ensure_unique(
        db,
        name=changes.get("name") if changes.get("name") != tpl.name else None,
        prefix=new_prefix if new_prefix != tpl.serial_prefix else None,
        exclude_id=tpl.id,
    )
    before = audit.snapshot(tpl, _AUDIT_FIELDS)
    for key, value in changes.items():
        setattr(tpl, key, value)
    await db.flush()
    await audit.record(
        db,
        actor,
        "update",
        "certificate_template",
        tpl.id,
        audit.diff(before, audit.snapshot(tpl, _AUDIT_FIELDS)),
    )
    await db.commit()
    return _read(tpl, issued)


async def delete_template(db: AsyncSession, actor: CurrentUser, template_id: int) -> None:
    tpl = await template_or_404(db, template_id)
    issued = (await _issued_counts(db, [tpl.id])).get(tpl.id, 0)
    if issued:
        raise Conflict(
            "This template has issued certificates; deactivate it instead",
            code="in_use",
            details={"issued_count": issued},
        )
    tpl.soft_delete()
    await audit.record(db, actor, "delete", "certificate_template", tpl.id, {"name": tpl.name})
    await db.commit()


async def set_image(
    db: AsyncSession,
    storage: Storage,
    actor: CurrentUser,
    template_id: int,
    slot: str,
    upload: UploadFile,
) -> CertificateTemplateRead:
    tpl = await template_or_404(db, template_id)
    stored = await save_image(db, storage, actor, upload, f"certificate_{slot}")
    field = f"{slot}_file_id"
    old = getattr(tpl, field)
    setattr(tpl, field, stored.id)
    await audit.record(
        db,
        actor,
        f"set_{slot}",
        "certificate_template",
        tpl.id,
        {field: {"from": old, "to": stored.id}},
    )
    await db.commit()
    return await read_template(db, tpl)


async def remove_image(
    db: AsyncSession, actor: CurrentUser, template_id: int, slot: str
) -> CertificateTemplateRead:
    tpl = await template_or_404(db, template_id)
    field = f"{slot}_file_id"
    old = getattr(tpl, field)
    if old is not None:
        setattr(tpl, field, None)
        await audit.record(
            db,
            actor,
            f"remove_{slot}",
            "certificate_template",
            tpl.id,
            {field: {"from": old, "to": None}},
        )
        await db.commit()
    return await read_template(db, tpl)


# --- Rendering -------------------------------------------------------------------------------


_PAGE_MM = {
    CertificatePageSize.A4: (210.0, 297.0),
    CertificatePageSize.A5: (148.0, 210.0),
    CertificatePageSize.LETTER: (215.9, 279.4),
}


def page_geometry(
    page_size: CertificatePageSize, orientation: CertificateOrientation
) -> dict[str, Any]:
    """CSS ``@page`` size plus the page box in millimetres (portrait sizes are swapped)."""
    width, height = _PAGE_MM[page_size]
    if orientation is CertificateOrientation.LANDSCAPE:
        width, height = height, width
    return {
        "page_css": f"{_PAGE_SIZES[page_size]} {orientation.value}",
        "page_w": width,
        "page_h": height,
    }


async def _layout(
    db: AsyncSession,
    storage: Storage | None,
    *,
    page_size: CertificatePageSize,
    orientation: CertificateOrientation,
    show_logo: bool,
    show_photo: bool,
    signature_label: str | None,
    background_file_id: int | None,
    signature_file_id: int | None,
) -> dict[str, Any]:
    school = await school_branding(db, storage)
    return {
        **page_geometry(page_size, orientation),
        "school": school,
        "show_logo": show_logo and bool(school["logo"]),
        "show_photo": show_photo,
        "signature_label": signature_label,
        "background": await image_data_uri(db, storage, background_file_id),
        "signature": await image_data_uri(db, storage, signature_file_id),
    }


def _render_page(sources: dict[str, str], values: dict[str, str]) -> dict[str, Markup]:
    return {
        "header": placeholders.render_fragment(sources.get("header_html", ""), values),
        "body": placeholders.render_fragment(sources.get("body_html", ""), values),
        "footer": placeholders.render_fragment(sources.get("footer_html", ""), values),
    }


def _page_dict(
    page: dict[str, Markup],
    photo: str | None,
    serial_no: str | None,
    code: str | None,
    revoked: bool,
) -> dict[str, Any]:
    return {
        **page,
        "photo": photo,
        "serial_no": serial_no,
        "verification_code": code,
        "revoked": revoked,
    }


async def _school_values(db: AsyncSession) -> dict[str, str]:
    school = await school_branding(db, None)
    return {
        "school.name": school["name"] or "",
        "school.address": school["address"] or "",
        "school.phone": school["phone"] or "",
        "school.email": school["email"] or "",
        "school.website": school["website"] or "",
    }


async def preview(
    db: AsyncSession, storage: Storage, data: CertificatePreviewRequest
) -> CertificatePreviewRead:
    sources = {f: placeholders.clean_source(getattr(data, f), f) for f in _FRAGMENTS}
    background = signature = None
    if data.template_id is not None:
        tpl = await template_or_404(db, data.template_id)
        background, signature = tpl.background_file_id, tpl.signature_file_id
    values = {**placeholders.sample_values(), **await _school_values(db)}
    page = _render_page(sources, values)
    layout = await _layout(
        db,
        storage,
        page_size=data.page_size,
        orientation=data.orientation,
        show_logo=data.show_logo,
        show_photo=data.show_photo,
        signature_label=data.signature_label,
        background_file_id=background,
        signature_file_id=signature,
    )
    document = render_html(
        PDF_TEMPLATE, {**layout, "pages": [_page_dict(page, None, "PREVIEW", None, False)]}
    )
    return CertificatePreviewRead(
        header_html=str(page["header"]),
        body_html=str(page["body"]),
        footer_html=str(page["footer"]),
        document=document,
    )


async def preview_pdf(db: AsyncSession, storage: Storage, template_id: int) -> bytes:
    tpl = await template_or_404(db, template_id)
    values = {
        **placeholders.sample_values(),
        **await _school_values(db),
        "certificate.title": tpl.name,
        "certificate.serial_no": f"{tpl.serial_prefix}-PREVIEW",
    }
    page = _render_page({f: getattr(tpl, f) for f in _FRAGMENTS}, values)
    return await render_pdf_or_503(
        PDF_TEMPLATE,
        {
            **await _template_layout(db, storage, tpl),
            "pages": [_page_dict(page, None, values["certificate.serial_no"], None, False)],
        },
    )


async def _template_layout(
    db: AsyncSession, storage: Storage | None, tpl: CertificateTemplate
) -> dict[str, Any]:
    return await _layout(
        db,
        storage,
        page_size=tpl.page_size,
        orientation=tpl.orientation,
        show_logo=tpl.show_logo,
        show_photo=tpl.show_photo,
        signature_label=tpl.signature_label,
        background_file_id=tpl.background_file_id,
        signature_file_id=tpl.signature_file_id,
    )


# --- Issuing ---------------------------------------------------------------------------------


def _verification_code() -> str:
    return "".join(secrets.choice(CODE_ALPHABET) for _ in range(CODE_LENGTH))


def format_serial(prefix: str, year: int, number: int) -> str:
    return f"{prefix}-{year}-{number:05d}"


async def allocate_numbers(db: AsyncSession, template_id: int, year: int, count: int) -> list[int]:
    """Reserve ``count`` consecutive numbers for (template, year) under a row lock.

    The counter row is created on first use (``ON CONFLICT DO NOTHING``) and then locked
    ``FOR UPDATE``; concurrent issuers queue behind the lock until the transaction ends.
    """
    await db.execute(
        pg_insert(CertificateSerialCounter)
        .values(template_id=template_id, year=year, last_number=0)
        .on_conflict_do_nothing(index_elements=["template_id", "year"])
    )
    counter = (
        await db.execute(
            select(CertificateSerialCounter)
            .where(
                CertificateSerialCounter.template_id == template_id,
                CertificateSerialCounter.year == year,
            )
            .with_for_update()
            .execution_options(populate_existing=True)
        )
    ).scalar_one()
    start = counter.last_number + 1
    counter.last_number += count
    await db.flush()
    return list(range(start, start + count))


async def generate(
    db: AsyncSession,
    storage: Storage,
    actor: CurrentUser,
    year: AcademicYear,
    data: CertificateGenerate,
) -> tuple[bytes, str]:
    tpl = await template_or_404(db, data.template_id)
    if not tpl.is_active:
        raise ValidationFailed(
            "This certificate template is inactive",
            code="template_inactive",
            details={"field": "template_id"},
        )
    ids = people.unique_ids(data.student_ids, "student_ids")
    infos = await people.load_students(db, ids, year.id)
    issued_on = data.issued_on or await school_today(db)
    date_fmt = await school_date_format(db)
    school_values = await _school_values(db)
    numbers = await allocate_numbers(db, tpl.id, issued_on.year, len(infos))
    sources = {f: getattr(tpl, f) for f in _FRAGMENTS}
    issues: list[CertificateIssue] = []
    pages: list[dict[str, Any]] = []
    for info, number in zip(infos, numbers, strict=True):
        serial = format_serial(tpl.serial_prefix, issued_on.year, number)
        code = _verification_code()
        values = {
            **people.student_values(info, date_fmt),
            **school_values,
            "academic_year.name": year.name,
            "certificate.title": tpl.name,
            "certificate.serial_no": serial,
            "certificate.issued_on": format_date(issued_on, date_fmt),
            "certificate.verification_code": code,
            "today": format_date(issued_on, date_fmt),
        }
        page = _render_page(sources, values)
        issue = CertificateIssue(
            template_id=tpl.id,
            student_id=info.student.id,
            academic_year_id=year.id,
            serial_year=issued_on.year,
            serial_number=number,
            serial_no=serial,
            verification_code=code,
            issued_on=issued_on,
            issued_by_id=actor.id,
            status=CertificateIssueStatus.ISSUED,
            data={
                "values": values,
                "html": {key: str(markup) for key, markup in page.items()},
            },
        )
        issues.append(issue)
        photo = (
            await image_data_uri(db, storage, info.student.photo_file_id)
            if tpl.show_photo
            else None
        )
        pages.append(_page_dict(page, photo, serial, code, False))
    db.add_all(issues)
    await db.flush()
    await audit.record(
        db,
        actor,
        "issue",
        "certificate_template",
        tpl.id,
        {
            "count": len(issues),
            "serial_from": issues[0].serial_no,
            "serial_to": issues[-1].serial_no,
            "student_ids": ids,
        },
    )
    context = {**await _template_layout(db, storage, tpl), "pages": pages}
    try:
        content = await render_pdf_or_503(PDF_TEMPLATE, context)
    except Exception:
        await db.rollback()  # releases the numbers: nothing was issued
        raise
    await db.commit()
    first, last = issues[0].serial_no, issues[-1].serial_no
    filename = f"certificates-{first}.pdf" if first == last else f"certificates-{first}_{last}.pdf"
    return content, filename


# --- Register --------------------------------------------------------------------------------

ISSUE_SORT = {
    "serial_no": CertificateIssue.serial_no,
    "issued_on": CertificateIssue.issued_on,
    "created_at": CertificateIssue.created_at,
}


def _issue_stmt() -> Select[Any]:
    stmt: Select[Any] = (
        select(CertificateIssue, CertificateTemplate, Student, User.username)
        .join(CertificateTemplate, CertificateTemplate.id == CertificateIssue.template_id)
        .join(Student, Student.id == CertificateIssue.student_id)
        .outerjoin(User, User.id == CertificateIssue.issued_by_id)
    )
    return stmt


def _issue_read(
    issue: CertificateIssue, tpl: CertificateTemplate, student: Student, issuer: str | None
) -> CertificateIssueRead:
    values = (issue.data or {}).get("values", {})
    return CertificateIssueRead(
        id=issue.id,
        template_id=tpl.id,
        template_name=tpl.name,
        student_id=student.id,
        student_name=values.get("student.full_name") or student.full_name,
        admission_no=student.admission_no,
        class_section=values.get("student.class_section") or None,
        academic_year_id=issue.academic_year_id,
        serial_no=issue.serial_no,
        verification_code=issue.verification_code,
        issued_on=issue.issued_on,
        issued_by_id=issue.issued_by_id,
        issued_by_name=issuer,
        status=issue.status,
        revoked_at=issue.revoked_at,
        revoke_reason=issue.revoke_reason,
        created_at=issue.created_at,
    )


async def list_issues(
    db: AsyncSession,
    params: PageParams,
    *,
    template_id: int | None,
    student_id: int | None,
    status: CertificateIssueStatus | None,
) -> Page[CertificateIssueRead]:
    stmt = _issue_stmt()
    if template_id is not None:
        stmt = stmt.where(CertificateIssue.template_id == template_id)
    if student_id is not None:
        stmt = stmt.where(CertificateIssue.student_id == student_id)
    if status is not None:
        stmt = stmt.where(CertificateIssue.status == status)
    if params.search:
        pattern = like_pattern(params.search)
        stmt = stmt.where(
            or_(
                CertificateIssue.serial_no.ilike(pattern, escape="\\"),
                Student.admission_no.ilike(pattern, escape="\\"),
                Student.first_name.ilike(pattern, escape="\\"),
                Student.last_name.ilike(pattern, escape="\\"),
            )
        )
    stmt = apply_sort(
        stmt, params.sort, ISSUE_SORT, [CertificateIssue.created_at.desc(), CertificateIssue.id]
    )
    rows, total = await paginate(db, stmt, params, scalars=False)
    return Page[CertificateIssueRead](
        items=[_issue_read(*row) for row in rows],
        total=total,
        page=params.page,
        size=params.size,
    )


async def _issue_row(
    db: AsyncSession, *, issue_id: int | None = None, serial_no: str | None = None
) -> tuple[CertificateIssue, CertificateTemplate, Student, str | None]:
    stmt = _issue_stmt()
    if issue_id is not None:
        stmt = stmt.where(CertificateIssue.id == issue_id)
    if serial_no is not None:
        stmt = stmt.where(func.upper(CertificateIssue.serial_no) == serial_no.strip().upper())
    row = (await db.execute(stmt)).first()
    if row is None:
        raise NotFound("Certificate not found")
    return row[0], row[1], row[2], row[3]


async def get_issue(db: AsyncSession, issue_id: int) -> CertificateIssueRead:
    return _issue_read(*await _issue_row(db, issue_id=issue_id))


async def verify(db: AsyncSession, serial_no: str) -> CertificateIssueRead:
    return _issue_read(*await _issue_row(db, serial_no=serial_no))


async def revoke(
    db: AsyncSession, actor: CurrentUser, issue_id: int, reason: str
) -> CertificateIssueRead:
    issue, tpl, student, issuer = await _issue_row(db, issue_id=issue_id)
    if issue.status is CertificateIssueStatus.REVOKED:
        raise Conflict("This certificate is already revoked", code="already_revoked")
    issue.status = CertificateIssueStatus.REVOKED
    issue.revoked_at = utcnow()
    issue.revoked_by_id = actor.id
    issue.revoke_reason = reason
    await audit.record(
        db,
        actor,
        "revoke",
        "certificate_issue",
        issue.id,
        {"serial_no": issue.serial_no, "reason": reason},
    )
    await db.commit()
    return _issue_read(issue, tpl, student, issuer)


async def reprint(db: AsyncSession, storage: Storage, issue_id: int) -> tuple[bytes, str]:
    """Re-print an issued certificate exactly as issued (same serial; marked if revoked)."""
    issue, tpl, student, _ = await _issue_row(db, issue_id=issue_id)
    html = (issue.data or {}).get("html") or {}
    page = {
        key: Markup(html.get(key, ""))  # noqa: S704 - sanitised when it was issued
        for key in ("header", "body", "footer")
    }
    photo = await image_data_uri(db, storage, student.photo_file_id) if tpl.show_photo else None
    context = {
        **await _template_layout(db, storage, tpl),
        "pages": [
            _page_dict(
                page,
                photo,
                issue.serial_no,
                issue.verification_code,
                issue.status is CertificateIssueStatus.REVOKED,
            )
        ],
    }
    return await render_pdf_or_503(PDF_TEMPLATE, context), f"certificate-{issue.serial_no}.pdf"


async def verify_public(
    db: AsyncSession, limiter: RateLimiter, client_ip: str, data: CertificatePublicVerifyRequest
) -> CertificatePublicVerifyRead:
    """Anonymous check: serial number **and** the printed verification code must match.

    Serial numbers are sequential, so the code prevents enumerating the register. Unknown
    serials and wrong codes give the same 404.
    """
    await limiter.enforce(f"certificate:verify:{client_ip}", *VERIFY_LIMIT)
    if not await settings_service.is_module_enabled(db, "certificate"):
        raise NotFound("Certificate not found")
    try:
        issue, tpl, student, _ = await _issue_row(db, serial_no=data.serial_no)
    except NotFound:
        raise NotFound("Certificate not found") from None
    if not secrets.compare_digest(issue.verification_code, data.code.strip().upper()):
        raise NotFound("Certificate not found")
    school = await school_branding(db, None)
    values = (issue.data or {}).get("values", {})
    return CertificatePublicVerifyRead(
        serial_no=issue.serial_no,
        status=issue.status,
        certificate_name=tpl.name,
        student_name=values.get("student.full_name") or student.full_name,
        issued_on=issue.issued_on,
        revoked_on=issue.revoked_at.date() if issue.revoked_at else None,
        school_name=school["name"],
    )
