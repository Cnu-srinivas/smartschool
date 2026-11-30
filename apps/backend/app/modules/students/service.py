"""Students: profile CRUD, guardians/siblings, lookups, disable/enable, bulk actions,
logins, photo, documents, timeline and the admission-number setting.

Rules (legacy quirks fixed, see docs/20 §12 and docs/fixes/04-academics.md):
- every action is permission-checked in the router; nothing trusts ids from the client
  without loading the owning student first;
- deletes are soft; history (enrollments, fees, attendance, ...) is never removed;
- lookups referenced by students cannot be deleted;
- admission numbers are generated under a row lock (no duplicates under concurrency);
- the parent link is only ``student_guardians`` (one source of truth; siblings share it).
"""

from __future__ import annotations

from datetime import date
from typing import Any

from fastapi import UploadFile
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import audit
from app.core.db import utcnow
from app.core.deps import CurrentUser
from app.core.errors import Conflict, NotFound, ValidationFailed
from app.core.pagination import Page, PageParams, apply_sort, paginate
from app.core.storage import FileKind, Storage
from app.modules.academic_years.models import AcademicYear
from app.modules.academics import repository as academics_repo
from app.modules.academics.guards import ensure_unreferenced
from app.modules.core_academics.models import ClassSection
from app.modules.core_staff.models import Gender
from app.modules.core_students.models import (
    Enrollment,
    EnrollmentStatus,
    Guardian,
    Student,
    StudentGuardian,
)
from app.modules.custom_fields import hooks as custom_field_hooks
from app.modules.files import repository as files_repo
from app.modules.files import service as file_service
from app.modules.students import accounts, notifications
from app.modules.students import repository as repo
from app.modules.students.models import (
    DisableReason,
    StudentCategory,
    StudentDocument,
    StudentHouse,
    StudentTimelineEntry,
)
from app.modules.students.schemas import (
    BulkDisable,
    BulkIds,
    BulkResult,
    ChildBrief,
    Credential,
    DisableRequest,
    DocumentRead,
    EnrollmentInfo,
    GuardianInput,
    GuardianRead,
    GuardianUpdate,
    LoginInfo,
    LookupRead,
    NamedRef,
    StudentCreate,
    StudentCreated,
    StudentListItem,
    StudentRead,
    StudentSettingsRead,
    StudentSettingsUpdate,
    StudentUpdate,
    TimelineRead,
    TimelineUpdate,
)
from app.modules.users.models import User
from app.workers.queue import JobQueue

PROFILE_FIELDS = (
    "admission_no", "admission_date", "first_name", "middle_name", "last_name", "gender",
    "date_of_birth", "blood_group", "religion", "caste", "category_id", "house_id", "mobile_no",
    "email", "current_address", "permanent_address", "city", "state", "postal_code",
    "national_id_no", "local_id_no", "is_rte", "previous_school", "height_cm", "weight_kg",
    "measurement_date", "bank_account_no", "bank_name", "bank_ifsc", "note", "custom_fields",
)  # fmt: skip
GUARDIAN_FIELDS = (
    "father_name", "father_phone", "father_occupation", "mother_name", "mother_phone",
    "mother_occupation", "guardian_is", "guardian_name", "guardian_relation", "guardian_phone",
    "guardian_email", "guardian_occupation", "guardian_address",
)  # fmt: skip
REQUIRED_ON_UPDATE = ("admission_no", "first_name", "gender", "date_of_birth", "is_rte")


# =========================================================================================
# Lookups: categories, houses, disable reasons (same shape)
# =========================================================================================

LOOKUPS: dict[str, tuple[Any, str]] = {
    "student_category": (StudentCategory, "Student category"),
    "student_house": (StudentHouse, "House"),
    "disable_reason": (DisableReason, "Disable reason"),
}


async def list_lookup(
    db: AsyncSession, entity: str, params: PageParams, is_active: bool | None
) -> Page[LookupRead]:
    model, _ = LOOKUPS[entity]
    stmt = apply_sort(
        repo.lookup_stmt(model, params.search, is_active),
        params.sort,
        {"name": model.name, "id": model.id, "created_at": model.created_at},
        [model.name],
    )
    rows, total = await paginate(db, stmt, params)
    usage = await repo.lookup_usage(db, model, [r.id for r in rows])
    items = [
        LookupRead(
            id=r.id,
            name=r.name,
            description=getattr(r, "description", None),
            is_active=r.is_active,
            student_count=usage.get(r.id, 0),
        )
        for r in rows
    ]
    return Page[LookupRead](items=items, total=total, page=params.page, size=params.size)


async def _lookup_or_404(db: AsyncSession, entity: str, row_id: int) -> Any:
    model, label = LOOKUPS[entity]
    row = await repo.get_lookup(db, model, row_id)
    if row is None:
        raise NotFound(f"{label} not found")
    return row


async def read_lookup(db: AsyncSession, entity: str, row_id: int) -> LookupRead:
    model, _ = LOOKUPS[entity]
    row = await _lookup_or_404(db, entity, row_id)
    usage = await repo.lookup_usage(db, model, [row.id])
    return LookupRead(
        id=row.id,
        name=row.name,
        description=getattr(row, "description", None),
        is_active=row.is_active,
        student_count=usage.get(row.id, 0),
    )


async def create_lookup(db: AsyncSession, actor: CurrentUser, entity: str, data: Any) -> LookupRead:
    model, label = LOOKUPS[entity]
    if await repo.lookup_name_taken(db, model, data.name):
        raise Conflict(f"{label} '{data.name}' already exists", details={"field": "name"})
    row = model(**data.model_dump())
    db.add(row)
    await db.flush()
    await audit.record(db, actor, "create", entity, row.id, data.model_dump())
    await db.commit()
    return await read_lookup(db, entity, row.id)


async def update_lookup(
    db: AsyncSession, actor: CurrentUser, entity: str, row_id: int, data: Any
) -> LookupRead:
    model, label = LOOKUPS[entity]
    row = await _lookup_or_404(db, entity, row_id)
    changes = data.model_dump(exclude_unset=True)
    for key in ("name", "is_active"):
        if key in changes and changes[key] is None:
            changes.pop(key)
    if "name" in changes and await repo.lookup_name_taken(db, model, changes["name"], row.id):
        raise Conflict(f"{label} '{changes['name']}' already exists", details={"field": "name"})
    before = audit.snapshot(row, changes)
    for key, value in changes.items():
        setattr(row, key, value)
    await audit.record(
        db, actor, "update", entity, row.id, audit.diff(before, audit.snapshot(row, before))
    )
    await db.commit()
    return await read_lookup(db, entity, row.id)


async def delete_lookup(db: AsyncSession, actor: CurrentUser, entity: str, row_id: int) -> None:
    model, label = LOOKUPS[entity]
    row = await _lookup_or_404(db, entity, row_id)
    used = (await repo.lookup_usage(db, model, [row.id])).get(row.id, 0)
    if used:
        raise Conflict(
            f"{label} '{row.name}' is used by {used} student(s) and cannot be deleted",
            code="in_use",
            details={"student_count": used},
        )
    await ensure_unreferenced(db, model, row.id, f"{label} '{row.name}' is in use")
    row.soft_delete()
    await audit.record(db, actor, "delete", entity, row.id, {"name": row.name})
    await db.commit()


# =========================================================================================
# Settings: admission numbers
# =========================================================================================


def format_admission_no(prefix: str, digits: int, value: int) -> str:
    return f"{prefix}{value:0{digits}d}"


async def read_settings(db: AsyncSession) -> StudentSettingsRead:
    row = await repo.settings_row(db)
    read = StudentSettingsRead.model_validate(row)
    if row.auto_admission_no:
        read.next_admission_no_preview = format_admission_no(
            row.admission_no_prefix, row.admission_no_digits, row.admission_no_next
        )
    return read


async def update_settings(
    db: AsyncSession, actor: CurrentUser, data: StudentSettingsUpdate
) -> StudentSettingsRead:
    row = await repo.settings_row(db, for_update=True)
    changes = {k: v for k, v in data.model_dump(exclude_unset=True).items() if v is not None}
    before = audit.snapshot(row, changes)
    for key, value in changes.items():
        setattr(row, key, value)
    await audit.record(
        db,
        actor,
        "update",
        "student_settings",
        row.id,
        audit.diff(before, audit.snapshot(row, before)),
    )
    await db.commit()
    return await read_settings(db)


async def next_admission_no(db: AsyncSession) -> str:
    """Allocate the next free number. Holds the settings row lock until commit."""
    row = await repo.settings_row(db, for_update=True)
    value = row.admission_no_next
    while True:
        candidate = format_admission_no(row.admission_no_prefix, row.admission_no_digits, value)
        value += 1
        if not await repo.admission_no_taken(db, candidate):
            break
    row.admission_no_next = value
    return candidate


async def auto_admission_enabled(db: AsyncSession) -> bool:
    return (await repo.settings_row(db)).auto_admission_no


# =========================================================================================
# Read models
# =========================================================================================


def photo_url(file_id: int | None) -> str | None:
    return file_service.signed_url(file_id)[0] if file_id else None


def enrollment_info(enrollment: Enrollment, year_name: str | None = None) -> EnrollmentInfo:
    cs = enrollment.class_section
    return EnrollmentInfo(
        id=enrollment.id,
        academic_year_id=enrollment.academic_year_id,
        academic_year_name=year_name,
        class_section_id=cs.id,
        class_id=cs.class_id,
        section_id=cs.section_id,
        class_section_label=cs.label,
        roll_no=enrollment.roll_no,
        status=enrollment.status,
        enrolled_on=enrollment.enrolled_on,
        left_on=enrollment.left_on,
    )


def login_info(user: User | None) -> LoginInfo | None:
    if user is None:
        return None
    return LoginInfo(
        id=user.id,
        username=user.username,
        is_active=user.is_active,
        last_login_at=user.last_login_at,
    )


async def guardian_read(
    db: AsyncSession, guardian: Guardian, year_id: int | None = None
) -> GuardianRead:
    children = (await repo.guardian_children(db, [guardian.id]))[guardian.id]
    enrollments = (
        await repo.enrollments_for_year(db, year_id, [c.id for c in children]) if year_id else {}
    )
    read = GuardianRead.model_validate(guardian)
    read.children = [
        ChildBrief(
            id=c.id,
            admission_no=c.admission_no,
            full_name=c.full_name,
            is_active=c.is_active,
            class_section_label=enrollments[c.id].class_section.label
            if c.id in enrollments
            else None,
        )
        for c in children
    ]
    read.login = login_info(await repo.guardian_login(db, guardian.id))
    return read


async def _named(db: AsyncSession, model: Any, row_id: int | None) -> NamedRef | None:
    if row_id is None:
        return None
    row = await db.get(model, row_id)
    return NamedRef(id=row.id, name=row.name) if row is not None else None


async def to_read(db: AsyncSession, student: Student, year: AcademicYear | None) -> StudentRead:
    enrollment = await repo.enrollment_for(db, student.id, year.id) if year else None
    guardian = await repo.primary_guardian(db, student.id)
    return StudentRead(
        **{f: getattr(student, f) for f in PROFILE_FIELDS if not f.endswith("_id")},
        id=student.id,
        full_name=student.full_name,
        category=await _named(db, StudentCategory, student.category_id),
        house=await _named(db, StudentHouse, student.house_id),
        photo_file_id=student.photo_file_id,
        photo_url=photo_url(student.photo_file_id),
        is_active=student.is_active,
        disabled_at=student.disabled_at,
        disable_reason=await _named(db, DisableReason, student.disable_reason_id),
        disabled_note=student.disabled_reason,
        enrollment=enrollment_info(enrollment, year.name) if enrollment and year else None,
        guardian=await guardian_read(db, guardian, year.id if year else None) if guardian else None,
        login=login_info(await repo.student_login(db, student.id)),
        created_at=student.created_at,
        updated_at=student.updated_at,
    )


async def get_student_or_404(db: AsyncSession, student_id: int) -> Student:
    student = await repo.get_student(db, student_id)
    if student is None:
        raise NotFound("Student not found")
    return student


async def read_student(db: AsyncSession, student_id: int, year: AcademicYear) -> StudentRead:
    return await to_read(db, await get_student_or_404(db, student_id), year)


# =========================================================================================
# List
# =========================================================================================

SORTABLE = {
    "admission_no": Student.admission_no,
    "first_name": Student.first_name,
    "last_name": Student.last_name,
    "date_of_birth": Student.date_of_birth,
    "created_at": Student.created_at,
    "roll_no": Enrollment.roll_no,
    "disabled_at": Student.disabled_at,
}


async def list_students(
    db: AsyncSession,
    params: PageParams,
    year: AcademicYear,
    *,
    status: str,
    class_id: int | None = None,
    section_id: int | None = None,
    class_section_id: int | None = None,
    category_id: int | None = None,
    house_id: int | None = None,
    gender: Gender | None = None,
    guardian_id: int | None = None,
) -> Page[StudentListItem]:
    stmt = repo.list_stmt(
        year_id=year.id,
        search=params.search,
        status=status,
        class_id=class_id,
        section_id=section_id,
        class_section_id=class_section_id,
        category_id=category_id,
        house_id=house_id,
        gender=gender,
        guardian_id=guardian_id,
    )
    stmt = apply_sort(stmt, params.sort, SORTABLE, [Student.first_name, Student.id])
    rows, total = await paginate(db, stmt, params, scalars=False)
    items = [
        StudentListItem(
            id=s.id,
            admission_no=s.admission_no,
            full_name=s.full_name,
            first_name=s.first_name,
            last_name=s.last_name,
            gender=s.gender,
            date_of_birth=s.date_of_birth,
            mobile_no=s.mobile_no,
            email=s.email,
            photo_url=photo_url(s.photo_file_id),
            is_active=s.is_active,
            disabled_at=s.disabled_at,
            disable_reason=reason,
            category=category,
            house=house,
            guardian_name=g.display_name if g else None,
            guardian_phone=g.guardian_phone if g else None,
            enrollment_id=e.id if e else None,
            class_section_id=e.class_section_id if e else None,
            class_section_label=e.class_section.label if e else None,
            roll_no=e.roll_no if e else None,
        )
        for s, e, category, house, reason, g in rows
    ]
    return Page[StudentListItem](items=items, total=total, page=params.page, size=params.size)


# =========================================================================================
# Create / update / delete
# =========================================================================================


async def _validate_profile_refs(db: AsyncSession, changes: dict[str, Any]) -> None:
    for field, model, label in (
        ("category_id", StudentCategory, "Category"),
        ("house_id", StudentHouse, "House"),
    ):
        value = changes.get(field)
        if value is not None:
            row = await repo.get_lookup(db, model, value)
            if row is None or not row.is_active:
                raise ValidationFailed(f"{label} not found or inactive", details={"field": field})


async def validate_class_section(db: AsyncSession, cs_id: int) -> ClassSection:
    cs = await academics_repo.get_class_section(db, cs_id)
    if cs is None:
        raise ValidationFailed("Class section not found", details={"field": "class_section_id"})
    return cs


async def check_roll_no(
    db: AsyncSession, year_id: int, cs_id: int, roll_no: str | None, exclude_id: int | None = None
) -> None:
    if roll_no and await repo.roll_no_taken(db, year_id, cs_id, roll_no, exclude_id):
        raise Conflict(
            f"Roll number {roll_no} is already used in this class section",
            details={"field": "roll_no"},
        )


async def resolve_admission_no(db: AsyncSession, requested: str | None) -> str:
    if requested:
        if await repo.admission_no_taken(db, requested):
            raise Conflict(
                f"Admission number {requested} already exists", details={"field": "admission_no"}
            )
        return requested
    if not await auto_admission_enabled(db):
        raise ValidationFailed(
            "Admission number is required (automatic numbering is off)",
            details=[{"loc": ["body", "admission_no"], "msg": "Field required", "type": "missing"}],
        )
    return await next_admission_no(db)


def new_guardian(data: GuardianInput) -> Guardian:
    values = data.model_dump()
    if values.get("guardian_email") is not None:
        values["guardian_email"] = str(values["guardian_email"])
    return Guardian(**values)


async def admit(
    db: AsyncSession,
    actor: CurrentUser,
    year: AcademicYear,
    data: StudentCreate,
    queue: JobQueue | None,
) -> tuple[Student, list[Credential]]:
    """Create student + family link + enrollment (+ logins). The caller commits."""
    profile = data.model_dump(include=set(PROFILE_FIELDS) - {"admission_no"}, exclude_none=True)
    if data.email:
        profile["email"] = str(data.email)
        if await repo.student_email_taken(db, profile["email"]):
            raise Conflict("Another student uses this email", details={"field": "email"})
    await _validate_profile_refs(db, profile)
    cs = await validate_class_section(db, data.class_section_id)
    await check_roll_no(db, year.id, cs.id, data.roll_no)
    guardian: Guardian | None
    if data.guardian_id is not None:
        guardian = await repo.get_guardian(db, data.guardian_id)
        if guardian is None:
            raise ValidationFailed("Guardian not found", details={"field": "guardian_id"})
    else:
        assert data.guardian is not None  # noqa: S101 - enforced by the schema
        guardian = new_guardian(data.guardian)
        db.add(guardian)

    admission_no = await resolve_admission_no(db, data.admission_no)
    profile["custom_fields"] = await custom_field_hooks.clean_values(
        db, "student", profile.get("custom_fields")
    )
    student = Student(admission_no=admission_no, **profile)
    student.custom_fields = profile.get("custom_fields") or {}
    db.add(student)
    await db.flush()
    db.add(StudentGuardian(student_id=student.id, guardian_id=guardian.id, is_primary=True))
    db.add(
        Enrollment(
            student_id=student.id,
            academic_year_id=year.id,
            class_section_id=cs.id,
            roll_no=data.roll_no,
            enrolled_on=data.admission_date or date.today(),
        )
    )
    await db.flush()
    await audit.record(
        db,
        actor,
        "create",
        "student",
        student.id,
        {
            **audit.snapshot(student, PROFILE_FIELDS),
            "guardian_id": guardian.id,
            "class_section": cs.label,
            "year": year.name,
        },
    )
    credentials: list[Credential] = []
    send = data.send_credentials
    if data.create_student_login:
        credentials.append(await accounts.ensure_student_login(db, actor, student, send=send))
    if data.create_parent_login:
        credentials.append(
            await accounts.ensure_parent_login(db, actor, guardian, student, send=send)
        )
    return student, credentials


async def after_admission(
    db: AsyncSession,
    actor: CurrentUser,
    queue: JobQueue | None,
    student_id: int,
    year: AcademicYear,
    credentials: list[Credential],
) -> None:
    """Post-commit hooks of an admission (never raise): the ``student_admission``
    notification to the student and guardians, and set-password links for new logins
    when "send credentials" was ticked."""
    await accounts.send_credentials(db, queue, actor, credentials)
    await notifications.notify_admission(db, queue, actor, student_id, year)


async def create_student(
    db: AsyncSession,
    actor: CurrentUser,
    year: AcademicYear,
    data: StudentCreate,
    queue: JobQueue | None,
) -> StudentCreated:
    # Admin form: System Fields / custom-field "required" switches (online admission skips it).
    await custom_field_hooks.check_create(db, "student", data.model_dump())
    student, credentials = await admit(db, actor, year, data, queue)
    await db.commit()
    result = StudentCreated(student=await to_read(db, student, year), credentials=credentials)
    await after_admission(db, actor, queue, student.id, year, credentials)
    return result


async def update_student(
    db: AsyncSession, actor: CurrentUser, student_id: int, year: AcademicYear, data: StudentUpdate
) -> StudentRead:
    student = await get_student_or_404(db, student_id)
    changes = data.model_dump(exclude_unset=True)
    for key in REQUIRED_ON_UPDATE:
        if key in changes and changes[key] is None:
            raise ValidationFailed(f"{key} cannot be empty", details={"field": key})
    new_no = changes.get("admission_no")
    if (
        new_no
        and new_no != student.admission_no
        and await repo.admission_no_taken(db, new_no, student.id)
    ):
        raise Conflict(
            f"Admission number {new_no} already exists", details={"field": "admission_no"}
        )
    if changes.get("email"):
        changes["email"] = str(changes["email"])
        if await repo.student_email_taken(db, changes["email"], student.id):
            raise Conflict("Another student uses this email", details={"field": "email"})
    if "custom_fields" in changes and changes["custom_fields"] is None:
        changes["custom_fields"] = {}
    if "custom_fields" in changes:
        changes["custom_fields"] = await custom_field_hooks.clean_values(
            db, "student", changes["custom_fields"], existing=student.custom_fields
        )
    await custom_field_hooks.check_update(db, "student", changes)
    await _validate_profile_refs(db, changes)
    before = audit.snapshot(student, changes)
    for key, value in changes.items():
        setattr(student, key, value)
    await audit.record(
        db,
        actor,
        "update",
        "student",
        student.id,
        audit.diff(before, audit.snapshot(student, before)),
    )
    await db.commit()
    return await to_read(db, student, year)


async def _deactivate_logins_of(db: AsyncSession, student: Student) -> None:
    await accounts.deactivate_login(db, await repo.student_login(db, student.id), "student_deleted")
    for link in await repo.guardian_links(db, student.id):
        remaining = [
            c
            for c in (await repo.guardian_children(db, [link.guardian_id]))[link.guardian_id]
            if c.id != student.id
        ]
        if not remaining:
            await accounts.deactivate_login(
                db, await repo.guardian_login(db, link.guardian_id), "children_deleted"
            )


async def _soft_delete(db: AsyncSession, actor: CurrentUser, student: Student) -> None:
    await _deactivate_logins_of(db, student)
    student.soft_delete()
    await audit.record(
        db, actor, "delete", "student", student.id, {"admission_no": student.admission_no}
    )


async def delete_student(db: AsyncSession, actor: CurrentUser, student_id: int) -> None:
    student = await get_student_or_404(db, student_id)
    await _soft_delete(db, actor, student)
    await db.commit()


async def bulk_delete(db: AsyncSession, actor: CurrentUser, data: BulkIds) -> BulkResult:
    found = await repo.get_students(db, data.student_ids)
    for student in found.values():
        await _soft_delete(db, actor, student)
    await db.commit()
    return BulkResult(affected=len(found), skipped=[i for i in data.student_ids if i not in found])


# =========================================================================================
# Disable / enable
# =========================================================================================


async def _disable_reason(db: AsyncSession, reason_id: int | None) -> None:
    if reason_id is None:
        return
    reason = await repo.get_lookup(db, DisableReason, reason_id)
    if reason is None or not reason.is_active:
        raise ValidationFailed("Disable reason not found", details={"field": "disable_reason_id"})


def _apply_disable(student: Student, reason_id: int | None, note: str | None) -> None:
    student.is_active = False
    student.disabled_at = utcnow()
    student.disable_reason_id = reason_id
    student.disabled_reason = note


async def disable_student(
    db: AsyncSession, actor: CurrentUser, student_id: int, year: AcademicYear, data: DisableRequest
) -> StudentRead:
    student = await get_student_or_404(db, student_id)
    if not student.is_active:
        raise Conflict("This student is already disabled", code="already_disabled")
    await _disable_reason(db, data.disable_reason_id)
    _apply_disable(student, data.disable_reason_id, data.note)
    await audit.record(db, actor, "disable", "student", student.id, data.model_dump())
    await db.commit()
    return await to_read(db, student, year)


async def enable_student(
    db: AsyncSession, actor: CurrentUser, student_id: int, year: AcademicYear
) -> StudentRead:
    student = await get_student_or_404(db, student_id)
    if student.is_active:
        raise Conflict("This student is already active", code="already_active")
    previous = {"disable_reason_id": student.disable_reason_id, "note": student.disabled_reason}
    student.is_active = True
    student.disabled_at = None
    student.disable_reason_id = None
    student.disabled_reason = None
    await audit.record(db, actor, "enable", "student", student.id, {"previous": previous})
    await db.commit()
    return await to_read(db, student, year)


async def bulk_disable(db: AsyncSession, actor: CurrentUser, data: BulkDisable) -> BulkResult:
    await _disable_reason(db, data.disable_reason_id)
    found = await repo.get_students(db, data.student_ids)
    affected = 0
    skipped = [i for i in data.student_ids if i not in found]
    for student in found.values():
        if not student.is_active:
            skipped.append(student.id)
            continue
        _apply_disable(student, data.disable_reason_id, data.note)
        await audit.record(
            db,
            actor,
            "disable",
            "student",
            student.id,
            {"disable_reason_id": data.disable_reason_id, "note": data.note, "bulk": True},
        )
        affected += 1
    await db.commit()
    return BulkResult(affected=affected, skipped=skipped)


# =========================================================================================
# Guardians & siblings
# =========================================================================================


async def get_guardian_or_404(db: AsyncSession, guardian_id: int) -> Guardian:
    guardian = await repo.get_guardian(db, guardian_id)
    if guardian is None:
        raise NotFound("Guardian not found")
    return guardian


async def list_guardians(
    db: AsyncSession, params: PageParams, year: AcademicYear
) -> Page[GuardianRead]:
    rows, total = await paginate(db, repo.guardians_stmt(params.search), params)
    items = [await guardian_read(db, g, year.id) for g in rows]
    return Page[GuardianRead](items=items, total=total, page=params.page, size=params.size)


async def update_guardian(
    db: AsyncSession, actor: CurrentUser, guardian_id: int, year: AcademicYear, data: GuardianUpdate
) -> GuardianRead:
    guardian = await get_guardian_or_404(db, guardian_id)
    changes = data.model_dump(exclude_unset=True)
    if "guardian_is" in changes and changes["guardian_is"] is None:
        changes.pop("guardian_is")
    if changes.get("guardian_email") is not None:
        changes["guardian_email"] = str(changes["guardian_email"])
    before = audit.snapshot(guardian, changes)
    for key, value in changes.items():
        setattr(guardian, key, value)
    if not (guardian.guardian_name or guardian.father_name or guardian.mother_name):
        raise ValidationFailed(
            "Enter at least the guardian, father or mother name", details={"field": "guardian_name"}
        )
    await audit.record(
        db,
        actor,
        "update",
        "guardian",
        guardian.id,
        audit.diff(before, audit.snapshot(guardian, before)),
    )
    await db.commit()
    return await guardian_read(db, guardian, year.id)


async def _retire_guardian_if_orphan(db: AsyncSession, guardian_id: int) -> None:
    children = (await repo.guardian_children(db, [guardian_id]))[guardian_id]
    if children:
        return
    guardian = await repo.get_guardian(db, guardian_id)
    if guardian is None:
        return
    login = await repo.guardian_login(db, guardian_id)
    await accounts.deactivate_login(db, login, "no_children")
    if login is None:
        guardian.soft_delete()


async def link_guardian(
    db: AsyncSession, actor: CurrentUser, student_id: int, year: AcademicYear, guardian_id: int
) -> StudentRead:
    """Sibling linking: make ``guardian_id`` (another child's family) this student's family."""
    student = await get_student_or_404(db, student_id)
    guardian = await get_guardian_or_404(db, guardian_id)
    links = await repo.guardian_links(db, student.id)
    if any(link.guardian_id == guardian.id and link.is_primary for link in links):
        return await to_read(db, student, year)
    previous = [link.guardian_id for link in links]
    for link in links:
        await db.delete(link)
    await db.flush()
    db.add(StudentGuardian(student_id=student.id, guardian_id=guardian.id, is_primary=True))
    await db.flush()
    for old_id in previous:
        if old_id != guardian.id:
            await _retire_guardian_if_orphan(db, old_id)
    await audit.record(
        db,
        actor,
        "link_guardian",
        "student",
        student.id,
        {"from": previous, "to": guardian.id},
    )
    await db.commit()
    return await to_read(db, student, year)


async def separate_guardian(
    db: AsyncSession, actor: CurrentUser, student_id: int, year: AcademicYear
) -> StudentRead:
    """Unlink from siblings: copy the current family details into a new guardian record."""
    student = await get_student_or_404(db, student_id)
    current = await repo.primary_guardian(db, student.id)
    if current is None:
        raise NotFound("This student has no guardian")
    children = (await repo.guardian_children(db, [current.id]))[current.id]
    if len(children) <= 1:
        raise Conflict("This student has no siblings to separate from", code="no_siblings")
    clone = Guardian(**{f: getattr(current, f) for f in GUARDIAN_FIELDS})
    db.add(clone)
    for link in await repo.guardian_links(db, student.id):
        await db.delete(link)
    await db.flush()
    db.add(StudentGuardian(student_id=student.id, guardian_id=clone.id, is_primary=True))
    await audit.record(
        db, actor, "separate_guardian", "student", student.id, {"from": current.id, "to": clone.id}
    )
    await db.commit()
    return await to_read(db, student, year)


async def siblings(db: AsyncSession, student_id: int, year: AcademicYear) -> list[ChildBrief]:
    student = await get_student_or_404(db, student_id)
    guardian = await repo.primary_guardian(db, student.id)
    if guardian is None:
        return []
    read = await guardian_read(db, guardian, year.id)
    return [c for c in read.children if c.id != student.id]


# =========================================================================================
# Logins
# =========================================================================================


async def create_logins(
    db: AsyncSession,
    actor: CurrentUser,
    student_id: int,
    *,
    student_login: bool,
    parent_login: bool,
    queue: JobQueue | None,
) -> list[Credential]:
    student = await get_student_or_404(db, student_id)
    out: list[Credential] = []
    send = queue is not None
    if student_login:
        out.append(await accounts.ensure_student_login(db, actor, student, send=send))
    if parent_login:
        guardian = await repo.primary_guardian(db, student.id)
        if guardian is None:
            raise ValidationFailed("This student has no guardian", details={"field": "parent"})
        out.append(await accounts.ensure_parent_login(db, actor, guardian, student, send=send))
    await db.commit()
    await accounts.send_credentials(db, queue, actor, out)
    return out


async def reset_password(
    db: AsyncSession, actor: CurrentUser, student_id: int, target: Any, queue: JobQueue | None
) -> Credential:
    student = await get_student_or_404(db, student_id)
    credential = await accounts.reset_login_password(
        db, actor, student, target, send=queue is not None
    )
    await db.commit()
    await accounts.send_credentials(db, queue, actor, [credential])
    return credential


# =========================================================================================
# Photo, documents, timeline
# =========================================================================================


async def upload_photo(
    db: AsyncSession,
    storage: Storage,
    actor: CurrentUser,
    student_id: int,
    year: AcademicYear,
    upload: UploadFile,
) -> StudentRead:
    student = await get_student_or_404(db, student_id)
    stored = await file_service.save_upload(
        db, storage, actor, upload, kind=FileKind.IMAGE, category="student_photo"
    )
    previous = student.photo_file_id
    student.photo_file_id = stored.id
    await audit.record(
        db, actor, "update_photo", "student", student.id, {"from": previous, "to": stored.id}
    )
    await db.commit()
    return await to_read(db, student, year)


async def remove_photo(
    db: AsyncSession, actor: CurrentUser, student_id: int, year: AcademicYear
) -> StudentRead:
    student = await get_student_or_404(db, student_id)
    previous = student.photo_file_id
    student.photo_file_id = None
    await audit.record(db, actor, "remove_photo", "student", student.id, {"from": previous})
    await db.commit()
    return await to_read(db, student, year)


async def _document_read(db: AsyncSession, doc: StudentDocument) -> DocumentRead:
    file = await files_repo.get(db, doc.file_id)
    if file is None:  # pragma: no cover - RESTRICT FK keeps the row
        raise NotFound("Document file is missing")
    return DocumentRead(
        id=doc.id,
        student_id=doc.student_id,
        title=doc.title,
        file_id=file.id,
        original_name=file.original_name,
        content_type=file.content_type,
        size_bytes=file.size_bytes,
        url=file_service.signed_url(file.id)[0],
        created_at=doc.created_at,
    )


async def list_documents(db: AsyncSession, student_id: int) -> list[DocumentRead]:
    student = await get_student_or_404(db, student_id)
    return [await _document_read(db, d) for d in await repo.documents(db, student.id)]


async def add_document(
    db: AsyncSession,
    storage: Storage,
    actor: CurrentUser,
    student_id: int,
    title: str,
    upload: UploadFile,
) -> DocumentRead:
    student = await get_student_or_404(db, student_id)
    title = title.strip()
    if not title or len(title) > 200:
        raise ValidationFailed("Title is required (max 200 characters)", details={"field": "title"})
    stored = await file_service.save_upload(
        db, storage, actor, upload, kind=FileKind.ANY, category="student_document"
    )
    doc = StudentDocument(
        student_id=student.id, title=title, file_id=stored.id, uploaded_by_id=actor.id
    )
    db.add(doc)
    await db.flush()
    await audit.record(
        db, actor, "add_document", "student", student.id, {"document_id": doc.id, "title": title}
    )
    await db.commit()
    return await _document_read(db, doc)


async def delete_document(
    db: AsyncSession, actor: CurrentUser, student_id: int, document_id: int
) -> None:
    student = await get_student_or_404(db, student_id)
    doc = await db.get(StudentDocument, document_id)
    if doc is None or doc.deleted_at is not None or doc.student_id != student.id:
        raise NotFound("Document not found")
    doc.soft_delete()
    await audit.record(db, actor, "delete_document", "student", student.id, {"document_id": doc.id})
    await db.commit()


async def _timeline_read(db: AsyncSession, entry: StudentTimelineEntry) -> TimelineRead:
    file = await files_repo.get(db, entry.file_id) if entry.file_id else None
    return TimelineRead(
        id=entry.id,
        student_id=entry.student_id,
        title=entry.title,
        entry_date=entry.entry_date,
        description=entry.description,
        is_visible_to_student=entry.is_visible_to_student,
        file_id=entry.file_id,
        file_name=file.original_name if file else None,
        file_url=file_service.signed_url(file.id)[0] if file else None,
        created_at=entry.created_at,
    )


async def list_timeline(db: AsyncSession, student_id: int) -> list[TimelineRead]:
    student = await get_student_or_404(db, student_id)
    return [await _timeline_read(db, e) for e in await repo.timeline(db, student.id)]


async def add_timeline(
    db: AsyncSession,
    storage: Storage,
    actor: CurrentUser,
    student_id: int,
    *,
    title: str,
    entry_date: date,
    description: str | None,
    is_visible_to_student: bool,
    upload: UploadFile | None,
) -> TimelineRead:
    student = await get_student_or_404(db, student_id)
    title = title.strip()
    if not title or len(title) > 200:
        raise ValidationFailed("Title is required (max 200 characters)", details={"field": "title"})
    if description and len(description) > 5000:
        raise ValidationFailed("Description is too long", details={"field": "description"})
    file_id = None
    if upload is not None and upload.filename:
        stored = await file_service.save_upload(
            db, storage, actor, upload, kind=FileKind.ANY, category="student_timeline"
        )
        file_id = stored.id
    entry = StudentTimelineEntry(
        student_id=student.id,
        title=title,
        entry_date=entry_date,
        description=description or None,
        is_visible_to_student=is_visible_to_student,
        file_id=file_id,
        created_by_id=actor.id,
    )
    db.add(entry)
    await db.flush()
    await audit.record(
        db,
        actor,
        "create",
        "student_timeline",
        entry.id,
        {"student_id": student.id, "title": title},
    )
    await db.commit()
    return await _timeline_read(db, entry)


async def _timeline_or_404(
    db: AsyncSession, student_id: int, entry_id: int
) -> StudentTimelineEntry:
    student = await get_student_or_404(db, student_id)
    entry = await db.get(StudentTimelineEntry, entry_id)
    if entry is None or entry.deleted_at is not None or entry.student_id != student.id:
        raise NotFound("Timeline entry not found")
    return entry


async def update_timeline(
    db: AsyncSession, actor: CurrentUser, student_id: int, entry_id: int, data: TimelineUpdate
) -> TimelineRead:
    entry = await _timeline_or_404(db, student_id, entry_id)
    changes = data.model_dump(exclude_unset=True)
    for key in ("title", "entry_date", "is_visible_to_student"):
        if key in changes and changes[key] is None:
            changes.pop(key)
    before = audit.snapshot(entry, changes)
    for key, value in changes.items():
        setattr(entry, key, value)
    await audit.record(
        db,
        actor,
        "update",
        "student_timeline",
        entry.id,
        audit.diff(before, audit.snapshot(entry, before)),
    )
    await db.commit()
    return await _timeline_read(db, entry)


async def delete_timeline(
    db: AsyncSession, actor: CurrentUser, student_id: int, entry_id: int
) -> None:
    entry = await _timeline_or_404(db, student_id, entry_id)
    entry.soft_delete()
    await audit.record(
        db, actor, "delete", "student_timeline", entry.id, {"student_id": student_id}
    )
    await db.commit()


# =========================================================================================
# Enrollment status helpers used by other services
# =========================================================================================


def is_open(enrollment: Enrollment) -> bool:
    return enrollment.status is EnrollmentStatus.ACTIVE


# =========================================================================================
# Class-section rosters (primary enrollments + multi-class students)
# =========================================================================================


async def list_class_section_members(
    db: AsyncSession,
    class_section_id: int,
    academic_year_id: int,
    include_multi_class: bool = True,
    *,
    on: date | None = None,
) -> list[tuple[Enrollment, Student]]:
    """Students who attend a class-section in a year, as ``(primary enrollment, student)``.

    Primary members are the active enrollments of the class-section (student not deleted and
    active, ``enrolled_on`` on or before ``on`` when given), ordered by roll number then name.
    With ``include_multi_class`` (and the ``multi_class`` module on), students who attend the
    class-section as an *additional* class follow, with their primary enrollment of the same
    year and the same filters. A student appears once.
    """
    from sqlalchemy import or_, select

    from app.modules.multi_class import repository as multi_class_repo
    from app.modules.settings import service as settings_service

    def members(where: Any) -> Any:
        stmt = (
            select(Enrollment, Student)
            .join(Student, Student.id == Enrollment.student_id)
            .where(
                where,
                Enrollment.academic_year_id == academic_year_id,
                Enrollment.status == EnrollmentStatus.ACTIVE,
                Student.deleted_at.is_(None),
                Student.is_active.is_(True),
            )
        )
        if on is not None:
            stmt = stmt.where(or_(Enrollment.enrolled_on.is_(None), Enrollment.enrolled_on <= on))
        return stmt

    primary_stmt = members(Enrollment.class_section_id == class_section_id).order_by(
        Enrollment.roll_no.nulls_last(), Student.first_name, Student.id
    )
    rows = [(r[0], r[1]) for r in (await db.execute(primary_stmt)).all()]
    if not include_multi_class or not await settings_service.is_module_enabled(db, "multi_class"):
        return rows
    extra_ids = await multi_class_repo.extra_student_ids(db, class_section_id, academic_year_id)
    if not extra_ids:
        return rows
    seen = {s.id for _, s in rows}
    extra_stmt = members(Enrollment.student_id.in_(extra_ids)).order_by(
        Student.first_name, Student.last_name, Student.id
    )
    rows.extend((r[0], r[1]) for r in (await db.execute(extra_stmt)).all() if r[1].id not in seen)
    return rows


async def multi_class_enrollment_ids(
    db: AsyncSession, class_section_id: int, academic_year_id: int | None = None
) -> set[int]:
    """Primary enrollment ids of the students who attend ``class_section_id`` as an additional
    class (same academic year as the enrollment; empty when the module is off)."""
    from app.modules.multi_class import repository as multi_class_repo
    from app.modules.settings import service as settings_service

    if not await settings_service.is_module_enabled(db, "multi_class"):
        return set()
    return await multi_class_repo.extra_primary_enrollment_ids(
        db, class_section_id, academic_year_id
    )
