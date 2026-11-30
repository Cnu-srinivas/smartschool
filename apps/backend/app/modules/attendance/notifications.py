"""Attendance notification hooks (``absent_student``, ``leave_status``).

They replace the former ``domain_event`` log lines. Every hook runs after the business
commit, goes through ``communications.notify_safely`` and never raises. Notification
Settings (channels, student/guardian flags) and the admin-editable templates apply.
"""

from __future__ import annotations

from collections.abc import Iterable
from datetime import date
from functools import partial

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.attendance.models import StudentLeaveRequest
from app.modules.communications.notify import notification_hook, notify_safely
from app.modules.communications.recipients import student_recipients
from app.modules.core_academics.models import ClassSection
from app.modules.core_students.models import Enrollment, Student
from app.workers.queue import JobQueue

ABSENT_EVENT = "absent_student"
LEAVE_EVENT = "leave_status"


def absent_dedupe_key(student_id: int, day: date) -> str:
    """One absence notification per student per day (period mode included)."""
    return f"{ABSENT_EVENT}:{student_id}:{day.isoformat()}"


@notification_hook("attendance.absent")
async def notify_absences(
    db: AsyncSession,
    enrollment_ids: Iterable[int],
    day: date,
    *,
    period: str | None = None,
    queue: JobQueue | None = None,
    actor_id: int | None = None,
) -> None:
    ids = list(dict.fromkeys(enrollment_ids))
    if not ids:
        return
    async with db.begin_nested():
        rows = (
            await db.execute(
                select(Student, ClassSection)
                .join(Enrollment, Enrollment.student_id == Student.id)
                .join(ClassSection, ClassSection.id == Enrollment.class_section_id)
                .where(Enrollment.id.in_(ids), Student.deleted_at.is_(None))
                .order_by(Student.id)
            )
        ).all()
        people = [(r[0].id, r[0].full_name, r[0].admission_no, r[1].label) for r in rows]
    for student_id, name, admission_no, label in people:
        await notify_safely(
            db,
            ABSENT_EVENT,
            partial(student_recipients, db, [student_id]),
            {
                "student_name": name,
                "admission_no": admission_no,
                "class_section": label,
                "date": day.isoformat(),
                "period": period or "",
            },
            queue=queue,
            dedupe_key=absent_dedupe_key(student_id, day),
            link="/portal/attendance",
            actor_id=actor_id,
        )


@notification_hook("attendance.leave_status")
async def notify_leave_status(
    db: AsyncSession,
    leave_id: int,
    *,
    queue: JobQueue | None = None,
    actor_id: int | None = None,
) -> None:
    """``leave_status`` to the student and guardians when a request is approved/rejected."""
    async with db.begin_nested():
        row = (
            await db.execute(
                select(StudentLeaveRequest, Student)
                .join(Enrollment, Enrollment.id == StudentLeaveRequest.enrollment_id)
                .join(Student, Student.id == Enrollment.student_id)
                .where(StudentLeaveRequest.id == leave_id)
            )
        ).first()
        if row is None:
            return
        leave, student = row[0], row[1]
        status = leave.status.value
    await notify_safely(
        db,
        LEAVE_EVENT,
        partial(student_recipients, db, [student.id]),
        {
            "applicant_name": student.full_name,
            "student_name": student.full_name,
            "status": status,
            "from_date": leave.from_date.isoformat(),
            "to_date": leave.to_date.isoformat(),
            "remarks": leave.review_note or "",
        },
        queue=queue,
        # A revoked approval (approved -> rejected) is a new status and is sent again.
        dedupe_key=f"{LEAVE_EVENT}:student:{leave_id}:{status}",
        link="/portal/attendance",
        actor_id=actor_id,
    )
