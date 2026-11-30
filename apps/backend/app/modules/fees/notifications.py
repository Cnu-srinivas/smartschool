"""Fees notification hooks (``fee_payment_received``, ``fee_due_reminder``).

Payment notifications run after the payment's commit, through
``communications.notify_safely`` (never raise). They are idempotent per payment
(``dedupe_key=fee_payment:<id>``), so a replayed webhook or a re-check never notifies twice.
"""

from __future__ import annotations

from functools import partial

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.communications.notify import notification_hook, notify_safely
from app.modules.communications.recipients import student_recipients
from app.modules.core_academics.models import ClassSection
from app.modules.core_students.models import Enrollment, Student
from app.modules.fees.models import FeePayment, PaymentStatus
from app.workers.queue import JobQueue

PAYMENT_EVENT = "fee_payment_received"
REMINDER_EVENT = "fee_due_reminder"
PORTAL_LINK = "/portal/fees"


async def class_section_label(db: AsyncSession, student_id: int, year_id: int) -> str:
    cs = (
        await db.execute(
            select(ClassSection)
            .join(Enrollment, Enrollment.class_section_id == ClassSection.id)
            .where(Enrollment.student_id == student_id, Enrollment.academic_year_id == year_id)
        )
    ).scalar_one_or_none()
    return cs.label if cs else ""


@notification_hook("fees.payment_received")
async def notify_payment_received(
    db: AsyncSession, payment_id: int, *, queue: JobQueue | None = None, actor_id: int | None = None
) -> None:
    async with db.begin_nested():
        row = (
            await db.execute(
                select(FeePayment, Student)
                .join(Student, Student.id == FeePayment.student_id)
                .where(FeePayment.id == payment_id)
            )
        ).first()
        if row is None or row[0].status is not PaymentStatus.COMPLETED:
            return
        payment, student = row[0], row[1]
        context = {
            "student_name": student.full_name,
            "admission_no": student.admission_no,
            "class_section": await class_section_label(db, student.id, payment.academic_year_id),
            "amount": format(payment.amount, "f"),
            "currency": payment.currency,
            "receipt_no": payment.receipt_no,
            "paid_on": payment.paid_at.date().isoformat(),
        }
        student_id = student.id
    await notify_safely(
        db,
        PAYMENT_EVENT,
        partial(student_recipients, db, [student_id]),
        context,
        queue=queue,
        dedupe_key=f"fee_payment:{payment_id}",
        link=PORTAL_LINK,
        actor_id=actor_id,
    )
