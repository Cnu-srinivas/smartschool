"""Notification hooks of the students module (through ``communications.notify_safely``).

Called after the business transaction has been committed; they never raise.
"""

from __future__ import annotations

from functools import partial

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.deps import CurrentUser
from app.modules.academic_years.models import AcademicYear
from app.modules.communications.notify import notification_hook, notify_safely
from app.modules.communications.recipients import student_recipients
from app.modules.core_academics.models import ClassSection
from app.modules.core_students.models import Enrollment, Student
from app.workers.queue import JobQueue

ADMISSION_EVENT = "student_admission"


@notification_hook("students.admission")
async def notify_admission(
    db: AsyncSession,
    queue: JobQueue | None,
    actor: CurrentUser | None,
    student_id: int,
    year: AcademicYear,
) -> None:
    """``student_admission`` to the student and their guardians (once per student)."""
    async with db.begin_nested():
        row = (
            await db.execute(
                select(Student, ClassSection)
                .join(Enrollment, Enrollment.student_id == Student.id)
                .join(ClassSection, ClassSection.id == Enrollment.class_section_id)
                .where(Student.id == student_id, Enrollment.academic_year_id == year.id)
            )
        ).first()
        if row is None:
            return
        student, cs = row[0], row[1]
        context = {
            "student_name": student.full_name,
            "admission_no": student.admission_no,
            "class_section": cs.label,
            "admission_date": (student.admission_date or year.start_date).isoformat(),
            "academic_year": year.name,
        }
    await notify_safely(
        db,
        ADMISSION_EVENT,
        partial(student_recipients, db, [student_id]),
        context,
        queue=queue,
        dedupe_key=f"{ADMISSION_EVENT}:{student_id}",
        link="/portal",
        actor_id=actor.id if actor else None,
    )
