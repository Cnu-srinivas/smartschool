"""Student leave requests: staff CRUD + review, portal apply/cancel.

Approval writes a ``leave`` attendance record (source ``leave``) for every working day of the
range, so approved leave shows up in sheets and reports (legacy leave was informational only).
A day already marked with a present-counting type is left alone (the student attended).
Rejecting/deleting an approved leave removes exactly the records it created.
"""

from __future__ import annotations

from datetime import date
from typing import Any

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import audit
from app.core.db import utcnow
from app.core.deps import CurrentUser
from app.core.errors import Conflict, NotFound, PermissionDenied, ValidationFailed
from app.core.ownership import ensure_student_access
from app.core.pagination import Page, PageParams, apply_sort, paginate
from app.modules.academic_years.models import AcademicYear
from app.modules.attendance import notifications
from app.modules.attendance import repository as repo
from app.modules.attendance import service as core
from app.modules.attendance.models import (
    AttendanceSource,
    LeaveStatus,
    StudentAttendance,
    StudentLeaveRequest,
)
from app.modules.attendance.schemas import (
    LeaveCreate,
    LeaveRead,
    LeaveReview,
    LeaveUpdate,
    PortalLeaveCreate,
)
from app.modules.core_students.models import Enrollment
from app.modules.files.models import StoredFile
from app.modules.settings import repository as settings_repo
from app.modules.settings import service as settings_service
from app.modules.users.models import UserType
from app.workers.queue import JobQueue

MAX_LEAVE_DAYS = 90
SORTABLE = {
    "from_date": StudentLeaveRequest.from_date,
    "created_at": StudentLeaveRequest.created_at,
    "status": StudentLeaveRequest.status,
}
FIELDS = ("from_date", "to_date", "reason", "status", "document_file_id")


async def ensure_portal_feature(
    db: AsyncSession, current: CurrentUser, feature: str, module: str
) -> None:
    """Portal gate: the module and the panel's feature toggle must be on."""
    row = await settings_repo.get(db)
    if row is None:
        return
    panel = "student" if current.user_type is UserType.STUDENT else "parent"
    if not settings_service.effective_modules(row).get(module, True) or not (
        settings_service.effective_portal(row, panel).get(feature, False)
    ):
        raise PermissionDenied("This feature is disabled for the portal", code="feature_disabled")


async def to_read(db: AsyncSession, leave: StudentLeaveRequest) -> LeaveRead:
    pair = await repo.enrollment_with_student(db, leave.enrollment_id)
    if pair is None:  # pragma: no cover - FK
        raise NotFound("Leave request not found")
    enrollment, student = pair
    cs = await core.class_section_or_404(db, enrollment.class_section_id)
    return LeaveRead(
        id=leave.id,
        enrollment_id=enrollment.id,
        student_id=student.id,
        student_name=student.full_name,
        admission_no=student.admission_no,
        class_section_id=cs.id,
        class_section_label=cs.label,
        from_date=leave.from_date,
        to_date=leave.to_date,
        days=(leave.to_date - leave.from_date).days + 1,
        reason=leave.reason,
        document_file_id=leave.document_file_id,
        status=leave.status,
        applied_by_user_id=leave.applied_by_user_id,
        reviewed_by_user_id=leave.reviewed_by_user_id,
        reviewed_at=leave.reviewed_at,
        review_note=leave.review_note,
        created_at=leave.created_at,
    )


async def _get_or_404(db: AsyncSession, leave_id: int) -> StudentLeaveRequest:
    leave = await db.get(StudentLeaveRequest, leave_id)
    if leave is None:
        raise NotFound("Leave request not found")
    return leave


async def _validate(
    db: AsyncSession,
    enrollment: Enrollment,
    start: date,
    end: date,
    *,
    exclude_id: int | None = None,
) -> None:
    if start > end:
        raise ValidationFailed(
            "from_date must be on or before to_date", details={"field": "to_date"}
        )
    if (end - start).days + 1 > MAX_LEAVE_DAYS:
        raise ValidationFailed(
            f"A leave request can cover at most {MAX_LEAVE_DAYS} days",
            details={"field": "to_date"},
        )
    year = await db.get(AcademicYear, enrollment.academic_year_id)
    if year is None or start < year.start_date or end > year.end_date:
        raise ValidationFailed(
            "The leave must fall within the academic year", details={"field": "from_date"}
        )
    if await repo.overlapping_leave(db, enrollment.id, start, end, exclude_id):
        raise Conflict(
            "An overlapping pending or approved leave request exists", code="overlapping_leave"
        )


async def _check_document(db: AsyncSession, actor: CurrentUser, file_id: int | None) -> None:
    if file_id is None:
        return
    file = await db.get(StoredFile, file_id)
    if file is None or file.deleted_at is not None:
        raise ValidationFailed("Document not found", details={"field": "document_file_id"})
    if actor.is_portal_user and file.uploaded_by_id != actor.id:
        raise ValidationFailed("Document not found", details={"field": "document_file_id"})


async def list_leaves(
    db: AsyncSession,
    params: PageParams,
    *,
    status: LeaveStatus | None,
    class_section_id: int | None,
    year: AcademicYear | None,
) -> Page[LeaveRead]:
    stmt = repo.leave_list_stmt(
        status=status,
        class_section_id=class_section_id,
        year_id=year.id if year else None,
        search=params.search,
    )
    stmt = apply_sort(stmt, params.sort, SORTABLE, [StudentLeaveRequest.id.desc()])
    rows, total = await paginate(db, stmt, params)
    return Page[LeaveRead](
        items=[await to_read(db, r) for r in rows], total=total, page=params.page, size=params.size
    )


async def read_leave(db: AsyncSession, leave_id: int) -> LeaveRead:
    return await to_read(db, await _get_or_404(db, leave_id))


async def _create(
    db: AsyncSession,
    actor: CurrentUser,
    enrollment: Enrollment,
    data: LeaveCreate | PortalLeaveCreate,
) -> StudentLeaveRequest:
    await _validate(db, enrollment, data.from_date, data.to_date)
    await _check_document(db, actor, data.document_file_id)
    leave = StudentLeaveRequest(
        enrollment_id=enrollment.id,
        from_date=data.from_date,
        to_date=data.to_date,
        reason=data.reason,
        document_file_id=data.document_file_id,
        status=LeaveStatus.PENDING,
        applied_by_user_id=actor.id,
    )
    db.add(leave)
    await db.flush()
    await audit.record(
        db, actor, "create", "student_leave", leave.id, audit.snapshot(leave, FIELDS)
    )
    core.emit("attendance.leave_applied", leave_id=leave.id, enrollment_id=enrollment.id)
    return leave


async def create_leave(db: AsyncSession, actor: CurrentUser, data: LeaveCreate) -> LeaveRead:
    enrollment = await db.get(Enrollment, data.enrollment_id)
    if enrollment is None:
        raise ValidationFailed("Enrollment not found", details={"field": "enrollment_id"})
    leave = await _create(db, actor, enrollment, data)
    await db.commit()
    return await to_read(db, leave)


async def update_leave(
    db: AsyncSession, actor: CurrentUser, leave_id: int, data: LeaveUpdate
) -> LeaveRead:
    leave = await _get_or_404(db, leave_id)
    if leave.status is not LeaveStatus.PENDING:
        raise Conflict("Only pending leave requests can be edited", code="not_pending")
    changes = data.model_dump(exclude_unset=True, exclude_none=True)
    enrollment = await db.get(Enrollment, leave.enrollment_id)
    assert enrollment is not None  # noqa: S101 - FK
    await _validate(
        db,
        enrollment,
        changes.get("from_date", leave.from_date),
        changes.get("to_date", leave.to_date),
        exclude_id=leave.id,
    )
    before = audit.snapshot(leave, FIELDS)
    for field, value in changes.items():
        setattr(leave, field, value)
    await audit.record(
        db,
        actor,
        "update",
        "student_leave",
        leave.id,
        audit.diff(before, audit.snapshot(leave, FIELDS)),
    )
    await db.commit()
    return await to_read(db, leave)


async def _apply_leave_records(
    db: AsyncSession, actor: CurrentUser, leave: StudentLeaveRequest, enrollment: Enrollment
) -> int:
    config = await core.get_config(db)
    types = await core.ensure_default_types(db)
    by_id = {t.id: t for t in types.values()}
    holidays = await core.holiday_map(
        db, leave.from_date, leave.to_date, enrollment.class_section_id
    )
    existing = {
        r.date: r
        for r in await repo.records_between(db, [enrollment.id], leave.from_date, leave.to_date)
    }
    now = utcnow()
    values: list[dict[str, Any]] = []
    for day in core.daterange(leave.from_date, leave.to_date):
        if config.is_weekly_off(day) or day in holidays:
            continue
        current = existing.get(day)
        if current is not None and by_id[current.attendance_type_id].counts_as_present:
            continue
        values.append(
            {
                "enrollment_id": enrollment.id,
                "class_section_id": enrollment.class_section_id,
                "date": day,
                "period_id": None,
                "subject_id": None,
                "period_label": None,
                "attendance_type_id": types[core.LEAVE].id,
                "remark": None,
                "in_time": None,
                "out_time": None,
                "source": AttendanceSource.LEAVE.value,
                "leave_request_id": leave.id,
                "marked_by_user_id": actor.id,
                "created_at": now,
                "updated_at": now,
            }
        )
    return await repo.upsert_records(db, values)


async def _remove_leave_records(db: AsyncSession, leave_id: int) -> None:
    await db.execute(
        delete(StudentAttendance).where(
            StudentAttendance.leave_request_id == leave_id,
            StudentAttendance.source == AttendanceSource.LEAVE,
        )
    )
    # Records that were re-marked manually keep their row but drop the link.
    rows = (
        await db.execute(
            select(StudentAttendance).where(StudentAttendance.leave_request_id == leave_id)
        )
    ).scalars()
    for row in rows:
        row.leave_request_id = None


async def approve_leave(
    db: AsyncSession,
    actor: CurrentUser,
    leave_id: int,
    data: LeaveReview,
    queue: JobQueue | None = None,
) -> LeaveRead:
    leave = await _get_or_404(db, leave_id)
    if leave.status is not LeaveStatus.PENDING:
        raise Conflict("Only pending leave requests can be approved", code="not_pending")
    enrollment = await db.get(Enrollment, leave.enrollment_id)
    assert enrollment is not None  # noqa: S101 - FK
    leave.status = LeaveStatus.APPROVED
    leave.reviewed_by_user_id = actor.id
    leave.reviewed_at = utcnow()
    leave.review_note = data.note
    await db.flush()
    written = await _apply_leave_records(db, actor, leave, enrollment)
    await audit.record(
        db, actor, "approve", "student_leave", leave.id, {"note": data.note, "records": written}
    )
    await db.commit()
    result = await to_read(db, leave)
    await notifications.notify_leave_status(db, leave.id, queue=queue, actor_id=actor.id)
    return result


async def reject_leave(
    db: AsyncSession,
    actor: CurrentUser,
    leave_id: int,
    data: LeaveReview,
    queue: JobQueue | None = None,
) -> LeaveRead:
    leave = await _get_or_404(db, leave_id)
    if leave.status not in (LeaveStatus.PENDING, LeaveStatus.APPROVED):
        raise Conflict("This leave request can no longer be rejected", code="not_pending")
    was_approved = leave.status is LeaveStatus.APPROVED
    if was_approved:
        await _remove_leave_records(db, leave.id)
    leave.status = LeaveStatus.REJECTED
    leave.reviewed_by_user_id = actor.id
    leave.reviewed_at = utcnow()
    leave.review_note = data.note
    await audit.record(
        db,
        actor,
        "reject",
        "student_leave",
        leave.id,
        {"note": data.note, "was_approved": was_approved},
    )
    await db.commit()
    result = await to_read(db, leave)
    await notifications.notify_leave_status(db, leave.id, queue=queue, actor_id=actor.id)
    return result


async def delete_leave(db: AsyncSession, actor: CurrentUser, leave_id: int) -> None:
    leave = await _get_or_404(db, leave_id)
    await _remove_leave_records(db, leave.id)
    snapshot = audit.snapshot(leave, FIELDS)
    await db.flush()
    await db.delete(leave)
    await audit.record(db, actor, "delete", "student_leave", leave_id, snapshot)
    await db.commit()


# --- Portal --------------------------------------------------------------------------------


async def _portal_enrollment(
    db: AsyncSession, current: CurrentUser, student_id: int, year: AcademicYear
) -> Enrollment:
    await ensure_student_access(db, current, student_id)
    enrollment = await repo.student_enrollment(db, student_id, year.id)
    if enrollment is None:
        raise NotFound("The student has no enrollment in this academic year")
    return enrollment


async def portal_list(
    db: AsyncSession, current: CurrentUser, student_id: int, params: PageParams
) -> Page[LeaveRead]:
    await ensure_portal_feature(db, current, "apply_leave", "student_attendance")
    await ensure_student_access(db, current, student_id)
    stmt = repo.leave_list_stmt(
        status=None, class_section_id=None, year_id=None, student_ids=[student_id]
    )
    stmt = apply_sort(stmt, params.sort, SORTABLE, [StudentLeaveRequest.id.desc()])
    rows, total = await paginate(db, stmt, params)
    return Page[LeaveRead](
        items=[await to_read(db, r) for r in rows], total=total, page=params.page, size=params.size
    )


async def portal_create(
    db: AsyncSession,
    current: CurrentUser,
    student_id: int,
    year: AcademicYear,
    data: PortalLeaveCreate,
) -> LeaveRead:
    await ensure_portal_feature(db, current, "apply_leave", "student_attendance")
    enrollment = await _portal_enrollment(db, current, student_id, year)
    today = core.local_now(await core.get_config(db)).date()
    if data.from_date < today:
        raise ValidationFailed("Leave cannot start in the past", details={"field": "from_date"})
    leave = await _create(db, current, enrollment, data)
    await db.commit()
    return await to_read(db, leave)


async def portal_cancel(
    db: AsyncSession, current: CurrentUser, student_id: int, leave_id: int
) -> LeaveRead:
    await ensure_portal_feature(db, current, "apply_leave", "student_attendance")
    await ensure_student_access(db, current, student_id)
    leave = await db.get(StudentLeaveRequest, leave_id)
    enrollment = await db.get(Enrollment, leave.enrollment_id) if leave else None
    if leave is None or enrollment is None or enrollment.student_id != student_id:
        raise NotFound("Leave request not found")
    if leave.status is not LeaveStatus.PENDING:
        raise Conflict("Only pending leave requests can be cancelled", code="not_pending")
    leave.status = LeaveStatus.CANCELLED
    await audit.record(db, current, "cancel", "student_leave", leave.id, {})
    await db.commit()
    return await to_read(db, leave)
