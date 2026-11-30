"""Collecting money: payments + allocations, receipts, reversal, offline (bank slip) approval.

Concurrency: every path that changes a line's ``paid_amount`` first locks the lines with
``SELECT ... FOR UPDATE`` (ordered by id), re-reads the fresh values and validates against
them, so two cashiers (or a cashier and a gateway webhook) cannot both settle the same balance.
Receipt numbers come from ``fee_receipt_sequences`` via ``INSERT ... ON CONFLICT DO UPDATE ...
RETURNING``, which holds the row lock until commit: numbers are gap-free per academic year.
"""

from __future__ import annotations

import json
from collections import defaultdict
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime, time
from decimal import Decimal
from typing import Any

import structlog
from fastapi import UploadFile
from pydantic import TypeAdapter, ValidationError
from sqlalchemy import Select, or_, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import audit, pdf
from app.core.audit import AuditActor
from app.core.db import utcnow
from app.core.deps import CurrentUser, get_school_settings_row, resolve_academic_year
from app.core.errors import Conflict, NotFound, ServiceUnavailable, ValidationFailed
from app.core.pagination import Page, PageParams, apply_sort, like_pattern, paginate
from app.core.storage import FileKind, Storage
from app.modules.core_students.models import Enrollment, Student
from app.modules.fees import calc, notifications
from app.modules.fees import repository as repo
from app.modules.fees.billing import new_fine_line
from app.modules.fees.models import (
    ZERO,
    FeeInvoiceLine,
    FeePayment,
    FeePaymentAllocation,
    FeeReceiptSequence,
    LineKind,
    OfflinePaymentSubmission,
    OfflineStatus,
    PaymentMethod,
    PaymentSource,
    PaymentStatus,
)
from app.modules.fees.schemas import (
    AllocationInput,
    AllocationRead,
    ApproveOffline,
    CollectPayment,
    OfflineSubmissionRead,
    PaymentRead,
    RejectOffline,
    RequestedLine,
    ReversePayment,
)
from app.modules.files import service as file_service
from app.modules.system_config.print_templates import get_print_template
from app.modules.users.models import User
from app.workers.queue import JobQueue

logger = structlog.get_logger(__name__)
SLIP_EXTENSIONS = {"pdf", "jpg", "jpeg", "png", "webp"}


def _today() -> date:
    return utcnow().date()


async def school_currency(db: AsyncSession) -> str:
    row = await get_school_settings_row(db)
    return (row.currency_code if row else "USD").upper()


# --- Core: record a payment --------------------------------------------------------------------


@dataclass(slots=True)
class _Planned:
    line: FeeInvoiceLine
    amount: Decimal


async def next_receipt_number(
    db: AsyncSession, academic_year_id: int, year_name: str
) -> tuple[int, str]:
    stmt = (
        pg_insert(FeeReceiptSequence)
        .values(academic_year_id=academic_year_id, last_value=1)
        .on_conflict_do_update(
            index_elements=[FeeReceiptSequence.academic_year_id],
            set_={"last_value": FeeReceiptSequence.last_value + 1, "updated_at": utcnow()},
        )
        .returning(FeeReceiptSequence.last_value)
    )
    seq = int((await db.execute(stmt)).scalar_one())
    return seq, f"{year_name}/{seq:06d}"


async def _plan_allocations(
    db: AsyncSession,
    student_id: int,
    allocations: Sequence[AllocationInput],
    as_of: date,
    *,
    strict: bool,
) -> list[_Planned]:
    ids = [a.line_id for a in allocations]
    lines = {line.id: line for line in await repo.lock_lines_for_student(db, student_id, ids)}
    missing = sorted(set(ids) - set(lines))
    if missing:
        raise ValidationFailed(
            "Some lines do not belong to this student's active invoices",
            code="unknown_lines",
            details={"line_ids": missing},
        )
    fine_parents = [a.line_id for a in allocations if a.fine_amount > 0]
    children: dict[int, list[FeeInvoiceLine]] = defaultdict(list)
    for child in await repo.fine_lines_for(db, fine_parents):
        if child.parent_line_id is not None:
            children[child.parent_line_id].append(child)

    planned: dict[int, _Planned] = {}

    def add(line: FeeInvoiceLine, amount: Decimal) -> None:
        if amount <= 0:
            return
        if line.id in planned:
            planned[line.id].amount += amount
        else:
            planned[line.id] = _Planned(line, amount)

    for item in allocations:
        line = lines[item.line_id]
        if item.amount > 0:
            available = line.balance - (planned[line.id].amount if line.id in planned else ZERO)
            if item.amount > available:
                if strict:
                    raise ValidationFailed(
                        "Allocation exceeds the line's outstanding balance",
                        code="over_allocation",
                        details={"line_id": line.id, "balance": str(available)},
                    )
                add(line, max(available, ZERO))
            else:
                add(line, item.amount)
        if item.fine_amount > 0:
            if line.kind is LineKind.FINE:
                raise ValidationFailed(
                    "Use amount (not fine_amount) to pay a posted fine line",
                    code="invalid_fine_allocation",
                    details={"line_id": line.id},
                )
            posted = children[line.id]
            accrued = calc.accrued_fine(
                line.fine_rule,
                line.amount,
                line.due_date,
                as_of,
                balance=line.balance,
                posted_fines=calc.total(c.amount for c in posted),
            )
            outstanding = calc.total(c.balance for c in posted) + accrued
            wanted = item.fine_amount
            if wanted > outstanding:
                if strict:
                    raise ValidationFailed(
                        "Fine amount exceeds the fine due",
                        code="fine_exceeds_due",
                        details={"line_id": line.id, "fine_due": str(outstanding)},
                    )
                wanted = outstanding
            if wanted <= 0:
                continue
            if accrued > 0 and wanted > calc.total(c.balance for c in posted):
                fine_line = new_fine_line(line, accrued, as_of)
                db.add(fine_line)
                await db.flush()
                posted.append(fine_line)
            for child in posted:
                if wanted <= 0:
                    break
                take = min(child.balance, wanted)
                add(child, take)
                wanted -= take
    return list(planned.values())


async def record_payment(
    db: AsyncSession,
    *,
    actor: AuditActor | None,
    student_id: int,
    allocations: Sequence[AllocationInput],
    method: PaymentMethod,
    source: PaymentSource,
    paid_at: datetime,
    collected_by_id: int | None,
    reference: str | None = None,
    note: str | None = None,
    amount: Decimal | None = None,
    expected_total: Decimal | None = None,
    provider: str | None = None,
    provider_payment_id: str | None = None,
    strict: bool = True,
) -> FeePayment:
    """Lock, validate, allocate and number one payment. The caller commits.

    ``strict`` (counter/offline): any over-allocation is an error and the payment amount is the
    allocated total. Non-strict (verified online money): allocations are clipped to what is
    still due, and whatever cannot be allocated stays on the payment as ``unallocated_amount``.
    """
    student = await repo.get_student(db, student_id)
    if student is None:
        raise NotFound("Student not found")
    plan = await _plan_allocations(db, student_id, allocations, paid_at.date(), strict=strict)
    allocated = calc.total(p.amount for p in plan)
    if expected_total is not None and expected_total != allocated:
        raise Conflict(
            "The total changed since the screen was loaded; review and try again",
            code="total_mismatch",
            details={"expected_total": str(expected_total), "server_total": str(allocated)},
        )
    total_amount = allocated if amount is None else amount
    if allocated > total_amount:  # pragma: no cover - defensive
        raise ValidationFailed("Allocations exceed the payment amount")
    if total_amount <= 0:
        raise ValidationFailed(
            "Nothing to collect: the selected lines are settled", code="nothing_due"
        )
    year = await resolve_academic_year(db, None)
    seq, receipt_no = await next_receipt_number(db, year.id, year.name)
    payment = FeePayment(
        receipt_no=receipt_no,
        receipt_seq=seq,
        academic_year_id=year.id,
        student_id=student_id,
        amount=total_amount,
        currency=await school_currency(db),
        method=method,
        source=source,
        status=PaymentStatus.COMPLETED,
        reference=reference,
        note=note,
        paid_at=paid_at,
        collected_by_id=collected_by_id,
        provider=provider,
        provider_payment_id=provider_payment_id,
    )
    db.add(payment)
    await db.flush()
    for item in plan:
        db.add(
            FeePaymentAllocation(
                payment_id=payment.id, invoice_line_id=item.line.id, amount=item.amount
            )
        )
        item.line.paid_amount += item.amount
    await db.flush()
    await db.refresh(payment, attribute_names=["allocations"])
    await audit.record(
        db,
        actor,
        "collect",
        "fee_payment",
        payment.id,
        {
            "receipt_no": receipt_no,
            "student_id": student_id,
            "amount": total_amount,
            "method": method,
            "source": source,
            "allocations": {str(p.line.id): str(p.amount) for p in plan},
            "provider": provider,
            "provider_payment_id": provider_payment_id,
        },
    )
    return payment


def _paid_at(paid_on: date | None) -> datetime:
    today = _today()
    if paid_on is None or paid_on == today:
        return utcnow()
    if paid_on > today:
        raise ValidationFailed("The payment date cannot be in the future", code="future_date")
    return datetime.combine(paid_on, time(12, 0), tzinfo=UTC)


async def collect(
    db: AsyncSession, actor: CurrentUser, data: CollectPayment, queue: JobQueue | None = None
) -> PaymentRead:
    if data.method is PaymentMethod.ONLINE:
        raise ValidationFailed(
            "Online payments are recorded by the gateway integration only",
            code="invalid_method",
        )
    payment = await record_payment(
        db,
        actor=actor,
        student_id=data.student_id,
        allocations=data.allocations,
        method=data.method,
        source=PaymentSource.COUNTER,
        paid_at=_paid_at(data.paid_on),
        collected_by_id=actor.id,
        reference=data.reference,
        note=data.note,
        expected_total=data.expected_total,
    )
    await db.commit()
    result = (await payment_reads(db, [payment]))[0]
    await notifications.notify_payment_received(db, payment.id, queue=queue, actor_id=actor.id)
    return result


# --- Reads -------------------------------------------------------------------------------------


async def payment_reads(db: AsyncSession, payments: Sequence[FeePayment]) -> list[PaymentRead]:
    students = await repo.students_by_id(db, {p.student_id for p in payments})
    user_ids = {p.collected_by_id for p in payments if p.collected_by_id}
    users = (
        {u.id: u for u in (await db.execute(select(User).where(User.id.in_(user_ids)))).scalars()}
        if user_ids
        else {}
    )
    line_ids = {a.invoice_line_id for p in payments for a in p.allocations}
    lines = await repo.lines_by_id(db, line_ids)
    labels: dict[tuple[int, int], str] = {}
    if payments:
        rows = await db.execute(
            select(Enrollment).where(
                Enrollment.student_id.in_({p.student_id for p in payments}),
                Enrollment.academic_year_id.in_({p.academic_year_id for p in payments}),
            )
        )
        labels = {(e.student_id, e.academic_year_id): e.class_section.label for e in rows.scalars()}
    result = []
    for p in payments:
        student = students.get(p.student_id)
        collector = users.get(p.collected_by_id) if p.collected_by_id else None
        read = PaymentRead.model_validate(p)
        read.student_name = student.full_name if student else ""
        read.admission_no = student.admission_no if student else ""
        read.class_section_label = labels.get((p.student_id, p.academic_year_id))
        read.collected_by_name = collector.username if collector else None
        read.allocations = []
        for a in p.allocations:
            item = AllocationRead.model_validate(a)
            line = lines.get(a.invoice_line_id)
            if line is not None:
                item.description = line.description
                item.invoice_id = line.invoice_id
                item.kind = line.kind
            read.allocations.append(item)
        result.append(read)
    return result


async def get_payment(db: AsyncSession, payment_id: int) -> PaymentRead:
    payment = await repo.get_payment(db, payment_id)
    if payment is None:
        raise NotFound("Payment not found")
    return (await payment_reads(db, [payment]))[0]


PAYMENT_SORT = {
    "paid_at": FeePayment.paid_at,
    "amount": FeePayment.amount,
    "receipt_no": FeePayment.receipt_no,
}


def payments_stmt(
    *,
    search: str | None,
    date_from: date | None,
    date_to: date | None,
    method: PaymentMethod | None,
    source: PaymentSource | None,
    status: PaymentStatus | None,
    collector_id: int | None,
    student_id: int | None,
    student_ids: Sequence[int] | None = None,
) -> Select[Any]:
    stmt = select(FeePayment).join(Student, Student.id == FeePayment.student_id)
    if date_from:
        stmt = stmt.where(FeePayment.paid_at >= datetime.combine(date_from, time.min, tzinfo=UTC))
    if date_to:
        stmt = stmt.where(FeePayment.paid_at <= datetime.combine(date_to, time.max, tzinfo=UTC))
    if method:
        stmt = stmt.where(FeePayment.method == method)
    if source:
        stmt = stmt.where(FeePayment.source == source)
    if status:
        stmt = stmt.where(FeePayment.status == status)
    if collector_id:
        stmt = stmt.where(FeePayment.collected_by_id == collector_id)
    if student_id:
        stmt = stmt.where(FeePayment.student_id == student_id)
    if student_ids is not None:
        stmt = stmt.where(FeePayment.student_id.in_(student_ids))
    if search:
        pattern = like_pattern(search)
        stmt = stmt.where(
            or_(
                FeePayment.receipt_no.ilike(pattern, escape="\\"),
                FeePayment.reference.ilike(pattern, escape="\\"),
                FeePayment.provider_payment_id.ilike(pattern, escape="\\"),
                Student.first_name.ilike(pattern, escape="\\"),
                Student.last_name.ilike(pattern, escape="\\"),
                Student.admission_no.ilike(pattern, escape="\\"),
            )
        )
    return stmt


async def list_payments(db: AsyncSession, params: PageParams, **filters: Any) -> Page[PaymentRead]:
    stmt = apply_sort(
        payments_stmt(search=params.search, **filters),
        params.sort,
        PAYMENT_SORT,
        [FeePayment.paid_at.desc(), FeePayment.id.desc()],
    )
    rows, total = await paginate(db, stmt, params)
    return Page[PaymentRead](
        items=await payment_reads(db, rows), total=total, page=params.page, size=params.size
    )


# --- Reversal ----------------------------------------------------------------------------------


async def reverse_payment(
    db: AsyncSession, actor: CurrentUser, payment_id: int, data: ReversePayment
) -> PaymentRead:
    """Never deletes: marks the payment reversed and gives the amounts back to the lines."""
    payment = await repo.lock_payment(db, payment_id)
    if payment is None:
        raise NotFound("Payment not found")
    if payment.status is PaymentStatus.REVERSED:
        raise Conflict("This payment is already reversed", code="already_reversed")
    await db.refresh(payment, attribute_names=["allocations"])
    locked = {
        line.id: line
        for line in await repo.lock_lines_by_id(
            db, [a.invoice_line_id for a in payment.allocations]
        )
    }
    for allocation in payment.allocations:
        locked[allocation.invoice_line_id].paid_amount -= allocation.amount
    payment.status = PaymentStatus.REVERSED
    payment.reversed_at = utcnow()
    payment.reversed_by_id = actor.id
    payment.reversal_reason = data.reason
    await audit.record(
        db,
        actor,
        "reverse",
        "fee_payment",
        payment.id,
        {"receipt_no": payment.receipt_no, "amount": payment.amount, "reason": data.reason},
    )
    await db.commit()
    return (await payment_reads(db, [payment]))[0]


# --- Receipt -----------------------------------------------------------------------------------


async def receipt_context(db: AsyncSession, payment_id: int) -> dict[str, Any]:
    payment = await repo.get_payment(db, payment_id)
    if payment is None:
        raise NotFound("Payment not found")
    read = (await payment_reads(db, [payment]))[0]
    school = await get_school_settings_row(db)
    return {
        "payment": read,
        "school": {
            "name": school.name if school else "",
            "address": (school.address if school else None) or "",
            "phone": (school.phone if school else None) or "",
            "email": (school.email if school else None) or "",
            "currency_symbol": school.currency_symbol if school else "",
        },
        "printed_at": utcnow(),
        # System Settings -> Print Header Footer (renders nothing when not configured).
        "print_template": await get_print_template(db, "fee_receipt"),
    }


def render_receipt_html(context: dict[str, Any]) -> str:
    return pdf.render_html("fees/receipt.html", context)


async def render_receipt_pdf(context: dict[str, Any]) -> bytes:
    try:
        return await pdf.render_pdf("fees/receipt.html", context)
    except OSError as exc:  # WeasyPrint's system libraries (Pango) are missing
        logger.error("pdf_render_failed", error=str(exc))
        raise ServiceUnavailable(
            "PDF rendering is not available on this server; use format=html",
            code="pdf_unavailable",
        ) from exc


# --- Offline (bank slip) submissions -----------------------------------------------------------

_REQUESTED = TypeAdapter(list[RequestedLine])


def parse_requested_lines(raw: str) -> list[RequestedLine]:
    try:
        lines = _REQUESTED.validate_python(json.loads(raw))
    except (ValueError, ValidationError) as exc:
        raise ValidationFailed(
            "lines must be a JSON list of {line_id, amount}", code="invalid_lines"
        ) from exc
    if not lines or len(lines) > 100:
        raise ValidationFailed("Give between 1 and 100 lines", code="invalid_lines")
    if len({line.line_id for line in lines}) != len(lines):
        raise ValidationFailed("Each line may appear only once", code="invalid_lines")
    return lines


async def submit_offline(
    db: AsyncSession,
    storage: Storage,
    actor: CurrentUser,
    *,
    student_id: int,
    amount: Decimal,
    paid_on: date,
    reference: str,
    bank_from: str | None,
    bank_account_to: str | None,
    note: str | None,
    lines_json: str,
    upload: UploadFile,
) -> OfflineSubmissionRead:
    if paid_on > _today():
        raise ValidationFailed("The payment date cannot be in the future", code="future_date")
    requested = parse_requested_lines(lines_json)
    if calc.total(line.amount for line in requested) != amount:
        raise ValidationFailed(
            "amount must equal the sum of the line amounts", code="amount_mismatch"
        )
    lines = {
        line.id: line
        for line in await repo.lock_lines_for_student(
            db, student_id, [r.line_id for r in requested]
        )
    }
    for item in requested:
        line = lines.get(item.line_id)
        if line is None:
            raise ValidationFailed(
                "Unknown fee line", code="unknown_lines", details={"line_id": item.line_id}
            )
        if item.amount > line.balance:
            raise ValidationFailed(
                "Amount exceeds the line's balance",
                code="over_allocation",
                details={"line_id": line.id, "balance": str(line.balance)},
            )
    stored = await file_service.save_upload(
        db,
        storage,
        actor,
        upload,
        kind=FileKind.ANY,
        category="fee_offline_slip",
        allowed_extensions=SLIP_EXTENSIONS,
    )
    submission = OfflinePaymentSubmission(
        student_id=student_id,
        submitted_by_id=actor.id,
        amount=amount,
        requested_lines=[r.model_dump(mode="json") for r in requested],
        paid_on=paid_on,
        bank_from=bank_from,
        bank_account_to=bank_account_to,
        reference=reference,
        note=note,
        slip_file_id=stored.id,
    )
    db.add(submission)
    await db.flush()
    await audit.record(
        db,
        actor,
        "submit",
        "fee_offline_submission",
        submission.id,
        {"student_id": student_id, "amount": amount, "reference": reference},
    )
    await db.commit()
    return (await offline_reads(db, [submission]))[0]


async def offline_reads(
    db: AsyncSession, rows: Sequence[OfflinePaymentSubmission]
) -> list[OfflineSubmissionRead]:
    students = await repo.students_by_id(db, {r.student_id for r in rows})
    payment_ids = [r.payment_id for r in rows if r.payment_id]
    receipts: dict[int, str] = {}
    if payment_ids:
        result = await db.execute(
            select(FeePayment.id, FeePayment.receipt_no).where(FeePayment.id.in_(payment_ids))
        )
        receipts = dict(result.all())
    out = []
    for r in rows:
        read = OfflineSubmissionRead.model_validate(r)
        student = students.get(r.student_id)
        read.student_name = student.full_name if student else ""
        read.admission_no = student.admission_no if student else ""
        read.receipt_no = receipts.get(r.payment_id) if r.payment_id else None
        out.append(read)
    return out


OFFLINE_SORT = {
    "created_at": OfflinePaymentSubmission.created_at,
    "paid_on": OfflinePaymentSubmission.paid_on,
    "amount": OfflinePaymentSubmission.amount,
}


async def list_offline(
    db: AsyncSession,
    params: PageParams,
    status: OfflineStatus | None,
    student_ids: Sequence[int] | None = None,
) -> Page[OfflineSubmissionRead]:
    stmt = select(OfflinePaymentSubmission).join(
        Student, Student.id == OfflinePaymentSubmission.student_id
    )
    if status:
        stmt = stmt.where(OfflinePaymentSubmission.status == status)
    if student_ids is not None:
        stmt = stmt.where(OfflinePaymentSubmission.student_id.in_(student_ids))
    if params.search:
        pattern = like_pattern(params.search)
        stmt = stmt.where(
            or_(
                OfflinePaymentSubmission.reference.ilike(pattern, escape="\\"),
                Student.first_name.ilike(pattern, escape="\\"),
                Student.admission_no.ilike(pattern, escape="\\"),
            )
        )
    stmt = apply_sort(stmt, params.sort, OFFLINE_SORT, [OfflinePaymentSubmission.created_at.desc()])
    rows, total = await paginate(db, stmt, params)
    return Page[OfflineSubmissionRead](
        items=await offline_reads(db, rows), total=total, page=params.page, size=params.size
    )


async def get_offline(db: AsyncSession, submission_id: int) -> OfflinePaymentSubmission:
    row = await db.get(OfflinePaymentSubmission, submission_id)
    if row is None:
        raise NotFound("Offline payment not found")
    return row


async def _lock_pending(db: AsyncSession, submission_id: int) -> OfflinePaymentSubmission:
    stmt = (
        select(OfflinePaymentSubmission)
        .where(OfflinePaymentSubmission.id == submission_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    row = (await db.execute(stmt)).scalar_one_or_none()
    if row is None:
        raise NotFound("Offline payment not found")
    if row.status is not OfflineStatus.PENDING:
        raise Conflict(f"This submission was already {row.status.value}", code="already_reviewed")
    return row


async def approve_offline(
    db: AsyncSession,
    actor: CurrentUser,
    submission_id: int,
    data: ApproveOffline,
    queue: JobQueue | None = None,
) -> OfflineSubmissionRead:
    """Posts exactly one payment; the row lock + status check make re-approval a 409."""
    row = await _lock_pending(db, submission_id)
    allocations = data.allocations or [
        AllocationInput(line_id=int(r["line_id"]), amount=Decimal(str(r["amount"])))
        for r in row.requested_lines
    ]
    total = calc.total(a.amount + a.fine_amount for a in allocations)
    if total != row.amount:
        raise ValidationFailed(
            "Allocations must add up to the submitted amount",
            code="amount_mismatch",
            details={"submitted": str(row.amount), "allocated": str(total)},
        )
    payment = await record_payment(
        db,
        actor=actor,
        student_id=row.student_id,
        allocations=allocations,
        method=PaymentMethod.BANK_TRANSFER,
        source=PaymentSource.OFFLINE,
        paid_at=_paid_at(row.paid_on),
        collected_by_id=actor.id,
        reference=row.reference,
        note=f"Offline bank payment #{row.id}" + (f": {data.note}" if data.note else ""),
    )
    row.status = OfflineStatus.APPROVED
    row.payment_id = payment.id
    row.reviewed_by_id = actor.id
    row.reviewed_at = utcnow()
    row.review_note = data.note
    await audit.record(
        db,
        actor,
        "approve",
        "fee_offline_submission",
        row.id,
        {"payment_id": payment.id, "receipt_no": payment.receipt_no},
    )
    await db.commit()
    result = (await offline_reads(db, [row]))[0]
    await notifications.notify_payment_received(db, payment.id, queue=queue, actor_id=actor.id)
    return result


async def reject_offline(
    db: AsyncSession, actor: CurrentUser, submission_id: int, data: RejectOffline
) -> OfflineSubmissionRead:
    row = await _lock_pending(db, submission_id)
    row.status = OfflineStatus.REJECTED
    row.reviewed_by_id = actor.id
    row.reviewed_at = utcnow()
    row.review_note = data.note
    await audit.record(db, actor, "reject", "fee_offline_submission", row.id, {"note": data.note})
    await db.commit()
    return (await offline_reads(db, [row]))[0]
