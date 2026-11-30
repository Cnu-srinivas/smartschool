"""Front office: setup lookups, picker options and shared helpers.

Enquiries live in ``enquiry_service``; visitors, calls, postal records and complaints in
``records_service``. Public functions for other modules are at the end of this file.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from typing import Any

import structlog
from fastapi import UploadFile
from fastapi.responses import Response
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import audit
from app.core.deps import CurrentUser
from app.core.errors import Conflict, NotFound, ValidationFailed
from app.core.pagination import Page, PageParams, apply_sort, paginate
from app.core.storage import FileKind, Storage
from app.modules.academic_years.models import AcademicYear
from app.modules.core_academics.models import ClassSection, SchoolClass
from app.modules.core_staff.models import Staff
from app.modules.core_students.models import Enrollment, Student
from app.modules.dashboard.service import school_today
from app.modules.files import service as files_service
from app.modules.files.models import StoredFile
from app.modules.front_office import repository as repo
from app.modules.front_office.models import (
    ComplaintStatus,
    FrontOfficeComplaint,
    FrontOfficeComplaintType,
    FrontOfficeEnquiry,
    FrontOfficeReference,
    FrontOfficeSource,
    FrontOfficeVisitor,
    FrontOfficeVisitorPurpose,
)
from app.modules.front_office.schemas import (
    FrontOfficeClassOption,
    FrontOfficeClassSectionOption,
    FrontOfficeFileMeta,
    FrontOfficeLookupCreate,
    FrontOfficeLookupKind,
    FrontOfficeLookupRead,
    FrontOfficeLookupUpdate,
    FrontOfficeStaffOption,
    FrontOfficeStudentOption,
)

logger = structlog.get_logger(__name__)

# Uploads: ID proofs are scans/photos; postal and complaint attachments may also be Word files.
ID_PROOF_EXTENSIONS = {"pdf", "jpg", "jpeg", "png", "webp"}
ATTACHMENT_EXTENSIONS = {"pdf", "jpg", "jpeg", "png", "webp", "doc", "docx"}

# Any of these lets a user read the lookups and pickers that the front office forms need.
FRONT_OFFICE_VIEW_KEYS = (
    "front_office_setup:view",
    "admission_enquiry:view",
    "visitor_book:view",
    "phone_call_log:view",
    "postal_dispatch:view",
    "postal_receive:view",
    "complaint:view",
)


# --- Setup lookups ---------------------------------------------------------------------------

LookupModel = (
    type[FrontOfficeVisitorPurpose]
    | type[FrontOfficeComplaintType]
    | type[FrontOfficeSource]
    | type[FrontOfficeReference]
)


@dataclass(frozen=True, slots=True)
class LookupSpec:
    model: LookupModel
    entity: str
    label: str
    # (model, FK column) pairs that use the lookup: deletion is refused while any live row does.
    used_by: tuple[tuple[Any, Any], ...]


LOOKUPS: dict[FrontOfficeLookupKind, LookupSpec] = {
    FrontOfficeLookupKind.VISITOR_PURPOSES: LookupSpec(
        FrontOfficeVisitorPurpose,
        "front_office_visitor_purpose",
        "Visitor purpose",
        ((FrontOfficeVisitor, FrontOfficeVisitor.purpose_id),),
    ),
    FrontOfficeLookupKind.COMPLAINT_TYPES: LookupSpec(
        FrontOfficeComplaintType,
        "front_office_complaint_type",
        "Complaint type",
        ((FrontOfficeComplaint, FrontOfficeComplaint.complaint_type_id),),
    ),
    FrontOfficeLookupKind.SOURCES: LookupSpec(
        FrontOfficeSource,
        "front_office_source",
        "Source",
        (
            (FrontOfficeEnquiry, FrontOfficeEnquiry.source_id),
            (FrontOfficeComplaint, FrontOfficeComplaint.source_id),
        ),
    ),
    FrontOfficeLookupKind.REFERENCES: LookupSpec(
        FrontOfficeReference,
        "front_office_reference",
        "Reference",
        ((FrontOfficeEnquiry, FrontOfficeEnquiry.reference_id),),
    ),
}
LOOKUP_SORT = ("name", "created_at")


async def _lookup_or_404(db: AsyncSession, spec: LookupSpec, item_id: int) -> Any:
    row: Any = await db.get(spec.model, item_id)
    if row is None or row.deleted_at is not None:
        raise NotFound(f"{spec.label} not found")
    return row


async def _ensure_unique_name(
    db: AsyncSession, spec: LookupSpec, name: str, exclude_id: int | None = None
) -> None:
    model = spec.model
    stmt = select(model.id).where(
        func.lower(model.name) == name.lower(), model.deleted_at.is_(None)
    )
    if exclude_id is not None:
        stmt = stmt.where(model.id != exclude_id)
    if (await db.execute(stmt.limit(1))).first() is not None:
        raise Conflict(
            f"{spec.label} '{name}' already exists",
            code="duplicate_name",
            details={"name": name},
        )


async def list_lookups(
    db: AsyncSession, kind: FrontOfficeLookupKind, params: PageParams, is_active: bool | None
) -> Page[FrontOfficeLookupRead]:
    spec = LOOKUPS[kind]
    model = spec.model
    stmt = select(model).where(model.deleted_at.is_(None))
    if is_active is not None:
        stmt = stmt.where(model.is_active.is_(is_active))
    if params.search:
        stmt = stmt.where(repo.ilike(model.name, params.search))
    sortable = {"name": model.name, "created_at": model.created_at}
    stmt = apply_sort(stmt, params.sort, sortable, [model.name, model.id])
    rows, total = await paginate(db, stmt, params)
    counts = await repo.usage_counts(db, list(spec.used_by), [r.id for r in rows])
    items = [
        FrontOfficeLookupRead.model_validate(r).model_copy(update={"usage_count": counts[r.id]})
        for r in rows
    ]
    return Page[FrontOfficeLookupRead](items=items, total=total, page=params.page, size=params.size)


async def create_lookup(
    db: AsyncSession, actor: CurrentUser, kind: FrontOfficeLookupKind, data: FrontOfficeLookupCreate
) -> FrontOfficeLookupRead:
    spec = LOOKUPS[kind]
    await _ensure_unique_name(db, spec, data.name)
    row = spec.model(**data.model_dump())
    db.add(row)
    await db.flush()
    await audit.record(db, actor, "create", spec.entity, row.id, data.model_dump())
    await db.commit()
    return FrontOfficeLookupRead.model_validate(row)


async def update_lookup(
    db: AsyncSession,
    actor: CurrentUser,
    kind: FrontOfficeLookupKind,
    item_id: int,
    data: FrontOfficeLookupUpdate,
) -> FrontOfficeLookupRead:
    spec = LOOKUPS[kind]
    row = await _lookup_or_404(db, spec, item_id)
    changes = data.model_dump(exclude_unset=True)
    for key in ("name", "is_active"):
        if key in changes and changes[key] is None:
            changes.pop(key)  # not clearable
    if "name" in changes:
        await _ensure_unique_name(db, spec, changes["name"], exclude_id=row.id)
    before = audit.snapshot(row, changes)
    for key, value in changes.items():
        setattr(row, key, value)
    await audit.record(
        db, actor, "update", spec.entity, row.id, audit.diff(before, audit.snapshot(row, changes))
    )
    await db.commit()
    counts = await repo.usage_counts(db, list(spec.used_by), [row.id])
    return FrontOfficeLookupRead.model_validate(row).model_copy(
        update={"usage_count": counts[row.id]}
    )


async def delete_lookup(
    db: AsyncSession, actor: CurrentUser, kind: FrontOfficeLookupKind, item_id: int
) -> None:
    spec = LOOKUPS[kind]
    row = await _lookup_or_404(db, spec, item_id)
    used = (await repo.usage_counts(db, list(spec.used_by), [row.id]))[row.id]
    if used:
        raise Conflict(
            f"{spec.label} '{row.name}' is used by {used} record(s); deactivate it instead",
            code="in_use",
            details={"usage_count": used},
        )
    row.soft_delete()
    await audit.record(db, actor, "delete", spec.entity, row.id, {"name": row.name})
    await db.commit()


async def require_lookup(
    db: AsyncSession, model: LookupModel, item_id: int | None, field: str, *, current: int | None
) -> None:
    """Validate a lookup reference: it must exist, and be active unless it is unchanged."""
    if item_id is None or item_id == current:
        return
    row: Any = await db.get(model, item_id)
    if row is None or row.deleted_at is not None or not row.is_active:
        raise field_error(field, "Unknown or inactive option")


# --- Shared reference validation --------------------------------------------------------------


def field_error(field: str, message: str) -> ValidationFailed:
    return ValidationFailed(
        message, details=[{"loc": ["body", field], "msg": message, "type": "value"}]
    )


async def require_staff(
    db: AsyncSession, staff_id: int | None, field: str, *, current: int | None = None
) -> None:
    if staff_id is None or staff_id == current:
        return
    staff = await db.get(Staff, staff_id)
    if staff is None or staff.deleted_at is not None or not staff.is_active:
        raise field_error(field, "Unknown or inactive staff member")


async def require_student(
    db: AsyncSession, student_id: int | None, field: str, *, current: int | None = None
) -> None:
    if student_id is None or student_id == current:
        return
    student = await db.get(Student, student_id)
    if student is None or student.deleted_at is not None:
        raise field_error(field, "Unknown student")


async def require_class(
    db: AsyncSession, class_id: int | None, field: str, *, current: int | None = None
) -> None:
    if class_id is None or class_id == current:
        return
    klass = await db.get(SchoolClass, class_id)
    if klass is None or klass.deleted_at is not None or not klass.is_active:
        raise field_error(field, "Unknown or inactive class")


# --- Files ------------------------------------------------------------------------------------


def file_meta(file: StoredFile | None) -> FrontOfficeFileMeta | None:
    if file is None:
        return None
    return FrontOfficeFileMeta(
        id=file.id,
        original_name=file.original_name,
        content_type=file.content_type,
        size_bytes=file.size_bytes,
    )


async def store_upload(
    db: AsyncSession,
    storage: Storage,
    actor: CurrentUser,
    upload: UploadFile,
    *,
    category: str,
    extensions: set[str],
) -> StoredFile:
    """Validated (extension + sniffed content + size), private, random storage name."""
    return await files_service.save_upload(
        db,
        storage,
        actor,
        upload,
        kind=FileKind.ANY,
        category=category,
        allowed_extensions=extensions,
    )


async def discard_files(
    db: AsyncSession, storage: Storage, actor: CurrentUser, file_ids: Iterable[int | None]
) -> None:
    """Best effort: delete replaced/removed files once the referencing row was committed."""
    for file_id in {i for i in file_ids if i is not None}:
        try:
            await files_service.delete_file(db, storage, actor, file_id)
        except (Conflict, NotFound):
            logger.info("front_office_file_kept", file_id=file_id)


async def file_download(storage: Storage, db: AsyncSession, file_id: int | None) -> Response:
    file = await db.get(StoredFile, file_id) if file_id is not None else None
    if file is None:
        raise NotFound("No file attached")
    return await files_service.file_response(storage, file)


# --- Picker options ---------------------------------------------------------------------------


async def staff_options(db: AsyncSession, params: PageParams) -> Page[FrontOfficeStaffOption]:
    rows, total = await paginate(db, repo.staff_options_stmt(params.search), params)
    items = [
        FrontOfficeStaffOption(id=s.id, employee_id=s.employee_id, full_name=s.full_name)
        for s in rows
    ]
    return Page[FrontOfficeStaffOption](
        items=items, total=total, page=params.page, size=params.size
    )


async def class_options(db: AsyncSession, params: PageParams) -> Page[FrontOfficeClassOption]:
    rows, total = await paginate(db, repo.class_options_stmt(params.search), params)
    items = [FrontOfficeClassOption(id=c.id, name=c.name) for c in rows]
    return Page[FrontOfficeClassOption](
        items=items, total=total, page=params.page, size=params.size
    )


async def class_section_options(
    db: AsyncSession, params: PageParams, class_id: int | None
) -> Page[FrontOfficeClassSectionOption]:
    stmt = repo.class_section_options_stmt(params.search, class_id)
    rows, total = await paginate(db, stmt, params)
    items = [
        FrontOfficeClassSectionOption(id=cs.id, class_id=cs.class_id, label=cs.label) for cs in rows
    ]
    return Page[FrontOfficeClassSectionOption](
        items=items, total=total, page=params.page, size=params.size
    )


async def student_options(
    db: AsyncSession, params: PageParams, year: AcademicYear, class_section_id: int | None
) -> Page[FrontOfficeStudentOption]:
    stmt: Any = repo.student_options_stmt(params.search, year.id, class_section_id)
    rows, total = await paginate(db, stmt, params, scalars=False)
    items = []
    for student, enrollment in rows:
        assert isinstance(student, Student)  # noqa: S101
        assert isinstance(enrollment, Enrollment)  # noqa: S101
        items.append(
            FrontOfficeStudentOption(
                id=student.id,
                full_name=student.full_name,
                admission_no=student.admission_no,
                class_section_label=enrollment.class_section.label,
            )
        )
    return Page[FrontOfficeStudentOption](
        items=items, total=total, page=params.page, size=params.size
    )


async def class_section_label(db: AsyncSession, class_section_id: int) -> str | None:
    cs = await db.get(ClassSection, class_section_id)
    return cs.label if cs else None


# --- Public functions for other modules -------------------------------------------------------


async def record_public_complaint(
    db: AsyncSession,
    *,
    complainant_name: str,
    description: str,
    phone: str | None = None,
    email: str | None = None,
) -> int:
    """Store a complaint submitted from the public website (for the CMS module): plain text,
    validated by the caller, rendered escaped by the admin UI. Status ``open``; the date is
    today in the school timezone. Audited without an actor; **the caller commits**."""
    complaint = FrontOfficeComplaint(
        complainant_name=complainant_name.strip()[:150] or "Website visitor",
        description=description.strip()[:5000] or None,
        phone=(phone or "").strip()[:30] or None,
        email=(email or "").strip()[:255] or None,
        complaint_date=await school_today(db),
        status=ComplaintStatus.OPEN,
        note="Submitted from the public website",
    )
    db.add(complaint)
    await db.flush()
    await audit.record(
        db, None, "create", "front_office_complaint", complaint.id, {"source": "website"}
    )
    return complaint.id
