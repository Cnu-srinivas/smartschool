"""Online admission: public submission + status check, admin review, approve / reject.

Legacy quirks fixed (docs/20 §9, §12 and ACA-31/32):
- the public endpoints are rate-limited per IP and closed unless the module is enabled
  and the form is open; uploads are validated (extension + sniffed content + size);
- the status check needs the reference number **and** the date of birth, and answers the
  same 404 for "unknown reference" and "wrong date" (no enumeration);
- the reference number is random (10 characters, not 6 guessable digits);
- approving is one transaction: student + family + enrollment + logins, and the
  application is locked (``FOR UPDATE``) so it cannot be converted twice;
- credentials are shown once; "send credentials" emails a set-password link
  (communications ``login_credential``), and ``student_admission`` is notified.
"""

from __future__ import annotations

import secrets
from dataclasses import dataclass
from typing import Any

from fastapi import UploadFile
from pydantic import ValidationError
from sqlalchemy import func, or_, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import audit
from app.core.db import utcnow
from app.core.deps import CurrentUser, resolve_academic_year
from app.core.errors import Conflict, NotFound, RateLimited, ValidationFailed
from app.core.logging import get_request_context
from app.core.pagination import Page, PageParams, apply_sort, like_pattern, paginate
from app.core.rate_limit import RateLimiter
from app.core.storage import FileKind, Storage
from app.modules.academic_years.models import AcademicYear
from app.modules.academics import repository as academics_repo
from app.modules.admissions.models import (
    AdmissionStatus,
    OnlineAdmission,
    OnlineAdmissionDocument,
    OnlineAdmissionSettings,
)
from app.modules.admissions.schemas import (
    CONFIGURABLE_FIELDS,
    AdmissionDocumentRead,
    AdmissionListItem,
    AdmissionRead,
    AdmissionSettingsRead,
    AdmissionSettingsUpdate,
    ApplicationFields,
    ApplicationSubmit,
    ApplicationUpdate,
    ApproveRequest,
    ApproveResult,
    FieldMode,
    PublicForm,
    PublicStatus,
    RejectRequest,
    StatusCheck,
    SubmitResult,
)
from app.modules.core_academics.models import ClassSection
from app.modules.core_students.models import Student
from app.modules.files import repository as files_repo
from app.modules.files import service as file_service
from app.modules.settings import service as settings_service
from app.modules.students import repository as students_repo
from app.modules.students import service as students_service
from app.modules.students.models import StudentCategory, StudentDocument
from app.modules.students.schemas import GuardianInput, NamedRef, StudentCreate
from app.modules.users.models import User
from app.workers.queue import JobQueue

SUBMIT_LIMIT = (5, 3600)  # stored applications per IP per hour
ATTEMPT_LIMIT = (30, 3600)  # submissions (valid or not) per IP per hour
STATUS_LIMIT = (20, 900)  # status checks per IP per 15 minutes
_REF_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
APPLICANT_FIELDS = (
    "first_name", "middle_name", "last_name", "gender", "date_of_birth", "blood_group",
    "religion", "caste", "category_id", "mobile_no", "email", "current_address",
    "permanent_address", "city", "state", "postal_code", "national_id_no", "previous_school",
    "note",
)  # fmt: skip
GUARDIAN_FIELDS = (
    "father_name", "father_phone", "father_occupation", "mother_name", "mother_phone",
    "mother_occupation", "guardian_is", "guardian_name", "guardian_relation", "guardian_phone",
    "guardian_email", "guardian_occupation", "guardian_address",
)  # fmt: skip
NOT_FOUND_STATUS = "No application matches this reference number and date of birth"


# --- Settings ------------------------------------------------------------------------------


async def settings_row(db: AsyncSession) -> OnlineAdmissionSettings:
    stmt = select(OnlineAdmissionSettings).limit(1)
    row = (await db.execute(stmt)).scalar_one_or_none()
    if row is None:
        await db.execute(
            pg_insert(OnlineAdmissionSettings).values(singleton=True).on_conflict_do_nothing()
        )
        row = (await db.execute(stmt)).scalar_one()
    return row


def effective_fields(row: OnlineAdmissionSettings) -> dict[str, FieldMode]:
    stored = row.fields or {}
    return {k: FieldMode(stored.get(k, default)) for k, default in CONFIGURABLE_FIELDS.items()}


def _settings_read(row: OnlineAdmissionSettings) -> AdmissionSettingsRead:
    return AdmissionSettingsRead(
        is_open=row.is_open,
        academic_year_id=row.academic_year_id,
        instructions=row.instructions,
        terms=row.terms,
        fields=effective_fields(row),
        class_section_ids=list(row.class_section_ids or []),
        max_documents=row.max_documents,
    )


async def read_settings(db: AsyncSession) -> AdmissionSettingsRead:
    return _settings_read(await settings_row(db))


async def update_settings(
    db: AsyncSession, actor: CurrentUser, data: AdmissionSettingsUpdate
) -> AdmissionSettingsRead:
    row = await settings_row(db)
    changes = data.model_dump(exclude_unset=True)
    for key in ("is_open", "max_documents", "fields", "class_section_ids"):
        if key in changes and changes[key] is None:
            changes.pop(key)
    if changes.get("academic_year_id") is not None and (
        await db.get(AcademicYear, changes["academic_year_id"]) is None
    ):
        raise ValidationFailed("Academic year not found", details={"field": "academic_year_id"})
    if "class_section_ids" in changes:
        ids = list(dict.fromkeys(changes["class_section_ids"]))
        found = await academics_repo.get_class_sections(db, ids)
        missing = [i for i in ids if i not in found]
        if missing:
            raise ValidationFailed(
                "Class section not found",
                details={"field": "class_section_ids", "missing": missing},
            )
        changes["class_section_ids"] = ids
    if "fields" in changes:
        changes["fields"] = {
            **(row.fields or {}),
            **{k: v.value for k, v in changes["fields"].items()},
        }
    before = audit.snapshot(row, changes)
    for key, value in changes.items():
        setattr(row, key, value)
    await audit.record(
        db,
        actor,
        "update",
        "online_admission_settings",
        row.id,
        audit.diff(before, audit.snapshot(row, before)),
    )
    await db.commit()
    return _settings_read(row)


# --- Public ------------------------------------------------------------------------------


async def _target_year(db: AsyncSession, row: OnlineAdmissionSettings) -> AcademicYear | None:
    try:
        return await resolve_academic_year(db, row.academic_year_id)
    except (NotFound, ValidationFailed):
        return None


async def _offered_class_sections(
    db: AsyncSession, row: OnlineAdmissionSettings
) -> list[ClassSection]:
    stmt = academics_repo.class_section_options_stmt(None, None, True)
    rows = [r[0] for r in (await db.execute(stmt)).all()]
    wanted = set(row.class_section_ids or [])
    return [cs for cs in rows if not wanted or cs.id in wanted]


async def _ensure_open(db: AsyncSession) -> tuple[OnlineAdmissionSettings, AcademicYear]:
    row = await settings_row(db)
    year = await _target_year(db, row)
    if not await settings_service.is_module_enabled(db, "online_admission"):
        raise NotFound("Online admission is not available")
    if not row.is_open or year is None:
        raise Conflict("Online admission is currently closed", code="admission_closed")
    return row, year


async def public_form(db: AsyncSession) -> PublicForm:
    if not await settings_service.is_module_enabled(db, "online_admission"):
        raise NotFound("Online admission is not available")
    row = await settings_row(db)
    year = await _target_year(db, row)
    fields = effective_fields(row)
    categories: list[NamedRef] = []
    if fields["category_id"] is not FieldMode.HIDDEN:
        stmt = (
            select(StudentCategory)
            .where(StudentCategory.deleted_at.is_(None), StudentCategory.is_active.is_(True))
            .order_by(StudentCategory.name)
        )
        categories = [NamedRef(id=c.id, name=c.name) for c in (await db.execute(stmt)).scalars()]
    return PublicForm(
        is_open=row.is_open and year is not None,
        academic_year=NamedRef(id=year.id, name=year.name) if year else None,
        instructions=row.instructions,
        terms=row.terms,
        fields=fields,
        class_sections=[
            NamedRef(id=cs.id, name=cs.label) for cs in await _offered_class_sections(db, row)
        ],
        categories=categories,
        max_documents=row.max_documents if fields["documents"] is not FieldMode.HIDDEN else 0,
    )


def _client_ip() -> str:
    return get_request_context().client_ip or "unknown"


async def _new_reference(db: AsyncSession) -> str:
    while True:
        ref = "".join(secrets.choice(_REF_ALPHABET) for _ in range(10))
        stmt = select(OnlineAdmission.id).where(OnlineAdmission.reference_no == ref)
        if (await db.execute(stmt)).first() is None:
            return ref


def _parse_application(raw: str) -> ApplicationSubmit:
    try:
        return ApplicationSubmit.model_validate_json(raw)
    except ValidationError as exc:
        details = [
            {"loc": ["body", *err["loc"]], "msg": err["msg"], "type": err["type"]}
            for err in exc.errors()
        ]
        raise ValidationFailed("Please correct the highlighted fields", details=details) from exc


async def submit(
    db: AsyncSession,
    storage: Storage,
    limiter: RateLimiter,
    queue: JobQueue | None,
    raw: str,
    photo: UploadFile | None,
    documents: list[UploadFile],
) -> SubmitResult:
    ip = _client_ip()
    await limiter.enforce(f"admission:attempt:{ip}", *ATTEMPT_LIMIT)
    quota = await limiter.peek(f"admission:submit:{ip}", *SUBMIT_LIMIT)
    if not quota.allowed:
        raise RateLimited(retry_after=quota.retry_after)
    row, year = await _ensure_open(db)
    data = _parse_application(raw)
    fields = effective_fields(row)
    problems: list[dict[str, Any]] = []
    if not data.accept_terms:
        problems.append(
            {"loc": ["body", "accept_terms"], "msg": "You must accept the terms", "type": "terms"}
        )
    values = data.model_dump(exclude={"accept_terms", "website"})
    for key, mode in fields.items():
        if key in ("photo", "documents"):
            continue
        if mode is FieldMode.HIDDEN:
            values[key] = None
        elif mode is FieldMode.REQUIRED and values.get(key) in (None, ""):
            problems.append({"loc": ["body", key], "msg": "Field required", "type": "missing"})
    if not (values.get("guardian_name") or values.get("father_name") or values.get("mother_name")):
        problems.append(
            {
                "loc": ["body", "guardian_name"],
                "msg": "Enter a parent or guardian name",
                "type": "missing",
            }
        )
    offered = {cs.id for cs in await _offered_class_sections(db, row)}
    if data.class_section_id not in offered:
        problems.append(
            {"loc": ["body", "class_section_id"], "msg": "This class is not open", "type": "value"}
        )
    if values.get("category_id") is not None:
        category = await students_repo.get_lookup(db, StudentCategory, values["category_id"])
        if category is None or not category.is_active:
            problems.append(
                {"loc": ["body", "category_id"], "msg": "Unknown category", "type": "value"}
            )
    real_docs = [d for d in documents if d.filename]
    has_photo = photo is not None and bool(photo.filename)
    if fields["photo"] is FieldMode.REQUIRED and not has_photo:
        problems.append({"loc": ["body", "photo"], "msg": "A photo is required", "type": "missing"})
    if fields["documents"] is FieldMode.REQUIRED and not real_docs:
        problems.append(
            {"loc": ["body", "documents"], "msg": "Documents are required", "type": "missing"}
        )
    doc_limit = 0 if fields["documents"] is FieldMode.HIDDEN else row.max_documents
    if len(real_docs) > doc_limit:
        problems.append(
            {
                "loc": ["body", "documents"],
                "msg": f"At most {doc_limit} documents",
                "type": "too_many",
            }
        )
    if problems:
        raise ValidationFailed("Please correct the highlighted fields", details=problems)
    if data.website:  # honeypot: pretend success, store nothing
        return SubmitResult(
            reference_no=await _new_reference(db),
            status=AdmissionStatus.SUBMITTED,
            submitted_at=utcnow(),
        )

    for key in ("email", "guardian_email"):
        if values.get(key) is not None:
            values[key] = str(values[key])
    photo_id = None
    if has_photo and fields["photo"] is not FieldMode.HIDDEN:
        assert photo is not None  # noqa: S101
        stored = await file_service.save_upload(
            db, storage, None, photo, kind=FileKind.IMAGE, category="admission_photo"
        )
        photo_id = stored.id
    stored_docs: list[tuple[str, int]] = []
    for upload in real_docs:  # validate + store every file before creating the record
        stored = await file_service.save_upload(
            db, storage, None, upload, kind=FileKind.ANY, category="admission_document"
        )
        title = (upload.filename or "Document").rsplit(".", 1)[0][:200] or "Document"
        stored_docs.append((title, stored.id))
    application = OnlineAdmission(
        reference_no=await _new_reference(db),
        status=AdmissionStatus.SUBMITTED,
        academic_year_id=year.id,
        photo_file_id=photo_id,
        custom_fields={},
        submitted_at=utcnow(),
        submitted_ip=ip[:64],
        **values,
    )
    db.add(application)
    await db.flush()
    for title, file_id in stored_docs:
        db.add(OnlineAdmissionDocument(admission_id=application.id, title=title, file_id=file_id))
    await db.flush()
    await audit.record(
        db,
        None,
        "submit",
        "online_admission",
        application.id,
        {"reference_no": application.reference_no},
    )
    await db.commit()
    await limiter.record(f"admission:submit:{ip}", SUBMIT_LIMIT[1])
    recipient = application.guardian_email or application.email
    if queue is not None and recipient:
        await queue.enqueue(
            "send_email",
            to=[recipient],
            template="online_admission_submitted",
            context={
                "name": application.full_name,
                "reference_no": application.reference_no,
            },
        )
    return SubmitResult(
        reference_no=application.reference_no,
        status=application.status,
        submitted_at=application.submitted_at,
    )


async def check_status(db: AsyncSession, limiter: RateLimiter, data: StatusCheck) -> PublicStatus:
    await limiter.enforce(f"admission:status:{_client_ip()}", *STATUS_LIMIT)
    if not await settings_service.is_module_enabled(db, "online_admission"):
        raise NotFound("Online admission is not available")
    stmt = select(OnlineAdmission).where(
        func.upper(OnlineAdmission.reference_no) == data.reference_no.strip().upper(),
        OnlineAdmission.deleted_at.is_(None),
    )
    application = (await db.execute(stmt)).scalar_one_or_none()
    if application is None or application.date_of_birth != data.date_of_birth:
        raise NotFound(NOT_FOUND_STATUS)
    cs = await db.get(ClassSection, application.class_section_id)
    student = await db.get(Student, application.student_id) if application.student_id else None
    return PublicStatus(
        reference_no=application.reference_no,
        status=application.status,
        applicant_name=application.full_name,
        class_section=cs.label if cs else "",
        submitted_at=application.submitted_at,
        reviewed_at=application.reviewed_at,
        rejection_reason=application.rejection_reason
        if application.status is AdmissionStatus.REJECTED
        else None,
        admission_no=student.admission_no if student else None,
    )


# --- Admin ---------------------------------------------------------------------------------

SORTABLE = {
    "submitted_at": OnlineAdmission.submitted_at,
    "first_name": OnlineAdmission.first_name,
    "reference_no": OnlineAdmission.reference_no,
    "date_of_birth": OnlineAdmission.date_of_birth,
}


async def list_admissions(
    db: AsyncSession,
    params: PageParams,
    status: AdmissionStatus | None,
    class_section_id: int | None,
    academic_year_id: int | None,
) -> Page[AdmissionListItem]:
    stmt = select(OnlineAdmission).where(OnlineAdmission.deleted_at.is_(None))
    if status is not None:
        stmt = stmt.where(OnlineAdmission.status == status)
    if class_section_id is not None:
        stmt = stmt.where(OnlineAdmission.class_section_id == class_section_id)
    if academic_year_id is not None:
        stmt = stmt.where(OnlineAdmission.academic_year_id == academic_year_id)
    if params.search:
        pattern = like_pattern(params.search)
        name = func.concat_ws(
            " ", OnlineAdmission.first_name, OnlineAdmission.middle_name, OnlineAdmission.last_name
        )
        stmt = stmt.where(
            or_(
                OnlineAdmission.reference_no.ilike(pattern, escape="\\"),
                name.ilike(pattern, escape="\\"),
                OnlineAdmission.guardian_name.ilike(pattern, escape="\\"),
                OnlineAdmission.guardian_phone.ilike(pattern, escape="\\"),
                OnlineAdmission.email.ilike(pattern, escape="\\"),
                OnlineAdmission.guardian_email.ilike(pattern, escape="\\"),
            )
        )
    stmt = apply_sort(stmt, params.sort, SORTABLE, [OnlineAdmission.submitted_at.desc()])
    rows, total = await paginate(db, stmt, params)
    labels = await academics_repo.get_class_sections(db, {r.class_section_id for r in rows})
    items = [
        AdmissionListItem(
            id=r.id,
            reference_no=r.reference_no,
            status=r.status,
            full_name=r.full_name,
            gender=r.gender,
            date_of_birth=r.date_of_birth,
            class_section_id=r.class_section_id,
            class_section_label=labels[r.class_section_id].label
            if r.class_section_id in labels
            else "",
            guardian_name=r.guardian_name or r.father_name or r.mother_name,
            guardian_phone=r.guardian_phone or r.father_phone or r.mother_phone,
            email=r.email or r.guardian_email,
            submitted_at=r.submitted_at,
            student_id=r.student_id,
        )
        for r in rows
    ]
    return Page[AdmissionListItem](items=items, total=total, page=params.page, size=params.size)


async def _get_or_404(
    db: AsyncSession, admission_id: int, *, lock: bool = False
) -> OnlineAdmission:
    stmt = select(OnlineAdmission).where(
        OnlineAdmission.id == admission_id, OnlineAdmission.deleted_at.is_(None)
    )
    if lock:
        stmt = stmt.with_for_update()
    application = (await db.execute(stmt)).scalar_one_or_none()
    if application is None:
        raise NotFound("Application not found")
    return application


async def to_read(db: AsyncSession, a: OnlineAdmission) -> AdmissionRead:
    year = await db.get(AcademicYear, a.academic_year_id)
    cs = await db.get(ClassSection, a.class_section_id)
    category = await db.get(StudentCategory, a.category_id) if a.category_id else None
    reviewer = await db.get(User, a.reviewed_by_id) if a.reviewed_by_id else None
    stmt = select(OnlineAdmissionDocument).where(OnlineAdmissionDocument.admission_id == a.id)
    documents = []
    for doc in (await db.execute(stmt.order_by(OnlineAdmissionDocument.id))).scalars():
        file = await files_repo.get(db, doc.file_id)
        if file is None:
            continue
        documents.append(
            AdmissionDocumentRead(
                id=doc.id,
                title=doc.title,
                file_id=file.id,
                original_name=file.original_name,
                content_type=file.content_type,
                size_bytes=file.size_bytes,
                url=file_service.signed_url(file.id)[0],
            )
        )
    return AdmissionRead(
        **{f: getattr(a, f) for f in (*APPLICANT_FIELDS, *GUARDIAN_FIELDS) if f != "category_id"},
        id=a.id,
        reference_no=a.reference_no,
        status=a.status,
        academic_year=NamedRef(id=a.academic_year_id, name=year.name if year else ""),
        class_section=NamedRef(id=a.class_section_id, name=cs.label if cs else ""),
        full_name=a.full_name,
        category=NamedRef(id=category.id, name=category.name) if category else None,
        photo_url=file_service.signed_url(a.photo_file_id)[0] if a.photo_file_id else None,
        documents=documents,
        submitted_at=a.submitted_at,
        submitted_ip=a.submitted_ip,
        reviewed_at=a.reviewed_at,
        reviewed_by=reviewer.username if reviewer else None,
        rejection_reason=a.rejection_reason,
        student_id=a.student_id,
    )


async def read_admission(db: AsyncSession, admission_id: int) -> AdmissionRead:
    return await to_read(db, await _get_or_404(db, admission_id))


def _ensure_pending(application: OnlineAdmission) -> None:
    if application.status is not AdmissionStatus.SUBMITTED:
        raise Conflict(
            f"This application is already {application.status.value}", code="already_reviewed"
        )


async def update_admission(
    db: AsyncSession, actor: CurrentUser, admission_id: int, data: ApplicationUpdate
) -> AdmissionRead:
    application = await _get_or_404(db, admission_id, lock=True)
    _ensure_pending(application)
    changes = data.model_dump(exclude_unset=True)
    for key in ("class_section_id", "first_name", "gender", "date_of_birth", "guardian_is"):
        if key in changes and changes[key] is None:
            raise ValidationFailed(f"{key} cannot be empty", details={"field": key})
    if "class_section_id" in changes:
        await students_service.validate_class_section(db, changes["class_section_id"])
    if changes.get("category_id") is not None:
        category = await students_repo.get_lookup(db, StudentCategory, changes["category_id"])
        if category is None:
            raise ValidationFailed("Unknown category", details={"field": "category_id"})
    for key in ("email", "guardian_email"):
        if changes.get(key) is not None:
            changes[key] = str(changes[key])
    before = audit.snapshot(application, changes)
    for key, value in changes.items():
        setattr(application, key, value)
    await audit.record(
        db,
        actor,
        "update",
        "online_admission",
        application.id,
        audit.diff(before, audit.snapshot(application, before)),
    )
    await db.commit()
    return await to_read(db, application)


async def approve(
    db: AsyncSession,
    actor: CurrentUser,
    admission_id: int,
    data: ApproveRequest,
    queue: JobQueue | None,
) -> ApproveResult:
    application = await _get_or_404(db, admission_id, lock=True)
    _ensure_pending(application)
    year = await db.get(AcademicYear, application.academic_year_id)
    if year is None:  # pragma: no cover - FK
        raise NotFound("Academic year not found")
    guardian_values = {f: getattr(application, f) for f in GUARDIAN_FIELDS}
    payload: dict[str, Any] = {
        **{f: getattr(application, f) for f in APPLICANT_FIELDS},
        "admission_no": data.admission_no,
        "admission_date": data.admission_date or utcnow().date(),
        "class_section_id": data.class_section_id or application.class_section_id,
        "roll_no": data.roll_no,
        "create_student_login": data.create_student_login,
        "create_parent_login": data.create_parent_login,
        "send_credentials": data.send_credentials,
    }
    if data.guardian_id is not None:
        payload["guardian_id"] = data.guardian_id
    else:
        try:
            payload["guardian"] = GuardianInput.model_validate(guardian_values)
        except ValidationError as exc:
            raise ValidationFailed(
                "The application's guardian details are incomplete; edit them first",
                details=[{"loc": list(e["loc"]), "msg": e["msg"]} for e in exc.errors()],
            ) from exc
    try:
        create = StudentCreate.model_validate(payload)
    except ValidationError as exc:
        raise ValidationFailed(
            "The application cannot be converted; correct it first",
            details=[
                {"loc": list(e["loc"]), "msg": e["msg"], "type": e["type"]} for e in exc.errors()
            ],
        ) from exc
    student, credentials = await students_service.admit(db, actor, year, create, queue)
    student.photo_file_id = application.photo_file_id
    stmt = select(OnlineAdmissionDocument).where(
        OnlineAdmissionDocument.admission_id == application.id
    )
    for doc in (await db.execute(stmt)).scalars():
        db.add(
            StudentDocument(
                student_id=student.id, title=doc.title, file_id=doc.file_id, uploaded_by_id=actor.id
            )
        )
    application.status = AdmissionStatus.APPROVED
    application.student_id = student.id
    application.reviewed_by_id = actor.id
    application.reviewed_at = utcnow()
    await db.flush()
    await audit.record(
        db,
        actor,
        "approve",
        "online_admission",
        application.id,
        {"student_id": student.id, "admission_no": student.admission_no},
    )
    await db.commit()
    result = ApproveResult(
        admission=await to_read(db, application), student_id=student.id, credentials=credentials
    )
    await students_service.after_admission(db, actor, queue, student.id, year, credentials)
    return result


async def reject(
    db: AsyncSession, actor: CurrentUser, admission_id: int, data: RejectRequest
) -> AdmissionRead:
    application = await _get_or_404(db, admission_id, lock=True)
    _ensure_pending(application)
    application.status = AdmissionStatus.REJECTED
    application.rejection_reason = data.reason
    application.reviewed_by_id = actor.id
    application.reviewed_at = utcnow()
    await audit.record(
        db, actor, "reject", "online_admission", application.id, {"reason": data.reason}
    )
    await db.commit()
    return await to_read(db, application)


async def delete_admission(db: AsyncSession, actor: CurrentUser, admission_id: int) -> None:
    application = await _get_or_404(db, admission_id, lock=True)
    if application.status is AdmissionStatus.APPROVED:
        raise Conflict(
            "Approved applications are kept as the admission record", code="approved_kept"
        )
    application.soft_delete()
    await audit.record(
        db,
        actor,
        "delete",
        "online_admission",
        application.id,
        {"reference_no": application.reference_no},
    )
    await db.commit()


# --- Public helpers for other modules ----------------------------------------------------------


@dataclass(frozen=True, slots=True)
class ApplicationBrief:
    id: int
    reference_no: str
    status: AdmissionStatus
    student_id: int | None


async def create_staff_application(
    db: AsyncSession, actor: CurrentUser, data: ApplicationFields, *, source: str
) -> ApplicationBrief:
    """Create a ``submitted`` application on an applicant's behalf (e.g. a front-office
    enquiry being converted). It is staff-entered, so the public form's open/closed state,
    rate limits and field visibility do not apply; the online admission module must be on and
    the class-section active. The application is then reviewed (approve/reject) like any
    other. Flushes and audits; **the caller commits**."""
    if not await settings_service.is_module_enabled(db, "online_admission"):
        raise Conflict("Online admission is disabled", code="module_disabled")
    year = await _target_year(db, await settings_row(db)) or await resolve_academic_year(db, None)
    class_section = await db.get(ClassSection, data.class_section_id)
    problems: list[dict[str, Any]] = []
    if class_section is None or not class_section.is_active:
        problems.append(
            {"loc": ["body", "class_section_id"], "msg": "Unknown class-section", "type": "value"}
        )
    values = data.model_dump()
    if values.get("category_id") is not None:
        category = await students_repo.get_lookup(db, StudentCategory, values["category_id"])
        if category is None or not category.is_active:
            problems.append(
                {"loc": ["body", "category_id"], "msg": "Unknown category", "type": "value"}
            )
    if not (values.get("guardian_name") or values.get("father_name") or values.get("mother_name")):
        problems.append(
            {
                "loc": ["body", "guardian_name"],
                "msg": "Enter a parent or guardian name",
                "type": "missing",
            }
        )
    if problems:
        raise ValidationFailed("Please correct the highlighted fields", details=problems)
    for key in ("email", "guardian_email"):
        if values.get(key) is not None:
            values[key] = str(values[key])
    application = OnlineAdmission(
        reference_no=await _new_reference(db),
        status=AdmissionStatus.SUBMITTED,
        academic_year_id=year.id,
        custom_fields={},
        submitted_at=utcnow(),
        submitted_ip=None,
        **values,
    )
    db.add(application)
    await db.flush()
    await audit.record(
        db,
        actor,
        "create",
        "online_admission",
        application.id,
        {"reference_no": application.reference_no, "source": source},
    )
    return ApplicationBrief(
        id=application.id,
        reference_no=application.reference_no,
        status=application.status,
        student_id=application.student_id,
    )


async def application_briefs(db: AsyncSession, ids: list[int]) -> dict[int, ApplicationBrief]:
    """Reference number, status and resulting student of the given applications (deleted
    applications are left out)."""
    if not ids:
        return {}
    stmt = select(OnlineAdmission).where(
        OnlineAdmission.id.in_(set(ids)), OnlineAdmission.deleted_at.is_(None)
    )
    return {
        a.id: ApplicationBrief(
            id=a.id, reference_no=a.reference_no, status=a.status, student_id=a.student_id
        )
        for a in (await db.execute(stmt)).scalars()
    }


# --- Online admission report (used by the student_reports module) --------------------------


async def report_admissions(
    db: AsyncSession,
    params: PageParams,
    *,
    academic_year_id: int | None,
    class_section_id: int | None,
    status: AdmissionStatus | None,
    submitted_from: Any = None,
    submitted_to: Any = None,
) -> tuple[Page[AdmissionListItem], dict[str, int]]:
    """Applications filtered by year, class-section, status and submission date (inclusive),
    plus the per-status counts of the same filters (ignoring ``status``)."""
    base = select(OnlineAdmission).where(OnlineAdmission.deleted_at.is_(None))
    if academic_year_id is not None:
        base = base.where(OnlineAdmission.academic_year_id == academic_year_id)
    if class_section_id is not None:
        base = base.where(OnlineAdmission.class_section_id == class_section_id)
    if submitted_from is not None:
        base = base.where(func.date(OnlineAdmission.submitted_at) >= submitted_from)
    if submitted_to is not None:
        base = base.where(func.date(OnlineAdmission.submitted_at) <= submitted_to)
    counts = {s.value: 0 for s in AdmissionStatus}
    count_rows = await db.execute(
        select(OnlineAdmission.status, func.count())
        .where(OnlineAdmission.id.in_(base.with_only_columns(OnlineAdmission.id)))
        .group_by(OnlineAdmission.status)
    )
    for row_status, count in count_rows.all():
        counts[AdmissionStatus(row_status).value] = int(count)
    stmt = base if status is None else base.where(OnlineAdmission.status == status)
    stmt = apply_sort(stmt, params.sort, SORTABLE, [OnlineAdmission.submitted_at.desc()])
    rows, total = await paginate(db, stmt, params)
    labels = await academics_repo.get_class_sections(db, {r.class_section_id for r in rows})
    items = [
        AdmissionListItem(
            id=r.id,
            reference_no=r.reference_no,
            status=r.status,
            full_name=r.full_name,
            gender=r.gender,
            date_of_birth=r.date_of_birth,
            class_section_id=r.class_section_id,
            class_section_label=labels[r.class_section_id].label
            if r.class_section_id in labels
            else "",
            guardian_name=r.guardian_name or r.father_name or r.mother_name,
            guardian_phone=r.guardian_phone or r.father_phone or r.mother_phone,
            email=r.email or r.guardian_email,
            submitted_at=r.submitted_at,
            student_id=r.student_id,
        )
        for r in rows
    ]
    page = Page[AdmissionListItem](items=items, total=total, page=params.page, size=params.size)
    return page, counts
