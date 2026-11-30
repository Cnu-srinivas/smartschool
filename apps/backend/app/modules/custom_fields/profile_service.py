"""Student profile self-service (portal) and the staff approval queue.

Rules:
- the portal user must own the student (``ensure_student_access``: a student only themself, a
  parent only their linked children), else 404;
- the panel (student / parent) must be switched on and every submitted key must be in that
  panel's editable list and not hidden by System Fields, else 403 / 422;
- values are validated with the same schemas as the admin form (``StudentUpdate`` /
  ``GuardianUpdate`` / custom-field definitions) before anything is stored;
- with "requires approval" a change request is queued (one pending request per student, 409
  otherwise); without it the change is applied at once. Approval re-validates and applies
  through the students service, which audits the update;
- guardian fields change the shared family record (siblings see the change too).
"""

from __future__ import annotations

from typing import Any

from pydantic import ValidationError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import audit
from app.core.db import utcnow
from app.core.deps import CurrentUser
from app.core.errors import Conflict, NotFound, PermissionDenied, ValidationFailed
from app.core.ownership import ensure_student_access
from app.core.pagination import Page, PageParams, apply_sort, paginate
from app.modules.academic_years.models import AcademicYear
from app.modules.core_students.models import Guardian, Student
from app.modules.custom_fields import hooks
from app.modules.custom_fields import repository as repo
from app.modules.custom_fields import service as settings_service
from app.modules.custom_fields.models import (
    CustomFieldDefinition,
    CustomFieldEntity,
    CustomFieldProfileRequest,
    ProfileRequesterType,
    ProfileRequestStatus,
)
from app.modules.custom_fields.profile_fields import BY_KEY, CUSTOM_PREFIX, custom_key
from app.modules.custom_fields.schemas import (
    CustomFieldPortalValue,
    ProfileUpdatePortalEdit,
    ProfileUpdatePortalField,
    ProfileUpdatePortalInfo,
    ProfileUpdatePortalResult,
    ProfileUpdateRequestRead,
    ProfileUpdateReview,
)
from app.modules.custom_fields.validation import MISSING, clean_value, is_empty
from app.modules.students import repository as students_repo
from app.modules.students import service as students_service
from app.modules.students.schemas import GuardianUpdate, StudentUpdate
from app.modules.users.models import User, UserType

SORTABLE = {
    "created_at": CustomFieldProfileRequest.created_at,
    "status": CustomFieldProfileRequest.status,
}


# --- Read models ------------------------------------------------------------------------------


async def _user_label(db: AsyncSession, user_id: int | None) -> str | None:
    if user_id is None:
        return None
    user = await db.get(User, user_id)
    return user.username if user else None


async def request_read(
    db: AsyncSession, row: CustomFieldProfileRequest, year: AcademicYear | None = None
) -> ProfileUpdateRequestRead:
    student = await db.get(Student, row.student_id)
    if student is None:  # pragma: no cover - FK
        raise NotFound("Student not found")
    enrollment = await students_repo.enrollment_for(db, student.id, year.id) if year else None
    return ProfileUpdateRequestRead(
        id=row.id,
        student_id=student.id,
        student_name=student.full_name,
        admission_no=student.admission_no,
        class_section_label=enrollment.class_section.label if enrollment else None,
        requested_by_user_id=row.requested_by_user_id,
        requested_by=await _user_label(db, row.requested_by_user_id) or "",
        requester_type=row.requester_type,
        status=row.status,
        changes=row.changes or {},
        reviewed_by=await _user_label(db, row.reviewed_by_user_id),
        reviewed_at=row.reviewed_at,
        review_note=row.review_note,
        created_at=row.created_at,
    )


# --- Current values ---------------------------------------------------------------------------


def _panel(current: CurrentUser) -> ProfileRequesterType:
    return (
        ProfileRequesterType.STUDENT
        if current.user_type is UserType.STUDENT
        else ProfileRequesterType.PARENT
    )


async def _student_definitions(db: AsyncSession) -> dict[str, CustomFieldDefinition]:
    return {d.key: d for d in await hooks.definitions(db, CustomFieldEntity.STUDENT) if d.is_active}


def _current_value(
    key: str, student: Student, guardian: Guardian | None, custom: dict[str, Any]
) -> Any:
    ck = custom_key(key)
    if ck is not None:
        return custom.get(ck)
    field = BY_KEY[key]
    owner = student if field.target == "student" else guardian
    return audit.snapshot(owner, [key])[key] if owner is not None else None


async def _allowed_keys(
    db: AsyncSession, panel: ProfileRequesterType
) -> tuple[bool, bool, list[str]]:
    settings = await settings_service.profile_settings_row(db)
    enabled = (
        settings.student_enabled
        if panel is ProfileRequesterType.STUDENT
        else settings.parent_enabled
    )
    wanted = (
        settings.student_fields if panel is ProfileRequesterType.STUDENT else settings.parent_fields
    )
    available = {f.key for f in await settings_service.available_profile_fields(db) if f.available}
    keys = [k for k in wanted or [] if k in available]
    return enabled, settings.requires_approval, keys


async def portal_values(db: AsyncSession, student: Student) -> list[CustomFieldPortalValue]:
    """Custom fields flagged ``visible_on_portal`` that have a value."""
    custom = student.custom_fields or {}
    return [
        CustomFieldPortalValue(
            key=d.key, label=d.label, field_type=d.field_type, value=custom[d.key]
        )
        for d in (await _student_definitions(db)).values()
        if d.visible_on_portal and not is_empty(custom.get(d.key))
    ]


async def portal_info(
    db: AsyncSession, current: CurrentUser, student_id: int, year: AcademicYear | None
) -> ProfileUpdatePortalInfo:
    await ensure_student_access(db, current, student_id)
    student = await students_service.get_student_or_404(db, student_id)
    guardian = await students_repo.primary_guardian(db, student.id)
    enabled, approval, keys = await _allowed_keys(db, _panel(current))
    defs = await _student_definitions(db)
    custom = student.custom_fields or {}
    fields: list[ProfileUpdatePortalField] = []
    for key in keys:
        ck = custom_key(key)
        if ck is not None:
            d = defs.get(ck)
            if d is None:
                continue
            fields.append(
                ProfileUpdatePortalField(
                    key=key, target="custom", group="custom", label=d.label,
                    field_type=d.field_type, options=list(d.options or []),
                    is_required=d.is_required, value=custom.get(ck),
                )
            )  # fmt: skip
        elif BY_KEY[key].target == "student" or guardian is not None:
            f = BY_KEY[key]
            fields.append(
                ProfileUpdatePortalField(
                    key=key, target=f.target, group=f.group,
                    value=_current_value(key, student, guardian, custom),
                )
            )  # fmt: skip
    pending = await repo.pending_request(db, student.id)
    last = await repo.last_request(db, student.id)
    await db.commit()
    return ProfileUpdatePortalInfo(
        can_edit=enabled and bool(fields),
        requires_approval=approval,
        fields=fields if enabled else [],
        pending_request=await request_read(db, pending, year) if pending else None,
        last_request=await request_read(db, last, year) if last else None,
        custom_fields=await portal_values(db, student),
    )


# --- Validation -------------------------------------------------------------------------------


def _errors_from(exc: ValidationError, prefix: str = "") -> list[dict[str, Any]]:
    out = []
    for err in exc.errors():
        loc = [str(p) for p in err.get("loc", ())]
        key = f"{prefix}{loc[0]}" if loc else "fields"
        out.append(
            {"loc": ["body", "fields", key], "msg": err.get("msg", ""), "type": err.get("type", "")}
        )
    return out


async def compute_changes(
    db: AsyncSession,
    student: Student,
    guardian: Guardian | None,
    values: dict[str, Any],
) -> dict[str, dict[str, Any]]:
    """Validate the submitted values and return ``{key: {"from", "to"}}`` for real changes."""
    custom = dict(student.custom_fields or {})
    defs = await _student_definitions(db)
    student_part = {
        k: v for k, v in values.items() if k in BY_KEY and BY_KEY[k].target == "student"
    }
    guardian_part = {
        k: v for k, v in values.items() if k in BY_KEY and BY_KEY[k].target == "guardian"
    }
    errors: list[dict[str, Any]] = []
    normalised: dict[str, Any] = {}
    try:
        normalised.update(
            StudentUpdate.model_validate(student_part).model_dump(mode="json", exclude_unset=True)
        )
    except ValidationError as exc:
        errors.extend(_errors_from(exc))
    if guardian_part:
        if guardian is None:
            errors.append(
                {"loc": ["body", "fields", next(iter(guardian_part))],
                 "msg": "No family record is linked", "type": "value_error"}
            )  # fmt: skip
        else:
            try:
                normalised.update(
                    GuardianUpdate.model_validate(guardian_part).model_dump(
                        mode="json", exclude_unset=True
                    )
                )
            except ValidationError as exc:
                errors.extend(_errors_from(exc))
    for key, raw in values.items():
        ck = custom_key(key)
        if ck is None:
            continue
        defn = defs.get(ck)
        if defn is None:
            errors.append(
                {"loc": ["body", "fields", key], "msg": "Unknown field", "type": "value_error"}
            )
            continue
        try:
            value = clean_value(hooks.spec_of(defn), raw)
        except ValueError as exc:
            errors.append({"loc": ["body", "fields", key], "msg": str(exc), "type": "value_error"})
            continue
        if value is MISSING and defn.is_required:
            errors.append(
                {"loc": ["body", "fields", key], "msg": "This field is required", "type": "missing"}
            )
            continue
        normalised[key] = None if value is MISSING else value
    for key in students_service.REQUIRED_ON_UPDATE:
        if key in normalised and is_empty(normalised[key]):
            errors.append(
                {"loc": ["body", "fields", key], "msg": "This field is required", "type": "missing"}
            )
    try:
        await hooks.check_update(
            db, CustomFieldEntity.STUDENT, {k: v for k, v in normalised.items() if k in BY_KEY}
        )
    except ValidationFailed as exc:
        errors.extend({**e, "loc": ["body", "fields", e["loc"][-1]]} for e in exc.details or [])
    if errors:
        raise ValidationFailed("Some fields are invalid", details=errors)
    changes: dict[str, dict[str, Any]] = {}
    for key, new in normalised.items():
        old = _current_value(key, student, guardian, custom)
        if is_empty(old) and is_empty(new):
            continue
        if old != new:
            changes[key] = {"from": old, "to": new}
    return changes


async def _precheck(
    db: AsyncSession, student: Student, guardian: Guardian | None, changes: dict[str, Any]
) -> None:
    """Rules the students service enforces after its first commit; checked up front so a
    combined student + family change is applied all-or-nothing."""
    email = changes.get("email", {}).get("to")
    if email and await students_repo.student_email_taken(db, email, student.id):
        raise Conflict("Another student uses this email", details={"field": "email"})
    if guardian is not None and any(
        k in changes for k in ("guardian_name", "father_name", "mother_name")
    ):
        names = {k: changes[k]["to"] if k in changes else getattr(guardian, k)
                 for k in ("guardian_name", "father_name", "mother_name")}  # fmt: skip
        if not any(names.values()):
            raise ValidationFailed(
                "Enter at least the guardian, father or mother name",
                details=[{"loc": ["body", "fields", "guardian_name"],
                          "msg": "Enter at least the guardian, father or mother name",
                          "type": "value_error"}],
            )  # fmt: skip


async def apply_changes(
    db: AsyncSession,
    actor: CurrentUser,
    student: Student,
    year: AcademicYear,
    changes: dict[str, dict[str, Any]],
) -> None:
    """Write through the students service (audited there); it commits."""
    guardian = await students_repo.primary_guardian(db, student.id)
    await _precheck(db, student, guardian, changes)
    to = {k: v["to"] for k, v in changes.items()}
    guardian_part = {k: v for k, v in to.items() if k in BY_KEY and BY_KEY[k].target == "guardian"}
    student_part: dict[str, Any] = {
        k: v for k, v in to.items() if k in BY_KEY and BY_KEY[k].target == "student"
    }
    custom_part = {custom_key(k): v for k, v in to.items() if k.startswith(CUSTOM_PREFIX)}
    if custom_part:
        merged = dict(student.custom_fields or {})
        for key, value in custom_part.items():
            assert key is not None  # noqa: S101 - filtered by prefix
            if is_empty(value):
                merged.pop(key, None)
            else:
                merged[key] = value
        student_part["custom_fields"] = merged
    try:
        student_update = StudentUpdate.model_validate(student_part)
        guardian_update = GuardianUpdate.model_validate(guardian_part)
    except ValidationError as exc:
        raise ValidationFailed(
            "The requested values are no longer valid", details=_errors_from(exc)
        ) from exc
    if guardian_part:
        if guardian is None:
            raise ValidationFailed("No family record is linked to this student")
        await students_service.update_guardian(db, actor, guardian.id, year, guardian_update)
    if student_part:
        await students_service.update_student(db, actor, student.id, year, student_update)


# --- Portal submit / cancel -------------------------------------------------------------------


async def portal_submit(
    db: AsyncSession,
    current: CurrentUser,
    student_id: int,
    year: AcademicYear,
    data: ProfileUpdatePortalEdit,
) -> ProfileUpdatePortalResult:
    await ensure_student_access(db, current, student_id)
    panel = _panel(current)
    enabled, approval, keys = await _allowed_keys(db, panel)
    if not enabled:
        raise PermissionDenied("Profile editing is not enabled", code="profile_edit_disabled")
    not_allowed = [k for k in data.fields if k not in keys]
    if not_allowed:
        raise ValidationFailed(
            "Some fields cannot be edited",
            code="field_not_editable",
            details=[
                {
                    "loc": ["body", "fields", k],
                    "msg": "This field cannot be edited",
                    "type": "value_error",
                }
                for k in not_allowed
            ],
        )
    student = await students_service.get_student_or_404(db, student_id)
    if approval and await repo.pending_request(db, student.id) is not None:
        raise Conflict(
            "A profile change is already waiting for approval", code="pending_request_exists"
        )
    guardian = await students_repo.primary_guardian(db, student.id)
    changes = await compute_changes(db, student, guardian, dict(data.fields))
    if not changes:
        raise ValidationFailed("Nothing changed", code="no_changes")
    if not approval:
        await apply_changes(db, current, student, year, changes)
        return ProfileUpdatePortalResult(status="applied")
    await _precheck(db, student, guardian, changes)
    row = CustomFieldProfileRequest(
        student_id=student.id,
        requested_by_user_id=current.id,
        requester_type=panel,
        status=ProfileRequestStatus.PENDING,
        changes=changes,
    )
    db.add(row)
    await db.flush()
    await audit.record(
        db, current, "create", "student_profile_request", row.id,
        {"student_id": student.id, "fields": sorted(changes)},
    )  # fmt: skip
    await db.commit()
    return ProfileUpdatePortalResult(status="pending", request=await request_read(db, row, year))


async def portal_cancel(
    db: AsyncSession, current: CurrentUser, student_id: int, request_id: int, year: AcademicYear
) -> ProfileUpdateRequestRead:
    await ensure_student_access(db, current, student_id)
    row = await repo.request_for_update(db, request_id)
    if row is None or row.student_id != student_id:
        raise NotFound("Request not found")
    if row.status is not ProfileRequestStatus.PENDING:
        raise Conflict("Only a pending request can be cancelled", code="not_pending")
    row.status = ProfileRequestStatus.CANCELLED
    row.reviewed_at = utcnow()
    await audit.record(db, current, "cancel", "student_profile_request", row.id, {})
    await db.commit()
    return await request_read(db, row, year)


# --- Staff queue ------------------------------------------------------------------------------


async def list_requests(
    db: AsyncSession,
    params: PageParams,
    year: AcademicYear,
    status: ProfileRequestStatus | None,
    student_id: int | None,
) -> Page[ProfileUpdateRequestRead]:
    stmt = apply_sort(
        repo.requests_stmt(status, student_id),
        params.sort,
        SORTABLE,
        [CustomFieldProfileRequest.created_at.desc(), CustomFieldProfileRequest.id.desc()],
    )
    rows, total = await paginate(db, stmt, params)
    return Page[ProfileUpdateRequestRead](
        items=[await request_read(db, r, year) for r in rows],
        total=total,
        page=params.page,
        size=params.size,
    )


async def read_request(
    db: AsyncSession, request_id: int, year: AcademicYear
) -> ProfileUpdateRequestRead:
    row = await db.get(CustomFieldProfileRequest, request_id)
    if row is None:
        raise NotFound("Request not found")
    return await request_read(db, row, year)


async def _pending_or_error(db: AsyncSession, request_id: int) -> CustomFieldProfileRequest:
    row = await repo.request_for_update(db, request_id)
    if row is None:
        raise NotFound("Request not found")
    if row.status is not ProfileRequestStatus.PENDING:
        raise Conflict("The request has already been reviewed", code="not_pending")
    return row


async def approve_request(
    db: AsyncSession,
    actor: CurrentUser,
    request_id: int,
    year: AcademicYear,
    data: ProfileUpdateReview,
) -> ProfileUpdateRequestRead:
    row = await _pending_or_error(db, request_id)
    student = await students_service.get_student_or_404(db, row.student_id)
    row.status = ProfileRequestStatus.APPROVED
    row.reviewed_by_user_id = actor.id
    row.reviewed_at = utcnow()
    row.review_note = data.note
    await audit.record(db, actor, "approve", "student_profile_request", row.id, {"note": data.note})
    await apply_changes(db, actor, student, year, row.changes or {})
    await db.commit()
    return await request_read(db, row, year)


async def reject_request(
    db: AsyncSession,
    actor: CurrentUser,
    request_id: int,
    year: AcademicYear,
    data: ProfileUpdateReview,
) -> ProfileUpdateRequestRead:
    row = await _pending_or_error(db, request_id)
    row.status = ProfileRequestStatus.REJECTED
    row.reviewed_by_user_id = actor.id
    row.reviewed_at = utcnow()
    row.review_note = data.note
    await audit.record(db, actor, "reject", "student_profile_request", row.id, {"note": data.note})
    await db.commit()
    return await request_read(db, row, year)
