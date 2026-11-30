"""Exam notification hooks: ``exam_result_published`` (replaces the former
``exams.results_published`` domain-event log line).

Runs after the publish commit through ``communications.notify_safely``; never raises. The
dedupe key is per exam and student, so publish -> unpublish -> publish does not notify twice.
"""

from __future__ import annotations

from functools import partial

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.modules.communications.notify import notification_hook, notify_safely
from app.modules.communications.recipients import student_recipients
from app.modules.core_academics.models import ClassSection
from app.modules.core_students.models import Enrollment, Student
from app.modules.exams.models import Exam, ExamStudent
from app.workers.queue import JobQueue

RESULT_EVENT = "exam_result_published"
PORTAL_LINK = "/portal/exams"


@notification_hook("exams.result_published")
async def notify_results_published(
    db: AsyncSession, exam_id: int, *, queue: JobQueue | None = None, actor_id: int | None = None
) -> None:
    async with db.begin_nested():
        exam = await db.get(Exam, exam_id)
        if exam is None or not exam.is_published:
            return
        exam_name = exam.name
        rows = (
            await db.execute(
                select(Student, ClassSection)
                .select_from(ExamStudent)
                .join(Enrollment, Enrollment.id == ExamStudent.enrollment_id)
                .join(Student, Student.id == Enrollment.student_id)
                .join(ClassSection, ClassSection.id == Enrollment.class_section_id)
                .where(ExamStudent.exam_id == exam_id, Student.deleted_at.is_(None))
                .order_by(Student.id)
            )
        ).all()
        people = [(r[0].id, r[0].full_name, r[0].admission_no, r[1].label) for r in rows]
    result_url = f"{get_settings().frontend_url.rstrip('/')}{PORTAL_LINK}"
    for student_id, name, admission_no, label in people:
        await notify_safely(
            db,
            RESULT_EVENT,
            partial(student_recipients, db, [student_id]),
            {
                "student_name": name,
                "admission_no": admission_no,
                "class_section": label,
                "exam_name": exam_name,
                "result_url": result_url,
            },
            queue=queue,
            dedupe_key=f"{RESULT_EVENT}:{exam_id}:{student_id}",
            link=PORTAL_LINK,
            actor_id=actor_id,
        )
