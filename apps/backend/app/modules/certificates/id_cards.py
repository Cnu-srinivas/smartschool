"""Student and staff ID card templates and printable A4 sheets.

- Field lists are whitelists (``STUDENT_FIELDS`` / ``STAFF_FIELDS``); a template stores the
  keys it shows, in order. Nothing else (no passwords, bank details...) can be printed.
- Cards are CR80 size (85.6 x 54 mm): 10 horizontal cards (2 x 5) or 9 vertical cards
  (3 x 3) per A4 page.
- The optional barcode is Code 128 of the admission number / employee id, rendered as SVG
  in pure Python (``barcode.py``).
- Templates are soft deleted; generation is audited (nothing else is stored).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from fastapi import UploadFile
from markupsafe import Markup
from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import audit
from app.core.deps import CurrentUser
from app.core.errors import Conflict, NotFound, ValidationFailed
from app.core.pagination import Page, PageParams, apply_sort, like_pattern, paginate
from app.core.storage import Storage
from app.modules.academic_years.models import AcademicYear
from app.modules.certificates import people
from app.modules.certificates.barcode import code128_svg
from app.modules.certificates.models import IdCardKind, IdCardLayout, IdCardTemplate
from app.modules.certificates.rendering import (
    format_date,
    image_data_uri,
    render_pdf_or_503,
    save_image,
    school_branding,
    school_date_format,
    signed_url,
)
from app.modules.certificates.schemas import (
    IdCardFieldRead,
    IdCardFieldsRead,
    IdCardTemplateCreate,
    IdCardTemplateRead,
    IdCardTemplateUpdate,
)
from app.modules.core_staff.models import Staff

PDF_TEMPLATE = "certificates/id_cards.html"
IMAGE_SLOTS = ("logo", "signature", "background")
PER_PAGE = {IdCardLayout.HORIZONTAL: 10, IdCardLayout.VERTICAL: 9}


@dataclass(frozen=True, slots=True)
class CardField:
    key: str
    label: str
    sample: str


STUDENT_FIELDS: tuple[CardField, ...] = (
    CardField("admission_no", "Admission No", "ADM00042"),
    CardField("roll_no", "Roll No", "7"),
    CardField("class_section", "Class", "Class 5 - A"),
    CardField("date_of_birth", "Date of Birth", "2014-05-02"),
    CardField("blood_group", "Blood Group", "O+"),
    CardField("father_name", "Father", "Tom Lee"),
    CardField("mother_name", "Mother", "Mary Lee"),
    CardField("guardian_name", "Guardian", "Tom Lee"),
    CardField("guardian_phone", "Phone", "+1 555 0101"),
    CardField("address", "Address", "12 Green Street"),
)
STAFF_FIELDS: tuple[CardField, ...] = (
    CardField("employee_id", "Staff ID", "EMP0007"),
    CardField("designation", "Designation", "Teacher"),
    CardField("department", "Department", "Science"),
    CardField("phone", "Phone", "+1 555 0110"),
    CardField("email", "Email", "maria@school.example"),
    CardField("date_of_joining", "Joined", "2020-06-01"),
    CardField("date_of_birth", "Date of Birth", "1988-02-11"),
    CardField("father_name", "Father", "John Doe"),
    CardField("address", "Address", "4 Hill Road"),
)
FIELDS = {IdCardKind.STUDENT: STUDENT_FIELDS, IdCardKind.STAFF: STAFF_FIELDS}
DEFAULT_FIELDS = {
    IdCardKind.STUDENT: ["admission_no", "class_section", "father_name", "guardian_phone"],
    IdCardKind.STAFF: ["employee_id", "designation", "department", "phone"],
}
_AUDIT_FIELDS = (
    "name",
    "title",
    "layout",
    "school_name",
    "school_address",
    "header_color",
    "text_color",
    "background_color",
    "fields",
    "show_photo",
    "show_logo",
    "show_barcode",
    "valid_until",
    "signature_label",
    "is_active",
)


def field_registry() -> IdCardFieldsRead:
    def conv(items: tuple[CardField, ...]) -> list[IdCardFieldRead]:
        return [IdCardFieldRead(key=f.key, label=f.label, sample=f.sample) for f in items]

    return IdCardFieldsRead(student=conv(STUDENT_FIELDS), staff=conv(STAFF_FIELDS))


def _validate_fields(kind: IdCardKind, fields: list[str]) -> list[str]:
    allowed = {f.key for f in FIELDS[kind]}
    unknown = sorted({f for f in fields if f not in allowed})
    if unknown:
        raise ValidationFailed(
            "Unknown ID card fields",
            code="unknown_fields",
            details={"field": "fields", "unknown": unknown, "allowed": sorted(allowed)},
        )
    return list(dict.fromkeys(fields))


# --- Templates -------------------------------------------------------------------------------

SORT = {"name": IdCardTemplate.name, "created_at": IdCardTemplate.created_at}


def _read(tpl: IdCardTemplate) -> IdCardTemplateRead:
    out = IdCardTemplateRead.model_validate(tpl)
    out.logo_url = signed_url(tpl.logo_file_id)
    out.signature_url = signed_url(tpl.signature_file_id)
    out.background_url = signed_url(tpl.background_file_id)
    return out


async def list_templates(
    db: AsyncSession, kind: IdCardKind, params: PageParams, is_active: bool | None
) -> Page[IdCardTemplateRead]:
    stmt = select(IdCardTemplate).where(
        IdCardTemplate.kind == kind, IdCardTemplate.deleted_at.is_(None)
    )
    if is_active is not None:
        stmt = stmt.where(IdCardTemplate.is_active.is_(is_active))
    if params.search:
        pattern = like_pattern(params.search)
        stmt = stmt.where(
            or_(
                IdCardTemplate.name.ilike(pattern, escape="\\"),
                IdCardTemplate.title.ilike(pattern, escape="\\"),
            )
        )
    stmt = apply_sort(stmt, params.sort, SORT, [IdCardTemplate.name, IdCardTemplate.id])
    rows, total = await paginate(db, stmt, params)
    return Page[IdCardTemplateRead](
        items=[_read(r) for r in rows], total=total, page=params.page, size=params.size
    )


async def template_or_404(db: AsyncSession, kind: IdCardKind, template_id: int) -> IdCardTemplate:
    tpl = await db.get(IdCardTemplate, template_id)
    if tpl is None or tpl.deleted_at is not None or tpl.kind is not kind:
        raise NotFound("ID card template not found")
    return tpl


async def get_template(db: AsyncSession, kind: IdCardKind, template_id: int) -> IdCardTemplateRead:
    return _read(await template_or_404(db, kind, template_id))


async def _ensure_name(
    db: AsyncSession, kind: IdCardKind, name: str, exclude_id: int | None
) -> None:
    stmt = select(IdCardTemplate.id).where(
        IdCardTemplate.kind == kind,
        func.lower(IdCardTemplate.name) == name.lower(),
        IdCardTemplate.deleted_at.is_(None),
    )
    if exclude_id is not None:
        stmt = stmt.where(IdCardTemplate.id != exclude_id)
    if (await db.execute(stmt.limit(1))).first():
        raise Conflict(
            "An ID card template with this name already exists",
            code="name_taken",
            details={"field": "name"},
        )


async def create_template(
    db: AsyncSession, actor: CurrentUser, kind: IdCardKind, data: IdCardTemplateCreate
) -> IdCardTemplateRead:
    values = data.model_dump()
    values["fields"] = _validate_fields(kind, values["fields"] or DEFAULT_FIELDS[kind])
    values["header_color"] = values["header_color"].upper()
    values["text_color"] = values["text_color"].upper()
    values["background_color"] = values["background_color"].upper()
    await _ensure_name(db, kind, data.name, None)
    tpl = IdCardTemplate(kind=kind, **values)
    db.add(tpl)
    await db.flush()
    await audit.record(
        db,
        actor,
        "create",
        f"{kind.value}_id_card_template",
        tpl.id,
        audit.snapshot(tpl, _AUDIT_FIELDS),
    )
    await db.commit()
    return _read(tpl)


_NOT_NULL = (
    "name",
    "title",
    "layout",
    "header_color",
    "text_color",
    "background_color",
    "fields",
    "show_photo",
    "show_logo",
    "show_barcode",
    "is_active",
)


async def update_template(
    db: AsyncSession,
    actor: CurrentUser,
    kind: IdCardKind,
    template_id: int,
    data: IdCardTemplateUpdate,
) -> IdCardTemplateRead:
    tpl = await template_or_404(db, kind, template_id)
    changes = data.model_dump(exclude_unset=True)
    for key in _NOT_NULL:
        if key in changes and changes[key] is None:
            raise ValidationFailed(f"{key} cannot be empty", details={"field": key})
    if "fields" in changes:
        changes["fields"] = _validate_fields(kind, changes["fields"])
    for color in ("header_color", "text_color", "background_color"):
        if color in changes:
            changes[color] = changes[color].upper()
    if "name" in changes and changes["name"].lower() != tpl.name.lower():
        await _ensure_name(db, kind, changes["name"], tpl.id)
    before = audit.snapshot(tpl, _AUDIT_FIELDS)
    for key, value in changes.items():
        setattr(tpl, key, value)
    await db.flush()
    await audit.record(
        db,
        actor,
        "update",
        f"{kind.value}_id_card_template",
        tpl.id,
        audit.diff(before, audit.snapshot(tpl, _AUDIT_FIELDS)),
    )
    await db.commit()
    return _read(tpl)


async def delete_template(
    db: AsyncSession, actor: CurrentUser, kind: IdCardKind, template_id: int
) -> None:
    tpl = await template_or_404(db, kind, template_id)
    tpl.soft_delete()
    await audit.record(
        db, actor, "delete", f"{kind.value}_id_card_template", tpl.id, {"name": tpl.name}
    )
    await db.commit()


async def set_image(
    db: AsyncSession,
    storage: Storage,
    actor: CurrentUser,
    kind: IdCardKind,
    template_id: int,
    slot: str,
    upload: UploadFile,
) -> IdCardTemplateRead:
    tpl = await template_or_404(db, kind, template_id)
    stored = await save_image(db, storage, actor, upload, f"id_card_{slot}")
    field = f"{slot}_file_id"
    old = getattr(tpl, field)
    setattr(tpl, field, stored.id)
    await audit.record(
        db,
        actor,
        f"set_{slot}",
        f"{kind.value}_id_card_template",
        tpl.id,
        {field: {"from": old, "to": stored.id}},
    )
    await db.commit()
    return _read(tpl)


async def remove_image(
    db: AsyncSession, actor: CurrentUser, kind: IdCardKind, template_id: int, slot: str
) -> IdCardTemplateRead:
    tpl = await template_or_404(db, kind, template_id)
    field = f"{slot}_file_id"
    old = getattr(tpl, field)
    if old is not None:
        setattr(tpl, field, None)
        await audit.record(
            db,
            actor,
            f"remove_{slot}",
            f"{kind.value}_id_card_template",
            tpl.id,
            {field: {"from": old, "to": None}},
        )
        await db.commit()
    return _read(tpl)


# --- Printing --------------------------------------------------------------------------------


def _rows(kind: IdCardKind, keys: list[str], values: dict[str, str]) -> list[dict[str, str]]:
    labels = {f.key: f.label for f in FIELDS[kind]}
    return [{"label": labels[k], "value": values.get(k) or "-"} for k in keys if k in labels]


def _barcode(tpl: IdCardTemplate, code: str) -> Markup | None:
    if not tpl.show_barcode:
        return None
    svg = code128_svg(code)
    return Markup(svg) if svg else None  # noqa: S704 - generated rectangles only


async def _sheet_context(
    db: AsyncSession, storage: Storage | None, tpl: IdCardTemplate, cards: list[dict[str, Any]]
) -> dict[str, Any]:
    school = await school_branding(db, storage)
    logo = await image_data_uri(db, storage, tpl.logo_file_id) if tpl.logo_file_id else None
    per_page = PER_PAGE[tpl.layout]
    date_fmt = await school_date_format(db)
    return {
        "template": {
            "title": tpl.title,
            "layout": tpl.layout.value,
            "header_color": tpl.header_color,
            "text_color": tpl.text_color,
            "background_color": tpl.background_color,
            "show_photo": tpl.show_photo,
            "show_logo": tpl.show_logo,
            "signature_label": tpl.signature_label,
            "valid_until": format_date(tpl.valid_until, date_fmt) if tpl.valid_until else None,
        },
        "school": {
            "name": tpl.school_name or school["name"],
            "address": tpl.school_address or school["address"],
            "logo": logo or school["logo"],
        },
        "signature": await image_data_uri(db, storage, tpl.signature_file_id),
        "background": await image_data_uri(db, storage, tpl.background_file_id),
        "pages": [cards[i : i + per_page] for i in range(0, len(cards), per_page)],
    }


async def _student_cards(
    db: AsyncSession,
    storage: Storage | None,
    tpl: IdCardTemplate,
    infos: list[people.StudentInfo],
) -> list[dict[str, Any]]:
    date_fmt = await school_date_format(db)
    cards = []
    for info in infos:
        s, g = info.student, info.guardian
        values = {
            "admission_no": s.admission_no,
            "roll_no": (info.enrollment.roll_no if info.enrollment else None) or "",
            "class_section": info.class_section,
            "date_of_birth": format_date(s.date_of_birth, date_fmt),
            "blood_group": s.blood_group.value if s.blood_group else "",
            "father_name": (g.father_name if g else None) or "",
            "mother_name": (g.mother_name if g else None) or "",
            "guardian_name": (g.display_name if g else None) or "",
            "guardian_phone": (
                (g.guardian_phone or g.father_phone or g.mother_phone) if g else None
            )
            or s.mobile_no
            or "",
            "address": s.current_address or "",
        }
        cards.append(
            {
                "name": s.full_name,
                "photo": await image_data_uri(db, storage, s.photo_file_id)
                if tpl.show_photo
                else None,
                "rows": _rows(IdCardKind.STUDENT, tpl.fields, values),
                "barcode": _barcode(tpl, s.admission_no),
            }
        )
    return cards


async def _staff_cards(
    db: AsyncSession, storage: Storage | None, tpl: IdCardTemplate, staff: list[Staff]
) -> list[dict[str, Any]]:
    date_fmt = await school_date_format(db)
    cards = []
    for s in staff:
        values = {
            "employee_id": s.employee_id,
            "designation": s.designation.name if s.designation else "",
            "department": s.department.name if s.department else "",
            "phone": s.phone or "",
            "email": s.email or "",
            "date_of_joining": format_date(s.date_of_joining, date_fmt),
            "date_of_birth": format_date(s.date_of_birth, date_fmt),
            "father_name": s.father_name or "",
            "address": s.current_address or "",
        }
        cards.append(
            {
                "name": s.full_name,
                "photo": await image_data_uri(db, storage, s.photo_file_id)
                if tpl.show_photo
                else None,
                "rows": _rows(IdCardKind.STAFF, tpl.fields, values),
                "barcode": _barcode(tpl, s.employee_id),
            }
        )
    return cards


def _sample_cards(tpl: IdCardTemplate) -> list[dict[str, Any]]:
    fields = FIELDS[tpl.kind]
    values = {f.key: f.sample for f in fields}
    code = values.get("admission_no") or values.get("employee_id") or "SAMPLE"
    name = "Ann Marie Lee" if tpl.kind is IdCardKind.STUDENT else "Maria Doe"
    return [
        {
            "name": name,
            "photo": None,
            "rows": _rows(tpl.kind, tpl.fields, values),
            "barcode": _barcode(tpl, code),
        }
    ]


def _active(tpl: IdCardTemplate) -> None:
    if not tpl.is_active:
        raise ValidationFailed(
            "This ID card template is inactive",
            code="template_inactive",
            details={"field": "template_id"},
        )


async def generate_students(
    db: AsyncSession,
    storage: Storage,
    actor: CurrentUser,
    year: AcademicYear,
    template_id: int,
    student_ids: list[int],
) -> bytes:
    tpl = await template_or_404(db, IdCardKind.STUDENT, template_id)
    _active(tpl)
    ids = people.unique_ids(student_ids, "student_ids")
    infos = await people.load_students(db, ids, year.id)
    cards = await _student_cards(db, storage, tpl, infos)
    content = await render_pdf_or_503(PDF_TEMPLATE, await _sheet_context(db, storage, tpl, cards))
    await audit.record(
        db,
        actor,
        "generate",
        "student_id_card_template",
        tpl.id,
        {"count": len(ids), "student_ids": ids, "academic_year_id": year.id},
    )
    await db.commit()
    return content


async def generate_staff(
    db: AsyncSession,
    storage: Storage,
    actor: CurrentUser,
    template_id: int,
    staff_ids: list[int],
) -> bytes:
    tpl = await template_or_404(db, IdCardKind.STAFF, template_id)
    _active(tpl)
    ids = people.unique_ids(staff_ids, "staff_ids")
    staff = await people.load_staff(db, ids)
    cards = await _staff_cards(db, storage, tpl, staff)
    content = await render_pdf_or_503(PDF_TEMPLATE, await _sheet_context(db, storage, tpl, cards))
    await audit.record(
        db,
        actor,
        "generate",
        "staff_id_card_template",
        tpl.id,
        {"count": len(ids), "staff_ids": ids},
    )
    await db.commit()
    return content


async def preview_pdf(
    db: AsyncSession, storage: Storage, kind: IdCardKind, template_id: int
) -> bytes:
    tpl = await template_or_404(db, kind, template_id)
    return await render_pdf_or_503(
        PDF_TEMPLATE, await _sheet_context(db, storage, tpl, _sample_cards(tpl))
    )
