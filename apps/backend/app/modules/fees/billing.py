"""Invoices: assignment (snapshot), discounts, fines, re-sync, cancellation, carry-forward."""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Sequence
from datetime import date, timedelta
from decimal import Decimal
from typing import Any

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import audit
from app.core.db import utcnow
from app.core.deps import CurrentUser
from app.core.errors import Conflict, NotFound, ValidationFailed
from app.core.pagination import Page, PageParams, apply_sort, paginate
from app.modules.academic_years.models import AcademicYear
from app.modules.core_students.models import Enrollment, Student
from app.modules.fees import calc
from app.modules.fees import repository as repo
from app.modules.fees.models import (
    ZERO,
    FeeDiscount,
    FeeDiscountApplication,
    FeeInvoice,
    FeeInvoiceLine,
    FeeStructure,
    InvoiceKind,
    InvoiceStatus,
    LineKind,
)
from app.modules.fees.schemas import (
    ApplyDiscount,
    AssignmentCandidate,
    AssignmentPreview,
    AssignmentRequest,
    AssignmentResult,
    CarryForwardPreview,
    CarryForwardRequest,
    CarryForwardResult,
    CarryForwardRow,
    DiscountApplicationRead,
    InvoiceLineRead,
    InvoiceRead,
    InvoiceSummary,
    PostFines,
    ResyncResult,
    StudentFeeAccount,
    StudentFeeSearchRow,
)


def today() -> date:
    return utcnow().date()


def check_as_of(as_of: date | None) -> date:
    current = today()
    if as_of is None:
        return current
    if as_of > current:
        raise ValidationFailed("The as-of date cannot be in the future", code="future_date")
    return as_of


# --- Read models -------------------------------------------------------------------------------


def posted_fines_by_parent(lines: Sequence[FeeInvoiceLine]) -> dict[int, Decimal]:
    posted: dict[int, Decimal] = defaultdict(lambda: ZERO)
    for line in lines:
        if line.kind is LineKind.FINE and line.parent_line_id is not None:
            posted[line.parent_line_id] += line.amount
    return posted


def line_accrued_fine(line: FeeInvoiceLine, posted: Decimal, as_of: date) -> Decimal:
    if line.kind is LineKind.FINE:
        return ZERO
    return calc.accrued_fine(
        line.fine_rule, line.amount, line.due_date, as_of, balance=line.balance, posted_fines=posted
    )


def invoice_read(
    invoice: FeeInvoice,
    as_of: date,
    applications: Sequence[tuple[FeeDiscountApplication, str]] = (),
) -> InvoiceRead:
    posted = posted_fines_by_parent(invoice.lines)
    lines = []
    for line in invoice.lines:
        read = InvoiceLineRead.model_validate(line)
        read.accrued_fine = line_accrued_fine(line, posted.get(line.id, ZERO), as_of)
        read.is_overdue = line.balance > 0 and line.due_date < as_of
        lines.append(read)
    line_ids = {line.id for line in invoice.lines}
    discounts = []
    for application, name in applications:
        if application.invoice_line_id in line_ids:
            read_app = DiscountApplicationRead.model_validate(application)
            read_app.discount_name = name
            discounts.append(read_app)
    result = InvoiceRead.model_validate(invoice)
    result.lines = lines
    result.discounts = discounts
    result.as_of = as_of
    result.total_amount = calc.total(line.amount for line in invoice.lines)
    result.total_discount = calc.total(line.discount_amount for line in invoice.lines)
    result.total_paid = calc.total(line.paid_amount for line in invoice.lines)
    result.total_balance = calc.total(line.balance for line in invoice.lines)
    result.total_accrued_fine = calc.total(line.accrued_fine for line in lines)
    return result


async def invoice_reads(
    db: AsyncSession, invoices: Sequence[FeeInvoice], as_of: date
) -> list[InvoiceRead]:
    line_ids = [line.id for inv in invoices for line in inv.lines]
    applications = await repo.discount_applications(db, line_ids)
    return [invoice_read(inv, as_of, applications) for inv in invoices]


async def _invoice_or_404(db: AsyncSession, invoice_id: int) -> FeeInvoice:
    invoice = await repo.get_invoice(db, invoice_id)
    if invoice is None:
        raise NotFound("Invoice not found")
    return invoice


async def get_invoice(db: AsyncSession, invoice_id: int, as_of: date | None) -> InvoiceRead:
    invoice = await _invoice_or_404(db, invoice_id)
    await db.refresh(invoice, attribute_names=["lines"])
    return (await invoice_reads(db, [invoice], check_as_of(as_of)))[0]


INVOICE_SORT = {"created_at": FeeInvoice.created_at, "title": FeeInvoice.title}


async def list_invoices(
    db: AsyncSession,
    params: PageParams,
    *,
    academic_year_id: int | None,
    student_id: int | None,
    class_section_id: int | None,
    fee_structure_id: int | None,
    status: InvoiceStatus | None,
    only_due: bool,
) -> Page[InvoiceSummary]:
    stmt = repo.list_invoices_stmt(
        academic_year_id,
        student_id,
        class_section_id,
        fee_structure_id,
        status,
        only_due,
        params.search,
    )
    stmt = apply_sort(stmt, params.sort, INVOICE_SORT, [FeeInvoice.id.desc()])
    rows: list[FeeInvoice]
    rows, total = await paginate(db, stmt, params)
    totals = await repo.invoice_totals(db, [r.id for r in rows])
    students = await repo.students_by_id(db, {r.student_id for r in rows})
    labels = await _enrollment_labels(db, [r.enrollment_id for r in rows])
    items = []
    for inv in rows:
        amount, balance, next_due = totals.get(inv.id, (ZERO, ZERO, None))
        student = students.get(inv.student_id)
        items.append(
            InvoiceSummary(
                id=inv.id,
                invoice_no=inv.invoice_no,
                student_id=inv.student_id,
                student_name=student.full_name if student else "",
                admission_no=student.admission_no if student else "",
                class_section_label=labels.get(inv.enrollment_id, ""),
                academic_year_id=inv.academic_year_id,
                kind=inv.kind,
                status=inv.status,
                title=inv.title,
                total_amount=amount,
                total_balance=balance,
                next_due_date=next_due,
                created_at=inv.created_at,
            )
        )
    return Page[InvoiceSummary](items=items, total=total, page=params.page, size=params.size)


async def _enrollment_labels(db: AsyncSession, enrollment_ids: Sequence[int]) -> dict[int, str]:
    ids = set(enrollment_ids)
    if not ids:
        return {}
    rows = (await db.execute(select(Enrollment).where(Enrollment.id.in_(ids)))).scalars()
    return {e.id: e.class_section.label for e in rows}


# --- Assignment --------------------------------------------------------------------------------


async def _active_structure(db: AsyncSession, structure_id: int) -> FeeStructure:
    structure = await repo.get_structure(db, structure_id)
    if structure is None:
        raise NotFound("Fee structure not found")
    if not structure.is_active:
        raise Conflict("This fee structure is inactive", code="structure_inactive")
    if not structure.lines:
        raise Conflict("This fee structure has no lines", code="structure_empty")
    return structure


async def preview_assignment(db: AsyncSession, data: AssignmentRequest) -> AssignmentPreview:
    structure = await _active_structure(db, data.fee_structure_id)
    pairs = await repo.assignment_candidates(db, structure, data.class_section_id, data.student_ids)
    existing = await repo.existing_invoices_for_structure(
        db, structure.id, [e.id for e, _ in pairs]
    )
    candidates = [
        AssignmentCandidate(
            student_id=student.id,
            enrollment_id=enrollment.id,
            admission_no=student.admission_no,
            full_name=student.full_name,
            class_section_label=enrollment.class_section.label,
            roll_no=enrollment.roll_no,
            already_assigned=enrollment.id in existing,
            invoice_id=existing.get(enrollment.id),
        )
        for enrollment, student in pairs
    ]
    assigned = sum(1 for c in candidates if c.already_assigned)
    return AssignmentPreview(
        fee_structure_id=structure.id,
        total_per_student=calc.total(line.amount for line in structure.lines),
        candidates=candidates,
        to_create=len(candidates) - assigned,
        already_assigned=assigned,
    )


async def assign(db: AsyncSession, actor: CurrentUser, data: AssignmentRequest) -> AssignmentResult:
    structure = await _active_structure(db, data.fee_structure_id)
    group = await repo.get_group(db, structure.fee_group_id)
    discounts = [await _usable_discount(db, did) for did in data.fee_discount_ids]
    pairs = await repo.assignment_candidates(db, structure, data.class_section_id, data.student_ids)
    if data.student_ids is not None:
        found = {s.id for _, s in pairs}
        missing = sorted(set(data.student_ids) - found)
        if missing:
            raise ValidationFailed(
                "Some students are not enrolled in a class this structure applies to",
                code="not_eligible",
                details={"student_ids": missing},
            )
    existing = await repo.existing_invoices_for_structure(
        db, structure.id, [e.id for e, _ in pairs]
    )
    type_names = await repo.type_names(db, {line.fee_type_id for line in structure.lines})
    created: list[int] = []
    skipped = 0
    for enrollment, student in pairs:
        if enrollment.id in existing:
            skipped += 1
            continue
        try:
            async with db.begin_nested():
                invoice = FeeInvoice(
                    student_id=student.id,
                    enrollment_id=enrollment.id,
                    academic_year_id=structure.academic_year_id,
                    kind=InvoiceKind.REGULAR,
                    fee_structure_id=structure.id,
                    fee_group_id=structure.fee_group_id,
                    title=group.name if group else "Fees",
                    created_by_id=actor.id,
                )
                db.add(invoice)
                await db.flush()
                for line in structure.lines:
                    db.add(
                        FeeInvoiceLine(
                            invoice_id=invoice.id,
                            kind=LineKind.FEE,
                            fee_type_id=line.fee_type_id,
                            structure_line_id=line.id,
                            description=type_names.get(line.fee_type_id, "Fee"),
                            amount=line.amount,
                            due_date=line.due_date,
                            fine_rule=dict(line.fine_rule),
                        )
                    )
                await db.flush()
        except IntegrityError:
            skipped += 1  # assigned concurrently
            continue
        await db.refresh(invoice, attribute_names=["lines"])
        for discount in discounts:
            await _apply_discount(db, actor, invoice, discount, None, strict=False)
        created.append(invoice.id)
    await audit.record(
        db,
        actor,
        "assign",
        "fee_structure",
        structure.id,
        {
            "invoice_ids": created,
            "skipped": skipped,
            "fee_discount_ids": data.fee_discount_ids,
        },
    )
    await db.commit()
    return AssignmentResult(created=len(created), skipped=skipped, invoice_ids=created)


async def cancel_invoice(db: AsyncSession, actor: CurrentUser, invoice_id: int) -> None:
    invoice = await _invoice_or_404(db, invoice_id)
    if invoice.status is InvoiceStatus.CANCELLED:
        raise Conflict("Invoice is already cancelled", code="already_cancelled")
    lines = await repo.lock_invoice_lines(db, invoice.id)
    if any(line.paid_amount > 0 for line in lines):
        raise Conflict(
            "This invoice has payments; reverse them before cancelling", code="has_payments"
        )
    if invoice.kind is InvoiceKind.OPENING_BALANCE:
        raise Conflict("Opening-balance invoices cannot be cancelled here", code="opening_balance")
    applications = await repo.discount_applications(db, [line.id for line in lines])
    for application, _ in applications:
        await db.delete(application)
    for line in lines:
        line.discount_amount = ZERO
    invoice.status = InvoiceStatus.CANCELLED
    invoice.cancelled_at = utcnow()
    await audit.record(db, actor, "cancel", "fee_invoice", invoice.id, {"title": invoice.title})
    await db.commit()


# --- Discounts ---------------------------------------------------------------------------------


async def _usable_discount(db: AsyncSession, discount_id: int) -> FeeDiscount:
    discount = await repo.get_discount(db, discount_id)
    if discount is None:
        raise ValidationFailed("Unknown fee discount", details={"fee_discount_id": discount_id})
    current = today()
    if not discount.is_active:
        raise Conflict("This discount is inactive", code="discount_inactive")
    if (discount.valid_from and current < discount.valid_from) or (
        discount.valid_until and current > discount.valid_until
    ):
        raise Conflict("This discount is not valid today", code="discount_expired")
    return discount


async def _apply_discount(
    db: AsyncSession,
    actor: CurrentUser,
    invoice: FeeInvoice,
    discount: FeeDiscount,
    line_ids: Sequence[int] | None,
    *,
    strict: bool = True,
) -> list[FeeDiscountApplication]:
    locked = await repo.lock_discount(db, discount.id)
    if locked is None:  # pragma: no cover - checked by the caller
        raise NotFound("Fee discount not found")
    lines = await repo.lock_invoice_lines(db, invoice.id)
    if line_ids is not None:
        unknown = set(line_ids) - {line.id for line in lines}
        if unknown:
            raise ValidationFailed(
                "Lines do not belong to this invoice", details={"line_ids": sorted(unknown)}
            )
        lines = [line for line in lines if line.id in set(line_ids)]
    type_ids = set(locked.fee_type_ids)
    already = {
        app.invoice_line_id
        for app, _ in await repo.discount_applications(db, [line.id for line in lines])
        if app.fee_discount_id == locked.id
    }
    used = (await repo.discount_used_counts(db, [locked.id])).get(locked.id, 0)
    created = []
    for line in lines:
        if line.kind is LineKind.FINE or line.id in already:
            continue
        if type_ids and line.fee_type_id not in type_ids:
            continue
        amount = calc.discount_for_line(locked.kind, locked.value, line.amount, line.balance)
        if amount <= 0:
            continue
        if locked.max_uses is not None and used >= locked.max_uses:
            if strict:
                raise Conflict(
                    "This discount has reached its maximum number of uses",
                    code="discount_exhausted",
                )
            break
        application = FeeDiscountApplication(
            invoice_line_id=line.id,
            fee_discount_id=locked.id,
            amount=amount,
            applied_by_id=actor.id,
        )
        db.add(application)
        line.discount_amount += amount
        used += 1
        created.append(application)
    if strict and not created:
        raise ValidationFailed(
            "The discount does not apply to any unpaid line of this invoice",
            code="discount_not_applicable",
        )
    await db.flush()
    await audit.record(
        db,
        actor,
        "apply_discount",
        "fee_invoice",
        invoice.id,
        {
            "fee_discount_id": locked.id,
            "lines": {str(a.invoice_line_id): str(a.amount) for a in created},
        },
    )
    return created


async def apply_discount(
    db: AsyncSession, actor: CurrentUser, invoice_id: int, data: ApplyDiscount
) -> InvoiceRead:
    invoice = await _invoice_or_404(db, invoice_id)
    if invoice.status is not InvoiceStatus.ACTIVE:
        raise Conflict("Invoice is cancelled", code="invoice_cancelled")
    discount = await _usable_discount(db, data.fee_discount_id)
    await _apply_discount(db, actor, invoice, discount, data.line_ids)
    await db.commit()
    return await get_invoice(db, invoice.id, None)


async def remove_discount(
    db: AsyncSession, actor: CurrentUser, invoice_id: int, application_id: int
) -> InvoiceRead:
    invoice = await _invoice_or_404(db, invoice_id)
    application = await db.get(FeeDiscountApplication, application_id)
    if application is None:
        raise NotFound("Discount application not found")
    lines = await repo.lock_invoice_lines(db, invoice.id)
    line = next((ln for ln in lines if ln.id == application.invoice_line_id), None)
    if line is None:
        raise NotFound("Discount application not found")
    line.discount_amount -= application.amount
    amount = application.amount
    discount_id = application.fee_discount_id
    await db.delete(application)
    await audit.record(
        db,
        actor,
        "remove_discount",
        "fee_invoice",
        invoice.id,
        {"fee_discount_id": discount_id, "line_id": line.id, "amount": str(amount)},
    )
    await db.commit()
    return await get_invoice(db, invoice.id, None)


# --- Fines -------------------------------------------------------------------------------------


def new_fine_line(parent: FeeInvoiceLine, amount: Decimal, as_of: date) -> FeeInvoiceLine:
    return FeeInvoiceLine(
        invoice_id=parent.invoice_id,
        kind=LineKind.FINE,
        fee_type_id=parent.fee_type_id,
        parent_line_id=parent.id,
        description=f"Late fine: {parent.description}"[:200],
        amount=amount,
        due_date=as_of,
        fine_rule={"kind": "none"},
        fine_as_of=as_of,
    )


async def post_fines(
    db: AsyncSession, actor: CurrentUser, invoice_id: int, data: PostFines
) -> InvoiceRead:
    """Turn accrued fines into receivable fine lines (as of a date)."""
    invoice = await _invoice_or_404(db, invoice_id)
    if invoice.status is not InvoiceStatus.ACTIVE:
        raise Conflict("Invoice is cancelled", code="invoice_cancelled")
    as_of = check_as_of(data.as_of)
    lines = await repo.lock_invoice_lines(db, invoice.id)
    posted = posted_fines_by_parent(lines)
    wanted = set(data.line_ids) if data.line_ids is not None else None
    created = {}
    for line in lines:
        if line.kind is LineKind.FINE or (wanted is not None and line.id not in wanted):
            continue
        amount = line_accrued_fine(line, posted.get(line.id, ZERO), as_of)
        if amount > 0:
            db.add(new_fine_line(line, amount, as_of))
            created[str(line.id)] = str(amount)
    if not created:
        raise ValidationFailed("No fines have accrued for these lines", code="no_fines")
    await db.flush()
    await audit.record(
        db, actor, "post_fines", "fee_invoice", invoice.id, {"as_of": as_of, "fines": created}
    )
    await db.commit()
    return await get_invoice(db, invoice.id, as_of)


# --- Re-sync -----------------------------------------------------------------------------------


async def _resync_invoice(
    db: AsyncSession, invoice: FeeInvoice, structure: FeeStructure, counts: dict[str, int]
) -> dict[str, Any]:
    lines = await repo.lock_invoice_lines(db, invoice.id)
    children = {line.parent_line_id for line in lines if line.parent_line_id}
    touched_ids = await repo.line_has_payments(db, [line.id for line in lines])
    type_names = await repo.type_names(db, {s.fee_type_id for s in structure.lines})
    by_type = {line.fee_type_id: line for line in lines if line.kind is LineKind.FEE}
    changes: dict[str, Any] = {}

    def untouched(line: FeeInvoiceLine) -> bool:
        return (
            line.paid_amount == 0
            and line.discount_amount == 0
            and line.carried_forward_amount == 0
            and line.id not in children
            and line.id not in touched_ids
        )

    for s_line in structure.lines:
        current = by_type.get(s_line.fee_type_id)
        if current is None:
            db.add(
                FeeInvoiceLine(
                    invoice_id=invoice.id,
                    kind=LineKind.FEE,
                    fee_type_id=s_line.fee_type_id,
                    structure_line_id=s_line.id,
                    description=type_names.get(s_line.fee_type_id, "Fee"),
                    amount=s_line.amount,
                    due_date=s_line.due_date,
                    fine_rule=dict(s_line.fine_rule),
                )
            )
            counts["added_lines"] += 1
            changes[f"add:{s_line.fee_type_id}"] = str(s_line.amount)
            continue
        same = (
            current.amount == s_line.amount
            and current.due_date == s_line.due_date
            and current.fine_rule == s_line.fine_rule
        )
        if same:
            continue
        if not untouched(current):
            counts["skipped_lines"] += 1
            continue
        changes[f"update:{current.id}"] = {
            "amount": {"from": str(current.amount), "to": str(s_line.amount)},
            "due_date": {"from": str(current.due_date), "to": str(s_line.due_date)},
        }
        current.amount = s_line.amount
        current.due_date = s_line.due_date
        current.fine_rule = dict(s_line.fine_rule)
        current.structure_line_id = s_line.id
        counts["updated_lines"] += 1
    structure_types = {s.fee_type_id for s in structure.lines}
    for fee_type_id, line in by_type.items():
        if fee_type_id in structure_types:
            continue
        if not untouched(line):
            counts["skipped_lines"] += 1
            continue
        try:
            async with db.begin_nested():
                await db.delete(line)
                await db.flush()
        except IntegrityError:
            counts["skipped_lines"] += 1
            continue
        counts["removed_lines"] += 1
        changes[f"remove:{line.id}"] = str(line.amount)
    await db.flush()
    return changes


async def resync_invoice(db: AsyncSession, actor: CurrentUser, invoice_id: int) -> ResyncResult:
    invoice = await _invoice_or_404(db, invoice_id)
    if invoice.status is not InvoiceStatus.ACTIVE or invoice.fee_structure_id is None:
        raise Conflict("Only active invoices created from a structure can be re-synced")
    structure = await db.get(FeeStructure, invoice.fee_structure_id)
    if structure is None:  # pragma: no cover - RESTRICT FK
        raise NotFound("Fee structure not found")
    counts = {"updated_lines": 0, "added_lines": 0, "removed_lines": 0, "skipped_lines": 0}
    changes = await _resync_invoice(db, invoice, structure, counts)
    await audit.record(db, actor, "resync", "fee_invoice", invoice.id, changes or None)
    await db.commit()
    return ResyncResult(invoices=1, **counts)


async def resync_structure(db: AsyncSession, actor: CurrentUser, structure_id: int) -> ResyncResult:
    structure = await repo.get_structure(db, structure_id)
    if structure is None:
        raise NotFound("Fee structure not found")
    invoices = (
        (
            await db.execute(
                select(FeeInvoice).where(
                    FeeInvoice.fee_structure_id == structure.id,
                    FeeInvoice.status == InvoiceStatus.ACTIVE,
                )
            )
        )
        .scalars()
        .all()
    )
    counts = {"updated_lines": 0, "added_lines": 0, "removed_lines": 0, "skipped_lines": 0}
    for invoice in invoices:
        await _resync_invoice(db, invoice, structure, counts)
    await audit.record(
        db,
        actor,
        "resync",
        "fee_structure",
        structure.id,
        {"invoices": len(invoices), **counts},
    )
    await db.commit()
    return ResyncResult(invoices=len(invoices), **counts)


# --- Student accounts (collect screen) ---------------------------------------------------------


async def search_students(
    db: AsyncSession, params: PageParams, year: AcademicYear, class_section_id: int | None
) -> Page[StudentFeeSearchRow]:
    stmt = repo.student_search_stmt(params.search, year.id, class_section_id).order_by(
        Student.first_name, Student.id
    )
    rows, total = await paginate(db, stmt, params, scalars=False)
    items = []
    for student, enrollment, balance in rows:
        guardian = await repo.primary_guardian(db, student.id)
        items.append(
            StudentFeeSearchRow(
                student_id=student.id,
                enrollment_id=enrollment.id if enrollment else None,
                admission_no=student.admission_no,
                full_name=student.full_name,
                class_section_label=enrollment.class_section.label if enrollment else None,
                total_balance=balance or ZERO,
                guardian_phone=guardian.guardian_phone if guardian else None,
            )
        )
    return Page[StudentFeeSearchRow](items=items, total=total, page=params.page, size=params.size)


async def student_account(
    db: AsyncSession, student_id: int, year: AcademicYear, as_of: date | None
) -> StudentFeeAccount:
    student = await repo.get_student(db, student_id)
    if student is None:
        raise NotFound("Student not found")
    as_of = check_as_of(as_of)
    enrollment = await repo.enrollment_for(db, student.id, year.id)
    invoices = await repo.active_invoices_for_student(db, student.id)
    reads = await invoice_reads(db, invoices, as_of)
    return StudentFeeAccount(
        student_id=student.id,
        admission_no=student.admission_no,
        full_name=student.full_name,
        class_section_label=enrollment.class_section.label if enrollment else None,
        enrollment_id=enrollment.id if enrollment else None,
        as_of=as_of,
        total_balance=calc.total(r.total_balance for r in reads),
        total_accrued_fine=calc.total(r.total_accrued_fine for r in reads),
        invoices=reads,
    )


# --- Carry forward -----------------------------------------------------------------------------


async def _years(db: AsyncSession, data: CarryForwardRequest) -> tuple[AcademicYear, AcademicYear]:
    source = await db.get(AcademicYear, data.from_academic_year_id)
    target = await db.get(AcademicYear, data.to_academic_year_id)
    if source is None or target is None:
        raise ValidationFailed("Unknown academic year")
    if source.start_date >= target.start_date:
        raise ValidationFailed(
            "Balances can only be carried forward to a later academic year",
            code="invalid_year_order",
        )
    return source, target


async def preview_carry_forward(db: AsyncSession, data: CarryForwardRequest) -> CarryForwardPreview:
    source, target = await _years(db, data)
    stmt = (
        select(Enrollment, Student)
        .join(Student, Student.id == Enrollment.student_id)
        .where(Enrollment.academic_year_id == source.id, Student.deleted_at.is_(None))
        .order_by(Enrollment.class_section_id, Student.first_name, Student.id)
    )
    if data.class_section_id:
        stmt = stmt.where(Enrollment.class_section_id == data.class_section_id)
    if data.student_ids is not None:
        stmt = stmt.where(Enrollment.student_id.in_(data.student_ids))
    pairs = [(row[0], row[1]) for row in (await db.execute(stmt)).all()]
    balances = await repo.student_year_balance(db, source.id)
    carried = await repo.carried_students(db, source.id, target.id)
    targets = await repo.enrollments_by_student(db, [s.id for _, s in pairs], target.id)
    rows = []
    for enrollment, student in pairs:
        balance = balances.get(student.id, ZERO)
        to_enr = targets.get(student.id)
        already = student.id in carried
        reason = None
        if already:
            reason = "already_carried"
        elif balance <= 0:
            reason = "no_balance"
        elif to_enr is None:
            reason = "not_enrolled_in_target_year"
        rows.append(
            CarryForwardRow(
                student_id=student.id,
                admission_no=student.admission_no,
                full_name=student.full_name,
                from_class_section_label=enrollment.class_section.label,
                to_enrollment_id=to_enr.id if to_enr else None,
                to_class_section_label=to_enr.class_section.label if to_enr else None,
                balance=balance,
                already_carried=already,
                can_carry=reason is None,
                reason=reason,
            )
        )
    carriable = [r for r in rows if r.can_carry]
    return CarryForwardPreview(
        rows=rows,
        total_balance=calc.total(r.balance for r in carriable),
        carriable=len(carriable),
    )


async def carry_forward(
    db: AsyncSession, actor: CurrentUser, data: CarryForwardRequest
) -> CarryForwardResult:
    """Idempotent: a student is carried at most once per (source year, target year)."""
    source, target = await _years(db, data)
    preview = await preview_carry_forward(db, data)
    due = data.due_date or max(target.start_date, today()) + timedelta(days=30)
    created: list[int] = []
    skipped = 0
    for row in preview.rows:
        if not row.can_carry or row.to_enrollment_id is None:
            skipped += 1
            continue
        try:
            async with db.begin_nested():
                lines = await repo.lock_year_lines_with_balance(db, row.student_id, source.id)
                amount = calc.total(line.balance for line in lines)
                if amount <= 0:
                    skipped += 1
                    continue
                invoice = FeeInvoice(
                    student_id=row.student_id,
                    enrollment_id=row.to_enrollment_id,
                    academic_year_id=target.id,
                    kind=InvoiceKind.OPENING_BALANCE,
                    carried_from_year_id=source.id,
                    title=f"Balance brought forward from {source.name}",
                    created_by_id=actor.id,
                )
                db.add(invoice)
                await db.flush()
                db.add(
                    FeeInvoiceLine(
                        invoice_id=invoice.id,
                        kind=LineKind.OPENING_BALANCE,
                        description=f"Opening balance ({source.name})",
                        amount=amount,
                        due_date=due,
                        fine_rule={"kind": "none"},
                    )
                )
                for line in lines:
                    line.carried_forward_amount += line.balance
                await db.flush()
        except IntegrityError:
            skipped += 1  # carried concurrently
            continue
        created.append(invoice.id)
    await audit.record(
        db,
        actor,
        "carry_forward",
        "fee_invoice",
        None,
        {
            "from_academic_year_id": source.id,
            "to_academic_year_id": target.id,
            "invoice_ids": created,
            "skipped": skipped,
        },
    )
    await db.commit()
    return CarryForwardResult(created=len(created), skipped=skipped, invoice_ids=created)
