"""Due-date reminders for open loans (run daily by ``jobs.send_library_due_reminders``).

- *due soon*: loans due in ``DAYS_BEFORE`` days get one reminder;
- *overdue*: open loans get a reminder on the first day late and then every 7 days.

Messages go through ``notify_safely`` with the ``library_due`` event so admins can edit the
templates and channels (registered in ``communications/events.py``; if it is ever removed the
job only counts the loans and logs ``library_due_event_missing``). Every send has a dedupe
key per loan, due date and day, so a re-run never sends twice.
"""

from __future__ import annotations

from datetime import date, timedelta
from functools import partial
from typing import Any

import structlog
from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.communications.events import get_event
from app.modules.communications.notify import notify_safely
from app.modules.communications.recipients import staff_recipients, student_recipients
from app.modules.library import calc
from app.modules.library.common import PersonColumns, currency, effective_policy
from app.modules.library.models import (
    LibraryBook,
    LibraryBookCopy,
    LibraryLoan,
    LibraryLoanStatus,
    LibraryMember,
    LibraryMemberType,
)
from app.modules.library.repository import member_name_columns
from app.modules.library.schemas import LibraryDueReminderResult
from app.workers.queue import JobQueue

logger = structlog.get_logger(__name__)

EVENT_KEY = "library_due"
DAYS_BEFORE = 1
OVERDUE_REPEAT_DAYS = 7
PORTAL_LINK = "/portal/library"


def is_overdue_reminder_day(days_overdue: int) -> bool:
    return days_overdue == 1 or (days_overdue > 0 and days_overdue % OVERDUE_REPEAT_DAYS == 0)


async def _candidates(db: AsyncSession, run_on: date) -> list[Any]:
    from app.modules.core_staff.models import Staff
    from app.modules.core_students.models import Student

    stmt = (
        select(
            LibraryLoan,
            LibraryBook.title,
            LibraryBookCopy.accession_no,
            LibraryMember,
            *member_name_columns(),
        )
        .join(LibraryBook, LibraryBook.id == LibraryLoan.book_id)
        .join(LibraryBookCopy, LibraryBookCopy.id == LibraryLoan.copy_id)
        .join(LibraryMember, LibraryMember.id == LibraryLoan.member_id)
        .outerjoin(Student, Student.id == LibraryMember.student_id)
        .outerjoin(Staff, Staff.id == LibraryMember.staff_id)
        .where(
            LibraryLoan.status == LibraryLoanStatus.ISSUED,
            or_(
                LibraryLoan.due_on == run_on + timedelta(days=DAYS_BEFORE),
                LibraryLoan.due_on < run_on,
            ),
        )
        .order_by(LibraryLoan.id)
    )
    return list((await db.execute(stmt)).all())


async def run_due_reminders(
    db: AsyncSession, queue: JobQueue | None, run_on: date
) -> LibraryDueReminderResult:
    registered = get_event(EVENT_KEY) is not None
    rows = await _candidates(db, run_on)
    policies = {t: await effective_policy(db, t) for t in LibraryMemberType}
    money_code = await currency(db)
    due_soon = overdue = notified = skipped = 0
    for row in rows:
        loan: LibraryLoan = row[0]
        title, accession, member = row[1], row[2], row[3]
        person = PersonColumns(row[4:15])
        days = calc.overdue_days(loan.due_on, run_on)
        if days == 0:
            kind = "due_soon"
            due_soon += 1
        elif is_overdue_reminder_day(days):
            kind = "overdue"
            overdue += 1
        else:
            continue
        if not registered:
            skipped += 1
            continue
        policy = policies[member.member_type]
        context = {
            "member_name": person.full_name,
            "student_name": person.full_name,
            "book_title": title,
            "accession_no": accession,
            "issued_on": loan.issued_on.isoformat(),
            "due_date": loan.due_on.isoformat(),
            "days_overdue": days,
            "fine_amount": format(
                calc.overdue_fine(days, policy.fine_per_day, policy.max_fine), "f"
            ),
            "currency": money_code,
            "reminder_kind": kind,
        }
        if member.member_type is LibraryMemberType.STUDENT and member.student_id:
            recipients: Any = partial(student_recipients, db, [member.student_id])
            link: str | None = PORTAL_LINK
        elif member.staff_id:
            recipients = partial(staff_recipients, db, [member.staff_id])
            link = None
        else:  # pragma: no cover - CHECK constraint guarantees a target
            continue
        result = await notify_safely(
            db,
            EVENT_KEY,
            recipients,
            context,
            queue=queue,
            dedupe_key=f"library_due:{loan.id}:{loan.due_on.isoformat()}:{run_on.isoformat()}",
            link=link,
        )
        if result is not None and result.batch_id:
            notified += 1
        else:
            skipped += 1
    if not registered and (due_soon or overdue):
        logger.warning("library_due_event_missing", loans=due_soon + overdue)
    return LibraryDueReminderResult(
        run_on=run_on,
        due_soon=due_soon,
        overdue=overdue,
        notified=notified,
        skipped=skipped,
        event_registered=registered,
    )
