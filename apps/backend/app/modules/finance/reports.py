"""Finance reports. All filtering and totals happen in SQL over proper rows (no JSON ledgers),
totals cover the whole filtered set, and every report is permission-checked in the router.

Dates are compared on ``fee_payments.paid_at`` (UTC calendar day). Reversed payments are
excluded from collection totals and reported separately.
"""

from __future__ import annotations

import csv
import io
from collections import defaultdict
from collections.abc import Iterable, Sequence
from datetime import UTC, date, datetime, time
from decimal import Decimal
from typing import Any, Literal

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import ValidationFailed
from app.modules.academic_years.models import AcademicYear
from app.modules.core_academics.models import ClassSection
from app.modules.core_students.models import Enrollment, Student
from app.modules.fees import billing
from app.modules.fees import repository as fees_repo
from app.modules.fees.models import (
    ZERO,
    FeeInvoice,
    FeeInvoiceLine,
    FeePayment,
    FeePaymentAllocation,
    FeeType,
    InvoiceStatus,
    LineKind,
    PaymentSource,
    PaymentStatus,
)
from app.modules.finance.models import Expense, ExpenseHead, Income, IncomeHead
from app.modules.finance.schemas import (
    BalanceReport,
    BalanceRow,
    DailyCollectionReport,
    DailyRow,
    FeeCollectionReport,
    FeeCollectionRow,
    FeeStatement,
    GroupTotal,
    IncomeExpenseMonth,
    IncomeExpenseReport,
    LedgerReport,
    LedgerRow,
    StatementPayment,
)
from app.modules.users.models import User

MAX_RANGE_DAYS = 366 * 3
MAX_ROWS = 20000
GroupBy = Literal["none", "method", "collector", "class", "day", "fee_type", "source"]
FEES_LABEL = "Fee collections (received fee payments, net of reversals)"


def check_range(date_from: date, date_to: date) -> None:
    if date_from > date_to:
        raise ValidationFailed("date_from must be on or before date_to", code="invalid_range")
    if (date_to - date_from).days > MAX_RANGE_DAYS:
        raise ValidationFailed("The date range is too long (max 3 years)", code="range_too_long")


def _bounds(date_from: date, date_to: date) -> tuple[datetime, datetime]:
    return (
        datetime.combine(date_from, time.min, tzinfo=UTC),
        datetime.combine(date_to, time.max, tzinfo=UTC),
    )


def _sum(values: Iterable[Decimal]) -> Decimal:
    return sum(values, ZERO)


def _groups(items: Iterable[tuple[str, str, Decimal]]) -> list[GroupTotal]:
    acc: dict[str, list[Any]] = {}
    for key, label, amount in items:
        entry = acc.setdefault(key, [label, 0, ZERO])
        entry[1] += 1
        entry[2] += amount
    return sorted(
        (GroupTotal(key=k, label=v[0], count=v[1], amount=v[2]) for k, v in acc.items()),
        key=lambda g: (-g.amount, g.label),
    )


# --- Fee collection ----------------------------------------------------------------------------


async def _collection_rows(
    db: AsyncSession,
    date_from: date,
    date_to: date,
    *,
    method: str | None = None,
    collector_id: int | None = None,
    class_section_id: int | None = None,
    source: PaymentSource | None = None,
    status: PaymentStatus = PaymentStatus.COMPLETED,
) -> list[FeeCollectionRow]:
    start, end = _bounds(date_from, date_to)
    stmt = (
        select(FeePayment, Student, Enrollment, User.username)
        .join(Student, Student.id == FeePayment.student_id)
        .outerjoin(
            Enrollment,
            (Enrollment.student_id == FeePayment.student_id)
            & (Enrollment.academic_year_id == FeePayment.academic_year_id),
        )
        .outerjoin(User, User.id == FeePayment.collected_by_id)
        .where(FeePayment.paid_at >= start, FeePayment.paid_at <= end, FeePayment.status == status)
        .order_by(FeePayment.paid_at, FeePayment.id)
        .limit(MAX_ROWS)
    )
    if method:
        stmt = stmt.where(FeePayment.method == method)
    if collector_id:
        stmt = stmt.where(FeePayment.collected_by_id == collector_id)
    if class_section_id:
        stmt = stmt.where(Enrollment.class_section_id == class_section_id)
    if source:
        stmt = stmt.where(FeePayment.source == source)
    rows = []
    for payment, student, enrollment, username in (await db.execute(stmt)).all():
        rows.append(
            FeeCollectionRow(
                payment_id=payment.id,
                receipt_no=payment.receipt_no,
                paid_at=payment.paid_at,
                student_id=student.id,
                student_name=student.full_name,
                admission_no=student.admission_no,
                class_section_label=enrollment.class_section.label if enrollment else None,
                method=payment.method.value,
                source=payment.source.value,
                provider=payment.provider,
                collected_by=username,
                reference=payment.reference,
                amount=payment.amount,
            )
        )
    return rows


async def _fee_type_groups(db: AsyncSession, payment_ids: Sequence[int]) -> list[GroupTotal]:
    if not payment_ids:
        return []
    stmt = (
        select(
            FeeInvoiceLine.kind,
            FeeType.id,
            FeeType.name,
            func.count(FeePaymentAllocation.id),
            func.sum(FeePaymentAllocation.amount),
        )
        .join(FeeInvoiceLine, FeeInvoiceLine.id == FeePaymentAllocation.invoice_line_id)
        .outerjoin(FeeType, FeeType.id == FeeInvoiceLine.fee_type_id)
        .where(FeePaymentAllocation.payment_id.in_(payment_ids))
        .group_by(FeeInvoiceLine.kind, FeeType.id, FeeType.name)
    )
    groups = []
    for kind, type_id, name, count, amount in (await db.execute(stmt)).all():
        if kind is LineKind.OPENING_BALANCE:
            key, label = "opening_balance", "Opening balance (carried forward)"
        elif kind is LineKind.FINE:
            key, label = f"fine:{type_id}", f"Fine: {name}"
        else:
            key, label = f"type:{type_id}", name or "Fee"
        groups.append(GroupTotal(key=key, label=label, count=int(count), amount=amount or ZERO))
    return sorted(groups, key=lambda g: (-g.amount, g.label))


async def fee_collection(
    db: AsyncSession,
    date_from: date,
    date_to: date,
    *,
    method: str | None,
    collector_id: int | None,
    class_section_id: int | None,
    source: PaymentSource | None,
    group_by: GroupBy,
) -> FeeCollectionReport:
    check_range(date_from, date_to)
    kwargs: dict[str, Any] = {
        "method": method,
        "collector_id": collector_id,
        "class_section_id": class_section_id,
        "source": source,
    }
    rows = await _collection_rows(db, date_from, date_to, **kwargs)
    reversed_rows = await _collection_rows(
        db, date_from, date_to, status=PaymentStatus.REVERSED, **kwargs
    )
    if group_by == "fee_type":
        groups = await _fee_type_groups(db, [r.payment_id for r in rows])
    elif group_by == "none":
        groups = []
    else:

        def key(r: FeeCollectionRow) -> tuple[str, str]:
            if group_by == "method":
                return r.method, r.method.replace("_", " ").title()
            if group_by == "collector":
                return (r.collected_by or "online", r.collected_by or "Online (gateway)")
            if group_by == "class":
                return (r.class_section_label or "-", r.class_section_label or "-")
            if group_by == "source":
                return r.source, r.source.title()
            day = r.paid_at.date().isoformat()
            return day, day

        groups = _groups((*key(r), r.amount) for r in rows)
    return FeeCollectionReport(
        date_from=date_from,
        date_to=date_to,
        group_by=group_by,
        rows=rows,
        groups=groups,
        count=len(rows),
        total=_sum(r.amount for r in rows),
        reversed_count=len(reversed_rows),
        reversed_total=_sum(r.amount for r in reversed_rows),
    )


async def daily_collection(
    db: AsyncSession, date_from: date, date_to: date
) -> DailyCollectionReport:
    check_range(date_from, date_to)
    start, end = _bounds(date_from, date_to)
    day = func.date(func.timezone("UTC", FeePayment.paid_at))
    stmt = (
        select(day, FeePayment.method, func.count(), func.sum(FeePayment.amount))
        .where(
            FeePayment.paid_at >= start,
            FeePayment.paid_at <= end,
            FeePayment.status == PaymentStatus.COMPLETED,
        )
        .group_by(day, FeePayment.method)
        .order_by(day)
    )
    per_day: dict[date, DailyRow] = {}
    for d, method, count, amount in (await db.execute(stmt)).all():
        row = per_day.setdefault(d, DailyRow(day=d, count=0, total=ZERO, by_method={}))
        row.count += int(count)
        row.total += amount
        row.by_method[method.value] = row.by_method.get(method.value, ZERO) + amount
    rows = [per_day[d] for d in sorted(per_day)]
    return DailyCollectionReport(
        date_from=date_from, date_to=date_to, rows=rows, total=_sum(r.total for r in rows)
    )


# --- Balances ----------------------------------------------------------------------------------


async def balance_report(
    db: AsyncSession,
    year: AcademicYear,
    *,
    class_id: int | None,
    class_section_id: int | None,
    as_of: date | None,
    only_with_balance: bool,
) -> BalanceReport:
    as_of = billing.check_as_of(as_of)
    stmt = (
        select(FeeInvoice)
        .join(Enrollment, Enrollment.id == FeeInvoice.enrollment_id)
        .join(ClassSection, ClassSection.id == Enrollment.class_section_id)
        .where(FeeInvoice.academic_year_id == year.id, FeeInvoice.status == InvoiceStatus.ACTIVE)
        .order_by(FeeInvoice.student_id, FeeInvoice.id)
    )
    if class_id:
        stmt = stmt.where(ClassSection.class_id == class_id)
    if class_section_id:
        stmt = stmt.where(Enrollment.class_section_id == class_section_id)
    invoices = list((await db.execute(stmt)).scalars().all())
    by_student: dict[int, list[FeeInvoice]] = defaultdict(list)
    for inv in invoices:
        by_student[inv.student_id].append(inv)
    students = await fees_repo.students_by_id(db, by_student)
    enrollments = await fees_repo.enrollments_by_student(db, by_student, year.id)
    rows: list[BalanceRow] = []
    for student_id, student_invoices in by_student.items():
        lines = [line for inv in student_invoices for line in inv.lines]
        posted = billing.posted_fines_by_parent(lines)
        accrued = _sum(
            billing.line_accrued_fine(line, posted.get(line.id, ZERO), as_of) for line in lines
        )
        balance = _sum(line.balance for line in lines)
        if only_with_balance and balance <= 0 and accrued <= 0:
            continue
        student = students[student_id]
        enrollment = enrollments.get(student_id)
        rows.append(
            BalanceRow(
                student_id=student_id,
                admission_no=student.admission_no,
                full_name=student.full_name,
                class_section_label=enrollment.class_section.label if enrollment else "",
                total_amount=_sum(line.amount for line in lines),
                total_discount=_sum(line.discount_amount for line in lines),
                total_paid=_sum(line.paid_amount for line in lines),
                total_carried=_sum(line.carried_forward_amount for line in lines),
                balance=balance,
                accrued_fine=accrued,
                overdue_balance=_sum(
                    line.balance for line in lines if line.due_date < as_of and line.balance > 0
                ),
            )
        )
    rows.sort(key=lambda r: (r.class_section_label, r.full_name))
    return BalanceReport(
        academic_year_id=year.id,
        as_of=as_of,
        rows=rows,
        by_class=_groups((r.class_section_label, r.class_section_label, r.balance) for r in rows),
        total_amount=_sum(r.total_amount for r in rows),
        total_paid=_sum(r.total_paid for r in rows),
        total_balance=_sum(r.balance for r in rows),
        total_accrued_fine=_sum(r.accrued_fine for r in rows),
    )


async def fee_statement(
    db: AsyncSession, student_id: int, year: AcademicYear, as_of: date | None
) -> FeeStatement:
    account = await billing.student_account(db, student_id, year, as_of)
    payments = (
        (
            await db.execute(
                select(FeePayment)
                .where(FeePayment.student_id == student_id)
                .order_by(FeePayment.paid_at, FeePayment.id)
            )
        )
        .scalars()
        .all()
    )
    items = [
        StatementPayment(
            payment_id=p.id,
            receipt_no=p.receipt_no,
            paid_at=p.paid_at,
            method=p.method.value,
            status=p.status.value,
            amount=p.amount,
        )
        for p in payments
    ]
    return FeeStatement(
        account=account,
        payments=items,
        total_paid=_sum(p.amount for p in items if p.status == PaymentStatus.COMPLETED.value),
    )


# --- Income / expense --------------------------------------------------------------------------


async def ledger_report(
    db: AsyncSession, kind: Literal["income", "expense"], date_from: date, date_to: date,
    head_id: int | None,
) -> LedgerReport:  # fmt: skip
    check_range(date_from, date_to)
    entry = Income if kind == "income" else Expense
    head = IncomeHead if kind == "income" else ExpenseHead
    stmt = (
        select(entry, head.name)
        .join(head, head.id == entry.head_id)
        .where(
            entry.deleted_at.is_(None),
            entry.entry_date >= date_from,
            entry.entry_date <= date_to,
        )
        .order_by(entry.entry_date, entry.id)
        .limit(MAX_ROWS)
    )
    if head_id:
        stmt = stmt.where(entry.head_id == head_id)
    rows = [
        LedgerRow(
            id=e.id,
            entry_date=e.entry_date,
            head_id=e.head_id,
            head_name=name,
            name=e.name,
            invoice_no=e.invoice_no,
            amount=e.amount,
        )
        for e, name in (await db.execute(stmt)).all()
    ]
    return LedgerReport(
        date_from=date_from,
        date_to=date_to,
        rows=rows,
        by_head=_groups((str(r.head_id), r.head_name, r.amount) for r in rows),
        total=_sum(r.amount for r in rows),
    )


def _month_key(value: date | datetime) -> str:
    return f"{value.year:04d}-{value.month:02d}"


async def income_vs_expense(
    db: AsyncSession, date_from: date, date_to: date
) -> IncomeExpenseReport:
    income = await ledger_report(db, "income", date_from, date_to, None)
    expense = await ledger_report(db, "expense", date_from, date_to, None)
    start, end = _bounds(date_from, date_to)
    fee_rows = (
        await db.execute(
            select(FeePayment.paid_at, FeePayment.amount).where(
                FeePayment.paid_at >= start,
                FeePayment.paid_at <= end,
                FeePayment.status == PaymentStatus.COMPLETED,
            )
        )
    ).all()
    fees_total = _sum(amount for _, amount in fee_rows)
    months: dict[str, dict[str, Decimal]] = defaultdict(
        lambda: {"income": ZERO, "fees": ZERO, "expense": ZERO}
    )
    for r in income.rows:
        months[_month_key(r.entry_date)]["income"] += r.amount
    for r in expense.rows:
        months[_month_key(r.entry_date)]["expense"] += r.amount
    for paid_at, amount in fee_rows:
        months[_month_key(paid_at.astimezone(UTC))]["fees"] += amount
    month_rows = [
        IncomeExpenseMonth(
            month=m,
            income=v["income"],
            fee_collections=v["fees"],
            expense=v["expense"],
            net=v["income"] + v["fees"] - v["expense"],
        )
        for m, v in sorted(months.items())
    ]
    total_income_all = income.total + fees_total
    return IncomeExpenseReport(
        date_from=date_from,
        date_to=date_to,
        income_by_head=income.by_head,
        expense_by_head=expense.by_head,
        fee_collections=fees_total,
        fee_collections_label=FEES_LABEL,
        total_income=income.total,
        total_income_including_fees=total_income_all,
        total_expense=expense.total,
        net=total_income_all - expense.total,
        months=month_rows,
    )


# --- CSV ---------------------------------------------------------------------------------------


def to_csv(headers: Sequence[str], rows: Iterable[Sequence[Any]]) -> str:
    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow(headers)
    for row in rows:
        writer.writerow([_csv_cell(v) for v in row])
    return buffer.getvalue()


def _csv_cell(value: Any) -> str:
    if value is None:
        return ""
    text = value.isoformat() if isinstance(value, date | datetime) else str(value)
    # Neutralise spreadsheet formula injection.
    if text and text[0] in "=+-@\t\r" and not _is_number(text):
        return "'" + text
    return text


def _is_number(text: str) -> bool:
    try:
        Decimal(text)
    except ArithmeticError:
        return False
    return True
