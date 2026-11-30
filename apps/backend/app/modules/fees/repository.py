"""Fees queries (no business rules)."""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from datetime import date
from decimal import Decimal
from typing import Any

from sqlalchemy import ColumnElement, Select, and_, exists, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.pagination import like_pattern
from app.modules.core_academics.models import ClassSection
from app.modules.core_students.models import Enrollment, Guardian, Student, StudentGuardian
from app.modules.fees.models import (
    ZERO,
    FeeDiscount,
    FeeDiscountApplication,
    FeeGroup,
    FeeInvoice,
    FeeInvoiceLine,
    FeePayment,
    FeePaymentAllocation,
    FeeStructure,
    FeeStructureLine,
    FeeType,
    InvoiceStatus,
    LineKind,
    PaymentStatus,
)


def line_balance_expr() -> ColumnElement[Decimal]:
    return (
        FeeInvoiceLine.amount
        - FeeInvoiceLine.discount_amount
        - FeeInvoiceLine.paid_amount
        - FeeInvoiceLine.carried_forward_amount
    )


# --- Types / groups ----------------------------------------------------------------------------


def list_types_stmt(search: str | None, is_active: bool | None) -> Select[Any]:
    stmt = select(FeeType).where(FeeType.deleted_at.is_(None))
    if search:
        pattern = like_pattern(search)
        stmt = stmt.where(
            or_(FeeType.name.ilike(pattern, escape="\\"), FeeType.code.ilike(pattern, escape="\\"))
        )
    if is_active is not None:
        stmt = stmt.where(FeeType.is_active.is_(is_active))
    return stmt


async def get_type(db: AsyncSession, type_id: int) -> FeeType | None:
    obj = await db.get(FeeType, type_id)
    return obj if obj is not None and obj.deleted_at is None else None


async def type_code_taken(db: AsyncSession, code: str, exclude_id: int | None = None) -> bool:
    stmt = select(FeeType.id).where(
        func.lower(FeeType.code) == code.lower(), FeeType.deleted_at.is_(None)
    )
    if exclude_id:
        stmt = stmt.where(FeeType.id != exclude_id)
    return (await db.execute(stmt.limit(1))).first() is not None


async def type_in_use(db: AsyncSession, type_id: int) -> bool:
    in_structure = exists().where(FeeStructureLine.fee_type_id == type_id)
    in_invoice = exists().where(FeeInvoiceLine.fee_type_id == type_id)
    return bool(await db.scalar(select(or_(in_structure, in_invoice))))


def list_groups_stmt(search: str | None, is_active: bool | None) -> Select[Any]:
    stmt = select(FeeGroup).where(FeeGroup.deleted_at.is_(None))
    if search:
        stmt = stmt.where(FeeGroup.name.ilike(like_pattern(search), escape="\\"))
    if is_active is not None:
        stmt = stmt.where(FeeGroup.is_active.is_(is_active))
    return stmt


async def get_group(db: AsyncSession, group_id: int) -> FeeGroup | None:
    obj = await db.get(FeeGroup, group_id)
    return obj if obj is not None and obj.deleted_at is None else None


async def group_name_taken(db: AsyncSession, name: str, exclude_id: int | None = None) -> bool:
    stmt = select(FeeGroup.id).where(
        func.lower(FeeGroup.name) == name.lower(), FeeGroup.deleted_at.is_(None)
    )
    if exclude_id:
        stmt = stmt.where(FeeGroup.id != exclude_id)
    return (await db.execute(stmt.limit(1))).first() is not None


async def group_in_use(db: AsyncSession, group_id: int) -> bool:
    in_structure = exists().where(
        FeeStructure.fee_group_id == group_id, FeeStructure.deleted_at.is_(None)
    )
    in_invoice = exists().where(FeeInvoice.fee_group_id == group_id)
    return bool(await db.scalar(select(or_(in_structure, in_invoice))))


async def type_names(db: AsyncSession, ids: Iterable[int]) -> dict[int, str]:
    wanted = set(ids)
    if not wanted:
        return {}
    rows = await db.execute(select(FeeType.id, FeeType.name).where(FeeType.id.in_(wanted)))
    return {r.id: r.name for r in rows}


async def group_names(db: AsyncSession, ids: Iterable[int]) -> dict[int, str]:
    wanted = set(ids)
    if not wanted:
        return {}
    rows = await db.execute(select(FeeGroup.id, FeeGroup.name).where(FeeGroup.id.in_(wanted)))
    return {r.id: r.name for r in rows}


# --- Structures --------------------------------------------------------------------------------


def list_structures_stmt(
    academic_year_id: int,
    fee_group_id: int | None,
    class_id: int | None,
    class_section_id: int | None,
    search: str | None,
) -> Select[Any]:
    stmt = (
        select(FeeStructure)
        .join(FeeGroup, FeeGroup.id == FeeStructure.fee_group_id)
        .where(FeeStructure.deleted_at.is_(None), FeeStructure.academic_year_id == academic_year_id)
    )
    if fee_group_id:
        stmt = stmt.where(FeeStructure.fee_group_id == fee_group_id)
    if class_id:
        cs_ids = select(ClassSection.id).where(ClassSection.class_id == class_id)
        stmt = stmt.where(
            or_(FeeStructure.class_id == class_id, FeeStructure.class_section_id.in_(cs_ids))
        )
    if class_section_id:
        stmt = stmt.where(FeeStructure.class_section_id == class_section_id)
    if search:
        stmt = stmt.where(FeeGroup.name.ilike(like_pattern(search), escape="\\"))
    return stmt


async def get_structure(db: AsyncSession, structure_id: int) -> FeeStructure | None:
    obj = await db.get(FeeStructure, structure_id)
    return obj if obj is not None and obj.deleted_at is None else None


async def structure_exists(
    db: AsyncSession,
    group_id: int,
    year_id: int,
    class_id: int | None,
    class_section_id: int | None,
) -> bool:
    stmt = select(FeeStructure.id).where(
        FeeStructure.deleted_at.is_(None),
        FeeStructure.fee_group_id == group_id,
        FeeStructure.academic_year_id == year_id,
        FeeStructure.class_id == class_id
        if class_id
        else FeeStructure.class_section_id == class_section_id,
    )
    return (await db.execute(stmt.limit(1))).first() is not None


async def assigned_counts(db: AsyncSession, structure_ids: Sequence[int]) -> dict[int, int]:
    if not structure_ids:
        return {}
    stmt = (
        select(FeeInvoice.fee_structure_id, func.count())
        .where(
            FeeInvoice.fee_structure_id.in_(structure_ids),
            FeeInvoice.status == InvoiceStatus.ACTIVE,
        )
        .group_by(FeeInvoice.fee_structure_id)
    )
    return {sid: int(n) for sid, n in (await db.execute(stmt)).all()}


async def class_section_labels(db: AsyncSession, ids: Iterable[int]) -> dict[int, str]:
    wanted = set(ids)
    if not wanted:
        return {}
    rows = (await db.execute(select(ClassSection).where(ClassSection.id.in_(wanted)))).scalars()
    return {cs.id: cs.label for cs in rows}


# --- Discounts ---------------------------------------------------------------------------------


def list_discounts_stmt(search: str | None, is_active: bool | None) -> Select[Any]:
    stmt = select(FeeDiscount).where(FeeDiscount.deleted_at.is_(None))
    if search:
        pattern = like_pattern(search)
        stmt = stmt.where(
            or_(
                FeeDiscount.name.ilike(pattern, escape="\\"),
                FeeDiscount.code.ilike(pattern, escape="\\"),
            )
        )
    if is_active is not None:
        stmt = stmt.where(FeeDiscount.is_active.is_(is_active))
    return stmt


async def get_discount(db: AsyncSession, discount_id: int) -> FeeDiscount | None:
    obj = await db.get(FeeDiscount, discount_id)
    return obj if obj is not None and obj.deleted_at is None else None


async def discount_code_taken(db: AsyncSession, code: str, exclude_id: int | None = None) -> bool:
    stmt = select(FeeDiscount.id).where(
        func.lower(FeeDiscount.code) == code.lower(), FeeDiscount.deleted_at.is_(None)
    )
    if exclude_id:
        stmt = stmt.where(FeeDiscount.id != exclude_id)
    return (await db.execute(stmt.limit(1))).first() is not None


async def discount_used_counts(db: AsyncSession, ids: Sequence[int]) -> dict[int, int]:
    if not ids:
        return {}
    stmt = (
        select(FeeDiscountApplication.fee_discount_id, func.count())
        .where(FeeDiscountApplication.fee_discount_id.in_(ids))
        .group_by(FeeDiscountApplication.fee_discount_id)
    )
    return {did: int(n) for did, n in (await db.execute(stmt)).all()}


async def lock_discount(db: AsyncSession, discount_id: int) -> FeeDiscount | None:
    stmt = (
        select(FeeDiscount)
        .where(FeeDiscount.id == discount_id, FeeDiscount.deleted_at.is_(None))
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    return (await db.execute(stmt)).scalar_one_or_none()


async def discount_applications(
    db: AsyncSession, line_ids: Sequence[int]
) -> list[tuple[FeeDiscountApplication, str]]:
    if not line_ids:
        return []
    stmt = (
        select(FeeDiscountApplication, FeeDiscount.name)
        .join(FeeDiscount, FeeDiscount.id == FeeDiscountApplication.fee_discount_id)
        .where(FeeDiscountApplication.invoice_line_id.in_(line_ids))
        .order_by(FeeDiscountApplication.id)
    )
    return [(row[0], row[1]) for row in (await db.execute(stmt)).all()]


# --- Students / enrollments --------------------------------------------------------------------


async def get_student(db: AsyncSession, student_id: int) -> Student | None:
    obj = await db.get(Student, student_id)
    return obj if obj is not None and obj.deleted_at is None else None


async def enrollment_for(db: AsyncSession, student_id: int, year_id: int) -> Enrollment | None:
    stmt = select(Enrollment).where(
        Enrollment.student_id == student_id, Enrollment.academic_year_id == year_id
    )
    return (await db.execute(stmt)).scalar_one_or_none()


async def students_by_id(db: AsyncSession, ids: Iterable[int]) -> dict[int, Student]:
    wanted = set(ids)
    if not wanted:
        return {}
    rows = (await db.execute(select(Student).where(Student.id.in_(wanted)))).scalars()
    return {s.id: s for s in rows}


async def enrollments_by_student(
    db: AsyncSession, student_ids: Iterable[int], year_id: int
) -> dict[int, Enrollment]:
    wanted = set(student_ids)
    if not wanted:
        return {}
    stmt = select(Enrollment).where(
        Enrollment.student_id.in_(wanted), Enrollment.academic_year_id == year_id
    )
    return {e.student_id: e for e in (await db.execute(stmt)).scalars()}


async def assignment_candidates(
    db: AsyncSession,
    structure: FeeStructure,
    class_section_id: int | None,
    student_ids: Sequence[int] | None,
) -> list[tuple[Enrollment, Student]]:
    stmt = (
        select(Enrollment, Student)
        .join(Student, Student.id == Enrollment.student_id)
        .join(ClassSection, ClassSection.id == Enrollment.class_section_id)
        .where(
            Enrollment.academic_year_id == structure.academic_year_id,
            Student.deleted_at.is_(None),
            Student.is_active.is_(True),
        )
        .order_by(ClassSection.id, Enrollment.roll_no, Student.first_name, Student.id)
    )
    if structure.class_section_id:
        stmt = stmt.where(Enrollment.class_section_id == structure.class_section_id)
    else:
        stmt = stmt.where(ClassSection.class_id == structure.class_id)
    if class_section_id:
        stmt = stmt.where(Enrollment.class_section_id == class_section_id)
    if student_ids is not None:
        stmt = stmt.where(Enrollment.student_id.in_(student_ids))
    return [(row[0], row[1]) for row in (await db.execute(stmt)).all()]


async def primary_guardian(db: AsyncSession, student_id: int) -> Guardian | None:
    stmt = (
        select(Guardian)
        .join(StudentGuardian, StudentGuardian.guardian_id == Guardian.id)
        .where(StudentGuardian.student_id == student_id, Guardian.deleted_at.is_(None))
        .order_by(StudentGuardian.is_primary.desc(), StudentGuardian.id)
        .limit(1)
    )
    return (await db.execute(stmt)).scalar_one_or_none()


# --- Invoices / lines --------------------------------------------------------------------------


async def get_invoice(db: AsyncSession, invoice_id: int) -> FeeInvoice | None:
    return await db.get(FeeInvoice, invoice_id)


async def existing_invoices_for_structure(
    db: AsyncSession, structure_id: int, enrollment_ids: Sequence[int]
) -> dict[int, int]:
    if not enrollment_ids:
        return {}
    stmt = select(FeeInvoice.enrollment_id, FeeInvoice.id).where(
        FeeInvoice.fee_structure_id == structure_id,
        FeeInvoice.enrollment_id.in_(enrollment_ids),
        FeeInvoice.status == InvoiceStatus.ACTIVE,
    )
    return dict((await db.execute(stmt)).all())


async def active_invoices_for_student(
    db: AsyncSession, student_id: int, year_id: int | None = None
) -> list[FeeInvoice]:
    stmt = select(FeeInvoice).where(
        FeeInvoice.student_id == student_id, FeeInvoice.status == InvoiceStatus.ACTIVE
    )
    if year_id is not None:
        stmt = stmt.where(FeeInvoice.academic_year_id == year_id)
    stmt = stmt.order_by(FeeInvoice.academic_year_id, FeeInvoice.id)
    return list((await db.execute(stmt)).scalars().all())


async def lock_lines_for_student(
    db: AsyncSession, student_id: int, line_ids: Sequence[int]
) -> list[FeeInvoiceLine]:
    """``SELECT ... FOR UPDATE`` the lines (ordered by id to avoid deadlocks)."""
    if not line_ids:
        return []
    stmt = (
        select(FeeInvoiceLine)
        .join(FeeInvoice, FeeInvoice.id == FeeInvoiceLine.invoice_id)
        .where(
            FeeInvoiceLine.id.in_(line_ids),
            FeeInvoice.student_id == student_id,
            FeeInvoice.status == InvoiceStatus.ACTIVE,
        )
        .order_by(FeeInvoiceLine.id)
        .with_for_update(of=FeeInvoiceLine)
        .execution_options(populate_existing=True)
    )
    return list((await db.execute(stmt)).scalars().all())


async def lock_lines_by_id(db: AsyncSession, line_ids: Sequence[int]) -> list[FeeInvoiceLine]:
    if not line_ids:
        return []
    stmt = (
        select(FeeInvoiceLine)
        .where(FeeInvoiceLine.id.in_(line_ids))
        .order_by(FeeInvoiceLine.id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    return list((await db.execute(stmt)).scalars().all())


async def lock_invoice_lines(db: AsyncSession, invoice_id: int) -> list[FeeInvoiceLine]:
    stmt = (
        select(FeeInvoiceLine)
        .where(FeeInvoiceLine.invoice_id == invoice_id)
        .order_by(FeeInvoiceLine.id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    return list((await db.execute(stmt)).scalars().all())


async def fine_lines_for(db: AsyncSession, parent_ids: Sequence[int]) -> list[FeeInvoiceLine]:
    if not parent_ids:
        return []
    stmt = (
        select(FeeInvoiceLine)
        .where(FeeInvoiceLine.parent_line_id.in_(parent_ids), FeeInvoiceLine.kind == LineKind.FINE)
        .order_by(FeeInvoiceLine.id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    return list((await db.execute(stmt)).scalars().all())


async def line_has_payments(db: AsyncSession, line_ids: Sequence[int]) -> set[int]:
    if not line_ids:
        return set()
    stmt = (
        select(FeePaymentAllocation.invoice_line_id)
        .join(FeePayment, FeePayment.id == FeePaymentAllocation.payment_id)
        .where(
            FeePaymentAllocation.invoice_line_id.in_(line_ids),
            FeePayment.status == PaymentStatus.COMPLETED,
        )
        .distinct()
    )
    return set((await db.execute(stmt)).scalars().all())


async def invoice_totals(
    db: AsyncSession, invoice_ids: Sequence[int]
) -> dict[int, tuple[Decimal, Decimal, date | None]]:
    """``{invoice_id: (total_amount, total_balance, next_due_date_with_balance)}``."""
    if not invoice_ids:
        return {}
    balance = line_balance_expr()
    stmt = (
        select(
            FeeInvoiceLine.invoice_id,
            func.coalesce(func.sum(FeeInvoiceLine.amount), ZERO),
            func.coalesce(func.sum(balance), ZERO),
            func.min(FeeInvoiceLine.due_date).filter(balance > 0),
        )
        .where(FeeInvoiceLine.invoice_id.in_(invoice_ids))
        .group_by(FeeInvoiceLine.invoice_id)
    )
    return {row[0]: (row[1], row[2], row[3]) for row in (await db.execute(stmt)).all()}


def list_invoices_stmt(
    academic_year_id: int | None,
    student_id: int | None,
    class_section_id: int | None,
    fee_structure_id: int | None,
    status: InvoiceStatus | None,
    only_due: bool,
    search: str | None,
) -> Select[Any]:
    stmt = select(FeeInvoice).join(Student, Student.id == FeeInvoice.student_id)
    if academic_year_id:
        stmt = stmt.where(FeeInvoice.academic_year_id == academic_year_id)
    if student_id:
        stmt = stmt.where(FeeInvoice.student_id == student_id)
    if class_section_id:
        stmt = stmt.join(Enrollment, Enrollment.id == FeeInvoice.enrollment_id).where(
            Enrollment.class_section_id == class_section_id
        )
    if fee_structure_id:
        stmt = stmt.where(FeeInvoice.fee_structure_id == fee_structure_id)
    if status:
        stmt = stmt.where(FeeInvoice.status == status)
    if only_due:
        due = (
            select(FeeInvoiceLine.id)
            .where(FeeInvoiceLine.invoice_id == FeeInvoice.id, line_balance_expr() > 0)
            .exists()
        )
        stmt = stmt.where(due)
    if search:
        pattern = like_pattern(search)
        stmt = stmt.where(
            or_(
                Student.first_name.ilike(pattern, escape="\\"),
                Student.last_name.ilike(pattern, escape="\\"),
                Student.admission_no.ilike(pattern, escape="\\"),
                FeeInvoice.title.ilike(pattern, escape="\\"),
            )
        )
    return stmt


def student_search_stmt(search: str | None, year_id: int, class_section_id: int | None) -> Any:
    """Students with their current-year enrollment and total outstanding balance."""
    balance = (
        select(func.coalesce(func.sum(line_balance_expr()), ZERO))
        .join(FeeInvoice, FeeInvoice.id == FeeInvoiceLine.invoice_id)
        .where(FeeInvoice.student_id == Student.id, FeeInvoice.status == InvoiceStatus.ACTIVE)
        .correlate(Student)
        .scalar_subquery()
    )
    stmt = (
        select(Student, Enrollment, balance.label("total_balance"))
        .outerjoin(
            Enrollment,
            and_(Enrollment.student_id == Student.id, Enrollment.academic_year_id == year_id),
        )
        .where(Student.deleted_at.is_(None))
    )
    if class_section_id:
        stmt = stmt.where(Enrollment.class_section_id == class_section_id)
    if search:
        pattern = like_pattern(search)
        full = func.concat_ws(" ", Student.first_name, Student.middle_name, Student.last_name)
        stmt = stmt.where(
            or_(
                full.ilike(pattern, escape="\\"),
                Student.admission_no.ilike(pattern, escape="\\"),
                Student.mobile_no.ilike(pattern, escape="\\"),
            )
        )
    return stmt


async def student_year_balance(db: AsyncSession, year_id: int) -> dict[int, Decimal]:
    """Outstanding balance per student over active invoices of one academic year."""
    stmt = (
        select(FeeInvoice.student_id, func.coalesce(func.sum(line_balance_expr()), ZERO))
        .join(FeeInvoiceLine, FeeInvoiceLine.invoice_id == FeeInvoice.id)
        .where(FeeInvoice.academic_year_id == year_id, FeeInvoice.status == InvoiceStatus.ACTIVE)
        .group_by(FeeInvoice.student_id)
    )
    return dict((await db.execute(stmt)).all())


async def carried_students(db: AsyncSession, from_year_id: int, to_year_id: int) -> set[int]:
    stmt = select(FeeInvoice.student_id).where(
        FeeInvoice.carried_from_year_id == from_year_id,
        FeeInvoice.academic_year_id == to_year_id,
        FeeInvoice.status == InvoiceStatus.ACTIVE,
    )
    return set((await db.execute(stmt)).scalars().all())


async def lock_year_lines_with_balance(
    db: AsyncSession, student_id: int, year_id: int
) -> list[FeeInvoiceLine]:
    stmt = (
        select(FeeInvoiceLine)
        .join(FeeInvoice, FeeInvoice.id == FeeInvoiceLine.invoice_id)
        .where(
            FeeInvoice.student_id == student_id,
            FeeInvoice.academic_year_id == year_id,
            FeeInvoice.status == InvoiceStatus.ACTIVE,
        )
        .order_by(FeeInvoiceLine.id)
        .with_for_update(of=FeeInvoiceLine)
        .execution_options(populate_existing=True)
    )
    return [line for line in (await db.execute(stmt)).scalars() if line.balance > 0]


# --- Payments ----------------------------------------------------------------------------------


async def get_payment(db: AsyncSession, payment_id: int) -> FeePayment | None:
    return await db.get(FeePayment, payment_id)


async def lock_payment(db: AsyncSession, payment_id: int) -> FeePayment | None:
    stmt = (
        select(FeePayment)
        .where(FeePayment.id == payment_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    return (await db.execute(stmt)).scalar_one_or_none()


async def payment_by_provider(
    db: AsyncSession, provider: str, provider_payment_id: str
) -> FeePayment | None:
    stmt = select(FeePayment).where(
        FeePayment.provider == provider, FeePayment.provider_payment_id == provider_payment_id
    )
    return (await db.execute(stmt)).scalar_one_or_none()


async def lines_by_id(db: AsyncSession, ids: Iterable[int]) -> dict[int, FeeInvoiceLine]:
    wanted = set(ids)
    if not wanted:
        return {}
    rows = (await db.execute(select(FeeInvoiceLine).where(FeeInvoiceLine.id.in_(wanted)))).scalars()
    return {line.id: line for line in rows}
