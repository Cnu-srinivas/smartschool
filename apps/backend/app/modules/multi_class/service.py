"""Multi-class students.

Rules:
- the ``multi_class`` module must be enabled (403 ``module_disabled``);
- a student needs a primary enrollment in the academic year; an additional class-section must
  exist, be active and differ from the primary one (422), and is unique per student and year
  (409 ``already_assigned``);
- removing an additional class-section never touches the enrollment or its history (legacy
  deleted the other enrollments and their fees/attendance);
- rosters (attendance sheets, exam assignment and marks entry) include multi-class students
  through ``students.service.list_class_section_members``; promotion does not copy them.
"""

from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import audit
from app.core.deps import CurrentUser
from app.core.errors import Conflict, NotFound, PermissionDenied, ValidationFailed
from app.core.pagination import Page, PageParams, apply_sort, paginate
from app.modules.academic_years.models import AcademicYear
from app.modules.academics import repository as academics_repo
from app.modules.core_academics.models import ClassSection
from app.modules.core_students.models import Enrollment, Student
from app.modules.multi_class import repository as repo
from app.modules.multi_class.models import MultiClassEnrollment
from app.modules.multi_class.schemas import (
    MultiClassEnrollmentCreate,
    MultiClassEnrollmentRead,
    MultiClassPrimary,
    MultiClassSectionRef,
    MultiClassSetResult,
    MultiClassSetSections,
    MultiClassStudentRead,
)
from app.modules.settings import service as settings_service

MODULE = "multi_class"
SORTABLE = {
    "admission_no": Student.admission_no,
    "first_name": Student.first_name,
    "roll_no": Enrollment.roll_no,
}


async def is_enabled(db: AsyncSession) -> bool:
    return await settings_service.is_module_enabled(db, MODULE)


async def ensure_enabled(db: AsyncSession) -> None:
    if not await is_enabled(db):
        raise PermissionDenied("The multi-class module is disabled", code="module_disabled")


# --- Public helpers for other modules ---------------------------------------------------------


async def extra_class_section_ids(
    db: AsyncSession, student_id: int, academic_year_id: int
) -> list[int]:
    """Additional class-sections of a student in a year (empty when the module is off)."""
    if not await is_enabled(db):
        return []
    rows = (await repo.extras_for(db, academic_year_id, [student_id]))[student_id]
    return [r.class_section_id for r in rows]


# --- Read models ------------------------------------------------------------------------------


def _ref(row: MultiClassEnrollment) -> MultiClassSectionRef:
    return MultiClassSectionRef(
        id=row.id,
        class_section_id=row.class_section_id,
        class_section_label=row.class_section.label,
        note=row.note,
        created_at=row.created_at,
    )


def _student_read(
    student: Student, enrollment: Enrollment | None, extras: list[MultiClassEnrollment]
) -> MultiClassStudentRead:
    return MultiClassStudentRead(
        student_id=student.id,
        admission_no=student.admission_no,
        full_name=student.full_name,
        is_active=student.is_active,
        primary=MultiClassPrimary(
            enrollment_id=enrollment.id,
            class_section_id=enrollment.class_section_id,
            class_section_label=enrollment.class_section.label,
            roll_no=enrollment.roll_no,
            status=enrollment.status.value,
        )
        if enrollment
        else None,
        extra=[_ref(r) for r in extras],
    )


def _enrollment_read(row: MultiClassEnrollment) -> MultiClassEnrollmentRead:
    return MultiClassEnrollmentRead(
        id=row.id,
        student_id=row.student_id,
        academic_year_id=row.academic_year_id,
        class_section_id=row.class_section_id,
        class_section_label=row.class_section.label,
        note=row.note,
        created_at=row.created_at,
    )


async def list_students(
    db: AsyncSession,
    params: PageParams,
    year: AcademicYear,
    *,
    class_section_id: int | None,
    only_multi_class: bool,
) -> Page[MultiClassStudentRead]:
    await ensure_enabled(db)
    stmt = repo.students_stmt(year.id, params.search, class_section_id, only_multi_class)
    stmt = apply_sort(stmt, params.sort, SORTABLE, [Student.first_name, Student.id])
    rows, total = await paginate(db, stmt, params, scalars=False)
    extras = await repo.extras_for(db, year.id, [s.id for s, _ in rows])
    return Page[MultiClassStudentRead](
        items=[_student_read(s, e, extras[s.id]) for s, e in rows],
        total=total,
        page=params.page,
        size=params.size,
    )


async def _student_or_404(db: AsyncSession, student_id: int) -> Student:
    student = await db.get(Student, student_id)
    if student is None or student.deleted_at is not None:
        raise NotFound("Student not found")
    return student


async def _primary(db: AsyncSession, student_id: int, year_id: int) -> Enrollment | None:
    stmt = select(Enrollment).where(
        Enrollment.student_id == student_id, Enrollment.academic_year_id == year_id
    )
    return (await db.execute(stmt)).scalar_one_or_none()


async def read_student(
    db: AsyncSession, student_id: int, year: AcademicYear
) -> MultiClassStudentRead:
    await ensure_enabled(db)
    student = await _student_or_404(db, student_id)
    enrollment = await _primary(db, student.id, year.id)
    extras = (await repo.extras_for(db, year.id, [student.id]))[student.id]
    return _student_read(student, enrollment, extras)


# --- Mutations --------------------------------------------------------------------------------


async def _validate_target(
    db: AsyncSession, enrollment: Enrollment | None, class_section_id: int, index: int | None = None
) -> ClassSection:
    loc: list[str | int] = (
        ["body", "class_section_ids", index] if index is not None else ["body", "class_section_id"]
    )
    if enrollment is None:
        raise ValidationFailed(
            "The student has no enrollment in this academic year",
            code="not_enrolled",
            details={"field": "student_id"},
        )
    cs = await academics_repo.get_class_section(db, class_section_id)
    if cs is None or not cs.is_active:
        raise ValidationFailed(
            "Class section not found or inactive",
            details=[
                {"loc": loc, "msg": "Class section not found or inactive", "type": "value_error"}
            ],
        )
    if cs.id == enrollment.class_section_id:
        raise ValidationFailed(
            "This is the student's primary class section",
            code="primary_class_section",
            details=[
                {
                    "loc": loc,
                    "msg": "This is the student's primary class section",
                    "type": "value_error",
                }
            ],
        )
    return cs


async def add_enrollment(
    db: AsyncSession, actor: CurrentUser, year: AcademicYear, data: MultiClassEnrollmentCreate
) -> MultiClassEnrollmentRead:
    await ensure_enabled(db)
    student = await _student_or_404(db, data.student_id)
    enrollment = await _primary(db, student.id, year.id)
    cs = await _validate_target(db, enrollment, data.class_section_id)
    if await repo.existing(db, student.id, year.id, cs.id) is not None:
        raise Conflict("The student already attends this class section", code="already_assigned")
    row = MultiClassEnrollment(
        student_id=student.id,
        academic_year_id=year.id,
        class_section_id=cs.id,
        note=data.note,
        created_by_user_id=actor.id,
    )
    db.add(row)
    await db.flush()
    await db.refresh(row, attribute_names=["class_section"])
    await audit.record(
        db,
        actor,
        "create",
        "multi_class_enrollment",
        row.id,
        {"student_id": student.id, "year": year.name, "class_section": cs.label},
    )
    await db.commit()
    return _enrollment_read(row)


async def delete_enrollment(db: AsyncSession, actor: CurrentUser, row_id: int) -> None:
    await ensure_enabled(db)
    row = await db.get(MultiClassEnrollment, row_id)
    if row is None:
        raise NotFound("Multi-class enrollment not found")
    await audit.record(
        db,
        actor,
        "delete",
        "multi_class_enrollment",
        row.id,
        {"student_id": row.student_id, "class_section_id": row.class_section_id},
    )
    await db.delete(row)
    await db.commit()


async def set_sections(
    db: AsyncSession,
    actor: CurrentUser,
    student_id: int,
    year: AcademicYear,
    data: MultiClassSetSections,
) -> MultiClassSetResult:
    """Replace the additional class-sections; only the difference is written."""
    await ensure_enabled(db)
    student = await _student_or_404(db, student_id)
    enrollment = await _primary(db, student.id, year.id)
    wanted = list(dict.fromkeys(data.class_section_ids))
    for index, cs_id in enumerate(wanted):
        await _validate_target(db, enrollment, cs_id, index)
    current = {
        r.class_section_id: r
        for r in (await repo.extras_for(db, year.id, [student.id]))[student.id]
    }
    added = [cs for cs in wanted if cs not in current]
    removed = [cs for cs in current if cs not in wanted]
    for cs_id in removed:
        await db.delete(current[cs_id])
    new_rows = [
        MultiClassEnrollment(
            student_id=student.id,
            academic_year_id=year.id,
            class_section_id=cs_id,
            created_by_user_id=actor.id,
        )
        for cs_id in added
    ]
    db.add_all(new_rows)
    await db.flush()
    for row in new_rows:
        await db.refresh(row, attribute_names=["class_section"])
    if added or removed:
        await audit.record(
            db,
            actor,
            "update",
            "multi_class_student",
            student.id,
            {"year": year.name, "added": added, "removed": removed},
        )
    await db.commit()
    read = await read_student(db, student.id, year)
    return MultiClassSetResult(**read.model_dump(), added=len(added), removed=len(removed))
