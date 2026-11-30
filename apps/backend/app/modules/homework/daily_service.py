"""Daily assignments: students submit daily work per subject, staff add a remark.

Rules (docs/23 §1.3; fixes ACA-09 and the portal IDOR findings):
- the student (or a parent for their child) creates the record in the portal for a subject
  taught in the student's class-section; the date is today or earlier, inside the year;
- the attachment is a validated portal upload made by the same user and not reused;
- it can be edited or removed only until a teacher has evaluated it;
- staff evaluate with ``daily_assignment:edit`` (a remark; re-evaluating replaces it).
"""

from __future__ import annotations

from datetime import date
from typing import Any

from sqlalchemy import Select, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import audit
from app.core.db import utcnow
from app.core.deps import CurrentUser
from app.core.errors import Conflict, NotFound, ValidationFailed
from app.core.ownership import ensure_student_access
from app.core.pagination import Page, PageParams, apply_sort, like_pattern, paginate
from app.modules.academic_years.models import AcademicYear
from app.modules.core_students.models import Enrollment, Student
from app.modules.files.models import StoredFile
from app.modules.homework import common
from app.modules.homework.models import DailyAssignment, DailyAssignmentStatus
from app.modules.homework.schemas import (
    DailyAssignmentEvaluate,
    DailyAssignmentRead,
    HomeworkSubjectOption,
    PortalDailyAssignmentCreate,
    PortalDailyAssignmentUpdate,
)
from app.modules.portal import service as portal_service

SORTABLE = {
    "assignment_date": DailyAssignment.assignment_date,
    "title": DailyAssignment.title,
    "status": DailyAssignment.status,
    "created_at": DailyAssignment.created_at,
    "id": DailyAssignment.id,
}
AUDIT_FIELDS = ("subject_id", "title", "assignment_date", "attachment_file_id", "status")


async def to_reads(db: AsyncSession, rows: list[DailyAssignment]) -> list[DailyAssignmentRead]:
    enrollment_ids = {r.enrollment_id for r in rows}
    enrollments = (
        {
            e.id: e
            for e in (
                await db.execute(select(Enrollment).where(Enrollment.id.in_(enrollment_ids)))
            ).scalars()
        }
        if enrollment_ids
        else {}
    )
    names = await common.user_names(db, (r.evaluated_by_id for r in rows))
    return [
        DailyAssignmentRead(
            id=r.id,
            academic_year_id=r.academic_year_id,
            class_section=common.cs_ref(r.class_section),
            student=common.student_ref(r.student, enrollments.get(r.enrollment_id)),
            subject=common.subject_ref(r.subject),
            title=r.title,
            description=r.description,
            assignment_date=r.assignment_date,
            attachment=common.file_read(r.attachment) if r.attachment else None,
            status=r.status,
            remark=r.remark,
            evaluated_by_name=names.get(r.evaluated_by_id) if r.evaluated_by_id else None,
            evaluated_at=r.evaluated_at,
            created_at=r.created_at,
            updated_at=r.updated_at,
        )
        for r in rows
    ]


def list_stmt(
    year_id: int,
    *,
    search: str | None,
    class_section_id: int | None = None,
    subject_id: int | None = None,
    student_id: int | None = None,
    status: DailyAssignmentStatus | None = None,
    date_from: date | None = None,
    date_to: date | None = None,
) -> Select[Any]:
    stmt = select(DailyAssignment).where(
        DailyAssignment.deleted_at.is_(None), DailyAssignment.academic_year_id == year_id
    )
    if search:
        pattern = like_pattern(search)
        stmt = stmt.join(Student, Student.id == DailyAssignment.student_id).where(
            or_(
                DailyAssignment.title.ilike(pattern, escape="\\"),
                Student.first_name.ilike(pattern, escape="\\"),
                Student.last_name.ilike(pattern, escape="\\"),
                Student.admission_no.ilike(pattern, escape="\\"),
            )
        )
    if class_section_id is not None:
        stmt = stmt.where(DailyAssignment.class_section_id == class_section_id)
    if subject_id is not None:
        stmt = stmt.where(DailyAssignment.subject_id == subject_id)
    if student_id is not None:
        stmt = stmt.where(DailyAssignment.student_id == student_id)
    if status is not None:
        stmt = stmt.where(DailyAssignment.status == status)
    if date_from is not None:
        stmt = stmt.where(DailyAssignment.assignment_date >= date_from)
    if date_to is not None:
        stmt = stmt.where(DailyAssignment.assignment_date <= date_to)
    return stmt


async def _page(
    db: AsyncSession, stmt: Select[Any], params: PageParams
) -> Page[DailyAssignmentRead]:
    stmt = apply_sort(
        stmt, params.sort or "-assignment_date", SORTABLE, [DailyAssignment.id.desc()]
    )
    rows, total = await paginate(db, stmt, params)
    return Page[DailyAssignmentRead](
        items=await to_reads(db, rows), total=total, page=params.page, size=params.size
    )


# --- Staff -----------------------------------------------------------------------------------


async def list_daily(
    db: AsyncSession,
    year: AcademicYear,
    params: PageParams,
    *,
    class_section_id: int | None,
    subject_id: int | None,
    student_id: int | None,
    status: DailyAssignmentStatus | None,
    date_from: date | None,
    date_to: date | None,
) -> Page[DailyAssignmentRead]:
    if date_from and date_to and date_from > date_to:
        message = "date_from must be on or before date_to"
        raise ValidationFailed(message, details={"date_to": message})
    stmt = list_stmt(
        year.id,
        search=params.search,
        class_section_id=class_section_id,
        subject_id=subject_id,
        student_id=student_id,
        status=status,
        date_from=date_from,
        date_to=date_to,
    )
    return await _page(db, stmt, params)


async def get_or_404(db: AsyncSession, daily_id: int) -> DailyAssignment:
    row = await db.get(DailyAssignment, daily_id)
    if row is None or row.deleted_at is not None:
        raise NotFound("Daily assignment not found")
    return row


async def read_daily(db: AsyncSession, daily_id: int) -> DailyAssignmentRead:
    return (await to_reads(db, [await get_or_404(db, daily_id)]))[0]


async def evaluate(
    db: AsyncSession, actor: CurrentUser, daily_id: int, data: DailyAssignmentEvaluate
) -> DailyAssignmentRead:
    row = await get_or_404(db, daily_id)
    before = {"status": row.status.value, "remark": row.remark}
    row.status = DailyAssignmentStatus.EVALUATED
    row.remark = data.remark
    row.evaluated_by_id = actor.id
    row.evaluated_at = utcnow()
    await audit.record(
        db,
        actor,
        "evaluate",
        "daily_assignment",
        row.id,
        audit.diff(before, {"status": row.status.value, "remark": row.remark}),
    )
    await db.commit()
    return await read_daily(db, row.id)


def attachment_of(row: DailyAssignment) -> StoredFile:
    if row.attachment is None or row.attachment.deleted_at is not None:
        raise NotFound("This daily assignment has no attachment")
    return row.attachment


# --- Portal ----------------------------------------------------------------------------------


async def _portal_enrollment(
    db: AsyncSession, current: CurrentUser, student_id: int, year: AcademicYear
) -> Enrollment | None:
    await portal_service.ensure_feature(db, current, "homework", "homework")
    await ensure_student_access(db, current, student_id)
    return await common.enrollment_for(db, student_id, year.id)


async def portal_subjects(
    db: AsyncSession, current: CurrentUser, student_id: int, year: AcademicYear
) -> list[HomeworkSubjectOption]:
    enrollment = await _portal_enrollment(db, current, student_id, year)
    if enrollment is None:
        return []
    return await common.subject_options(db, year.id, enrollment.class_section_id)


async def portal_list(
    db: AsyncSession,
    current: CurrentUser,
    student_id: int,
    year: AcademicYear,
    params: PageParams,
) -> Page[DailyAssignmentRead]:
    await _portal_enrollment(db, current, student_id, year)
    stmt = list_stmt(year.id, search=params.search, student_id=student_id)
    return await _page(db, stmt, params)


async def _portal_row(
    db: AsyncSession, current: CurrentUser, student_id: int, daily_id: int
) -> DailyAssignment:
    await portal_service.ensure_feature(db, current, "homework", "homework")
    await ensure_student_access(db, current, student_id)
    row = await db.get(DailyAssignment, daily_id)
    if row is None or row.deleted_at is not None or row.student_id != student_id:
        raise NotFound("Daily assignment not found")
    return row


async def _check_date(db: AsyncSession, year: AcademicYear, value: date) -> None:
    today = await common.today(db)
    if value > today or not year.start_date <= value <= year.end_date:
        message = "The date must be today or earlier, inside the academic year"
        raise ValidationFailed(message, details={"assignment_date": message})


async def portal_create(
    db: AsyncSession,
    current: CurrentUser,
    student_id: int,
    year: AcademicYear,
    data: PortalDailyAssignmentCreate,
) -> DailyAssignmentRead:
    enrollment = await _portal_enrollment(db, current, student_id, year)
    if enrollment is None:
        raise ValidationFailed(
            "The student is not enrolled in this academic year", code="not_enrolled"
        )
    await common.check_subject(db, year.id, enrollment.class_section_id, data.subject_id)
    assignment_date = data.assignment_date or await common.today(db)
    await _check_date(db, year, assignment_date)
    if data.attachment_file_id is not None:
        await common.check_portal_file(db, current, data.attachment_file_id, "attachment_file_id")
    row = DailyAssignment(
        academic_year_id=year.id,
        class_section_id=enrollment.class_section_id,
        enrollment_id=enrollment.id,
        student_id=student_id,
        subject_id=data.subject_id,
        title=data.title,
        description=data.description or None,
        assignment_date=assignment_date,
        attachment_file_id=data.attachment_file_id,
        submitted_by_id=current.id,
        status=DailyAssignmentStatus.SUBMITTED,
    )
    db.add(row)
    await db.flush()
    await db.refresh(row, attribute_names=["class_section", "subject", "student", "attachment"])
    await audit.record(
        db, current, "create", "daily_assignment", row.id, audit.snapshot(row, AUDIT_FIELDS)
    )
    await db.commit()
    return await read_daily(db, row.id)


def _ensure_editable(row: DailyAssignment) -> None:
    if row.status is DailyAssignmentStatus.EVALUATED:
        raise Conflict(
            "This daily assignment has been evaluated and can no longer change",
            code="daily_assignment_evaluated",
        )


async def portal_update(
    db: AsyncSession,
    current: CurrentUser,
    student_id: int,
    daily_id: int,
    data: PortalDailyAssignmentUpdate,
) -> DailyAssignmentRead:
    row = await _portal_row(db, current, student_id, daily_id)
    _ensure_editable(row)
    year = await db.get(AcademicYear, row.academic_year_id)
    if year is None:  # pragma: no cover - FK
        raise NotFound("Academic year not found")
    changes = data.model_dump(exclude_unset=True)
    before = audit.snapshot(row, AUDIT_FIELDS)
    if changes.get("subject_id") is not None:
        await common.check_subject(db, year.id, row.class_section_id, changes["subject_id"])
        row.subject_id = changes["subject_id"]
    if changes.get("assignment_date") is not None:
        await _check_date(db, year, changes["assignment_date"])
        row.assignment_date = changes["assignment_date"]
    if changes.get("title") is not None:
        row.title = changes["title"]
    if "description" in changes:
        row.description = changes["description"] or None
    if "attachment_file_id" in changes and changes["attachment_file_id"] != row.attachment_file_id:
        if changes["attachment_file_id"] is not None:
            await common.check_portal_file(
                db,
                current,
                changes["attachment_file_id"],
                "attachment_file_id",
                exclude_daily_id=row.id,
            )
        row.attachment_file_id = changes["attachment_file_id"]
    await db.flush()
    await db.refresh(row, attribute_names=["subject", "attachment"])
    await audit.record(
        db,
        current,
        "update",
        "daily_assignment",
        row.id,
        audit.diff(before, audit.snapshot(row, AUDIT_FIELDS)),
    )
    await db.commit()
    return await read_daily(db, row.id)


async def portal_delete(
    db: AsyncSession, current: CurrentUser, student_id: int, daily_id: int
) -> None:
    row = await _portal_row(db, current, student_id, daily_id)
    _ensure_editable(row)
    row.soft_delete()
    await audit.record(db, current, "delete", "daily_assignment", row.id, {"title": row.title})
    await db.commit()


async def portal_attachment(
    db: AsyncSession, current: CurrentUser, student_id: int, daily_id: int
) -> StoredFile:
    return attachment_of(await _portal_row(db, current, student_id, daily_id))
