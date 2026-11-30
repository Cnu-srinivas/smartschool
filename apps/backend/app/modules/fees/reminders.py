"""Fee reminders: lines due in N days / overdue by N days get one reminder per rule.

Messages go through the communications module: ``notify("fee_due_reminder")`` to the student
and guardians, so the admin-editable templates and the Notification Settings (channels,
recipient kinds) apply. The rule's ``send_email`` / ``send_sms`` switches narrow the channels
further; in-app notifications follow the event settings.
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal
from functools import partial
from typing import Any

import structlog
from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.deps import get_school_settings_row
from app.modules.communications.models import MessageLog, MessageStatus
from app.modules.communications.notify import notify_safely
from app.modules.communications.recipients import student_recipients
from app.modules.fees import calc, notifications
from app.modules.fees import repository as repo
from app.modules.fees.models import (
    FeeInvoice,
    FeeInvoiceLine,
    FeeReminderLog,
    FeeReminderRule,
    InvoiceStatus,
    LineKind,
    ReminderKind,
)
from app.modules.fees.schemas import ReminderRunResult
from app.workers.queue import JobQueue

logger = structlog.get_logger(__name__)


def target_due_date(rule: FeeReminderRule, run_on: date) -> date:
    delta = timedelta(days=rule.days)
    return run_on + delta if rule.kind is ReminderKind.BEFORE else run_on - delta


async def _claim_lines(
    db: AsyncSession, rule: FeeReminderRule, run_on: date
) -> list[FeeInvoiceLine]:
    """Due lines for this rule not yet reminded; claims them by inserting log rows."""
    due = target_due_date(rule, run_on)
    stmt = (
        select(FeeInvoiceLine, FeeInvoice.student_id)
        .join(FeeInvoice, FeeInvoice.id == FeeInvoiceLine.invoice_id)
        .where(
            FeeInvoice.status == InvoiceStatus.ACTIVE,
            FeeInvoiceLine.kind != LineKind.FINE,
            FeeInvoiceLine.due_date == due,
            repo.line_balance_expr() > 0,
        )
        .order_by(FeeInvoiceLine.id)
    )
    rows = (await db.execute(stmt)).all()
    claimed = []
    for line, student_id in rows:
        inserted = await db.execute(
            pg_insert(FeeReminderLog)
            .values(
                rule_id=rule.id,
                invoice_line_id=line.id,
                student_id=student_id,
                sent_on=run_on,
                channels=",".join(
                    c for c, on in (("email", rule.send_email), ("sms", rule.send_sms)) if on
                ),
            )
            .on_conflict_do_nothing(index_elements=["rule_id", "invoice_line_id"])
            .returning(FeeReminderLog.id)
        )
        if inserted.scalar_one_or_none() is not None:
            claimed.append(line)
    return claimed


async def run_reminders(db: AsyncSession, queue: JobQueue, run_on: date) -> ReminderRunResult:
    rules = (
        (await db.execute(select(FeeReminderRule).where(FeeReminderRule.is_active.is_(True))))
        .scalars()
        .all()
    )
    school = await get_school_settings_row(db)
    currency = school.currency_code if school else ""
    year_id = school.current_academic_year_id if school else None
    outbox: list[_Reminder] = []
    total_lines = 0
    students_seen: set[int] = set()
    for rule in rules:
        lines = await _claim_lines(db, rule, run_on)
        total_lines += len(lines)
        invoice_students: dict[int, int] = {}
        if lines:
            result = await db.execute(
                select(FeeInvoice.id, FeeInvoice.student_id).where(
                    FeeInvoice.id.in_({line.invoice_id for line in lines})
                )
            )
            invoice_students = dict(result.all())
        by_student: dict[int, list[FeeInvoiceLine]] = defaultdict(list)
        for line in lines:
            by_student[invoice_students[line.invoice_id]].append(line)
        students = await repo.students_by_id(db, by_student)
        channels = [c for c, on in (("email", rule.send_email), ("sms", rule.send_sms)) if on]
        channels.append("in_app")
        for student_id, student_lines in by_student.items():
            student = students.get(student_id)
            if student is None:
                continue
            students_seen.add(student_id)
            total_due: Decimal = calc.total(line.balance for line in student_lines)
            first_due = min(line.due_date for line in student_lines)
            names = [line.description for line in student_lines]
            context = {
                "student_name": student.full_name,
                "admission_no": student.admission_no,
                "class_section": (
                    await notifications.class_section_label(db, student_id, year_id)
                    if year_id
                    else ""
                ),
                "fee_name": ", ".join(names)[:200],
                "due_date": first_due.isoformat(),
                "amount_due": format(total_due, "f"),
                "currency": currency,
            }
            line_ids = ",".join(str(line.id) for line in student_lines)
            outbox.append(
                _Reminder(
                    student_id=student_id,
                    context=context,
                    channels=channels,
                    dedupe_key=f"fee_reminder:{rule.id}:{run_on.isoformat()}:{line_ids}"[:150],
                )
            )
    # Commit the claims first: a crash after this point can only drop a reminder, never
    # send it twice (the notify dedupe key also protects a retried send).
    await db.commit()
    emails = sms = 0
    for reminder in outbox:
        sent = await notify_safely(
            db,
            notifications.REMINDER_EVENT,
            partial(student_recipients, db, [reminder.student_id]),
            reminder.context,
            reminder.channels,
            queue=queue,
            dedupe_key=reminder.dedupe_key,
            link=notifications.PORTAL_LINK,
        )
        if sent is None or not sent.batch_id:
            continue
        counts = await _queued_by_channel(db, sent.batch_id)
        emails += counts.get("email", 0)
        sms += counts.get("sms", 0)
    return ReminderRunResult(
        run_on=run_on, lines=total_lines, students=len(students_seen), emails=emails, sms=sms
    )


@dataclass(frozen=True, slots=True)
class _Reminder:
    student_id: int
    context: dict[str, Any]
    channels: list[str]
    dedupe_key: str


async def _queued_by_channel(db: AsyncSession, batch_id: str) -> dict[str, int]:
    """Messages of a batch that were queued or sent (not skipped/failed), per channel."""
    rows = await db.execute(
        select(MessageLog.channel, func.count())
        .where(
            MessageLog.batch_id == batch_id,
            MessageLog.status.in_([MessageStatus.QUEUED, MessageStatus.SENT]),
        )
        .group_by(MessageLog.channel)
    )
    return {str(getattr(channel, "value", channel)): int(n) for channel, n in rows.all()}
