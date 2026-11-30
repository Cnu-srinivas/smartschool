"""Library queries only (no HTTP, no business rules). Search input is always escaped."""

from __future__ import annotations

from collections.abc import Iterable
from datetime import date
from decimal import Decimal
from typing import Any

from sqlalchemy import ColumnElement, Select, and_, case, exists, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.pagination import like_pattern
from app.modules.core_academics.models import ClassSection
from app.modules.core_staff.models import Staff
from app.modules.core_students.models import Enrollment, Student
from app.modules.library.models import (
    LibraryBook,
    LibraryBookCopy,
    LibraryCopyStatus,
    LibraryFine,
    LibraryFineStatus,
    LibraryLoan,
    LibraryLoanStatus,
    LibraryMember,
    LibraryMemberType,
    LibraryPolicy,
)
from app.modules.users.models import User


def ilike(column: Any, term: str) -> ColumnElement[bool]:
    return column.ilike(like_pattern(term), escape="\\")


# --- Books and copies ---------------------------------------------------------------------------


def copy_counts_subquery() -> Any:
    """Per book: copies on the shelf or out (lost/withdrawn excluded), available, issued."""
    in_stock = LibraryBookCopy.status.not_in([LibraryCopyStatus.LOST, LibraryCopyStatus.WITHDRAWN])
    return (
        select(
            LibraryBookCopy.book_id.label("book_id"),
            func.count().filter(in_stock).label("total"),
            func.count()
            .filter(LibraryBookCopy.status == LibraryCopyStatus.AVAILABLE)
            .label("available"),
            func.count().filter(LibraryBookCopy.status == LibraryCopyStatus.ISSUED).label("issued"),
        )
        .group_by(LibraryBookCopy.book_id)
        .subquery()
    )


def books_stmt(
    search: str | None,
    *,
    subject: str | None = None,
    is_active: bool | None = None,
    available_only: bool = False,
) -> tuple[Select[Any], Any]:
    counts = copy_counts_subquery()
    stmt = (
        select(
            LibraryBook,
            func.coalesce(counts.c.total, 0),
            func.coalesce(counts.c.available, 0),
            func.coalesce(counts.c.issued, 0),
        )
        .outerjoin(counts, counts.c.book_id == LibraryBook.id)
        .where(LibraryBook.deleted_at.is_(None))
    )
    if search:
        by_copy = exists().where(
            LibraryBookCopy.book_id == LibraryBook.id,
            or_(
                ilike(LibraryBookCopy.accession_no, search), ilike(LibraryBookCopy.barcode, search)
            ),
        )
        stmt = stmt.where(
            or_(
                ilike(LibraryBook.title, search),
                ilike(LibraryBook.author, search),
                ilike(LibraryBook.publisher, search),
                ilike(LibraryBook.isbn, search),
                ilike(LibraryBook.subject, search),
                by_copy,
            )
        )
    if subject:
        stmt = stmt.where(func.lower(LibraryBook.subject) == subject.strip().lower())
    if is_active is not None:
        stmt = stmt.where(LibraryBook.is_active.is_(is_active))
    if available_only:
        stmt = stmt.where(func.coalesce(counts.c.available, 0) > 0)
    return stmt, counts


async def get_book(db: AsyncSession, book_id: int) -> LibraryBook | None:
    book = await db.get(LibraryBook, book_id)
    return None if book is None or book.deleted_at is not None else book


async def book_counts(db: AsyncSession, book_id: int) -> tuple[int, int, int]:
    counts = copy_counts_subquery()
    row = (
        await db.execute(
            select(counts.c.total, counts.c.available, counts.c.issued).where(
                counts.c.book_id == book_id
            )
        )
    ).one_or_none()
    return (int(row[0]), int(row[1]), int(row[2])) if row else (0, 0, 0)


async def isbn_taken(db: AsyncSession, isbn: str, exclude_id: int | None = None) -> bool:
    stmt = select(LibraryBook.id).where(
        func.lower(LibraryBook.isbn) == isbn.lower(), LibraryBook.deleted_at.is_(None)
    )
    if exclude_id is not None:
        stmt = stmt.where(LibraryBook.id != exclude_id)
    return (await db.execute(stmt.limit(1))).scalar_one_or_none() is not None


async def accession_taken(db: AsyncSession, values: Iterable[str]) -> set[str]:
    lowered = {v.lower() for v in values}
    if not lowered:
        return set()
    stmt = select(func.lower(LibraryBookCopy.accession_no)).where(
        func.lower(LibraryBookCopy.accession_no).in_(lowered)
    )
    return set((await db.execute(stmt)).scalars())


async def barcode_taken(db: AsyncSession, barcode: str, exclude_id: int | None = None) -> bool:
    stmt = select(LibraryBookCopy.id).where(func.lower(LibraryBookCopy.barcode) == barcode.lower())
    if exclude_id is not None:
        stmt = stmt.where(LibraryBookCopy.id != exclude_id)
    return (await db.execute(stmt.limit(1))).scalar_one_or_none() is not None


async def copies_of(db: AsyncSession, book_id: int) -> list[LibraryBookCopy]:
    stmt = (
        select(LibraryBookCopy)
        .where(LibraryBookCopy.book_id == book_id)
        .order_by(LibraryBookCopy.accession_no, LibraryBookCopy.id)
    )
    return list((await db.execute(stmt)).scalars())


async def copy_ids_with_history(db: AsyncSession, copy_ids: Iterable[int]) -> set[int]:
    ids = list(copy_ids)
    if not ids:
        return set()
    stmt = select(LibraryLoan.copy_id).where(LibraryLoan.copy_id.in_(ids)).distinct()
    return set((await db.execute(stmt)).scalars())


async def open_loans_for_copies(
    db: AsyncSession, copy_ids: Iterable[int]
) -> dict[int, LibraryLoan]:
    ids = list(copy_ids)
    if not ids:
        return {}
    stmt = select(LibraryLoan).where(
        LibraryLoan.copy_id.in_(ids), LibraryLoan.status == LibraryLoanStatus.ISSUED
    )
    return {loan.copy_id: loan for loan in (await db.execute(stmt)).scalars()}


async def find_copy_by_code(db: AsyncSession, code: str) -> LibraryBookCopy | None:
    value = code.strip().lower()
    stmt = select(LibraryBookCopy).where(
        or_(
            func.lower(LibraryBookCopy.accession_no) == value,
            func.lower(LibraryBookCopy.barcode) == value,
        )
    )
    return (await db.execute(stmt.limit(1))).scalar_one_or_none()


async def lock_copy(db: AsyncSession, copy_id: int) -> LibraryBookCopy | None:
    stmt = (
        select(LibraryBookCopy)
        .where(LibraryBookCopy.id == copy_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    return (await db.execute(stmt)).scalar_one_or_none()


async def book_has_open_loans(db: AsyncSession, book_id: int) -> bool:
    stmt = select(LibraryLoan.id).where(
        LibraryLoan.book_id == book_id, LibraryLoan.status == LibraryLoanStatus.ISSUED
    )
    return (await db.execute(stmt.limit(1))).scalar_one_or_none() is not None


async def copy_has_loans(db: AsyncSession, copy_id: int) -> bool:
    stmt = select(LibraryLoan.id).where(LibraryLoan.copy_id == copy_id)
    return (await db.execute(stmt.limit(1))).scalar_one_or_none() is not None


# --- Policies -----------------------------------------------------------------------------------


async def get_policy(db: AsyncSession, member_type: LibraryMemberType) -> LibraryPolicy | None:
    stmt = select(LibraryPolicy).where(LibraryPolicy.member_type == member_type)
    return (await db.execute(stmt)).scalar_one_or_none()


# --- Members ------------------------------------------------------------------------------------


def member_name_columns() -> tuple[Any, ...]:
    return (
        Student.first_name,
        Student.middle_name,
        Student.last_name,
        Student.admission_no,
        Student.is_active,
        Student.deleted_at,
        Staff.first_name,
        Staff.last_name,
        Staff.employee_id,
        Staff.is_active,
        Staff.deleted_at,
    )


def members_stmt(
    search: str | None,
    *,
    member_type: LibraryMemberType | None = None,
    is_active: bool | None = None,
    class_section_id: int | None = None,
    academic_year_id: int | None = None,
) -> Select[Any]:
    stmt = (
        select(LibraryMember, *member_name_columns())
        .outerjoin(Student, Student.id == LibraryMember.student_id)
        .outerjoin(Staff, Staff.id == LibraryMember.staff_id)
        .where(LibraryMember.deleted_at.is_(None))
    )
    if member_type is not None:
        stmt = stmt.where(LibraryMember.member_type == member_type)
    if is_active is not None:
        stmt = stmt.where(LibraryMember.is_active.is_(is_active))
    if class_section_id is not None and academic_year_id is not None:
        stmt = stmt.where(
            exists().where(
                Enrollment.student_id == LibraryMember.student_id,
                Enrollment.academic_year_id == academic_year_id,
                Enrollment.class_section_id == class_section_id,
            )
        )
    if search:
        stmt = stmt.where(
            or_(
                ilike(LibraryMember.card_no, search),
                ilike(Student.first_name, search),
                ilike(Student.last_name, search),
                ilike(Student.admission_no, search),
                ilike(func.concat_ws(" ", Student.first_name, Student.last_name), search),
                ilike(Staff.first_name, search),
                ilike(Staff.last_name, search),
                ilike(Staff.employee_id, search),
                ilike(func.concat_ws(" ", Staff.first_name, Staff.last_name), search),
            )
        )
    return stmt


def member_sort_name() -> Any:
    return func.lower(func.coalesce(Student.first_name, Staff.first_name))


async def get_member(db: AsyncSession, member_id: int) -> LibraryMember | None:
    member = await db.get(LibraryMember, member_id)
    return None if member is None or member.deleted_at is not None else member


async def lock_member(db: AsyncSession, member_id: int) -> LibraryMember | None:
    stmt = (
        select(LibraryMember)
        .where(LibraryMember.id == member_id, LibraryMember.deleted_at.is_(None))
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    return (await db.execute(stmt)).scalar_one_or_none()


async def member_for_student(db: AsyncSession, student_id: int) -> LibraryMember | None:
    stmt = select(LibraryMember).where(
        LibraryMember.student_id == student_id, LibraryMember.deleted_at.is_(None)
    )
    return (await db.execute(stmt)).scalar_one_or_none()


async def member_for_staff(db: AsyncSession, staff_id: int) -> LibraryMember | None:
    stmt = select(LibraryMember).where(
        LibraryMember.staff_id == staff_id, LibraryMember.deleted_at.is_(None)
    )
    return (await db.execute(stmt)).scalar_one_or_none()


async def card_taken(db: AsyncSession, card_no: str, exclude_id: int | None = None) -> bool:
    stmt = select(LibraryMember.id).where(
        func.lower(LibraryMember.card_no) == card_no.strip().lower(),
        LibraryMember.deleted_at.is_(None),
    )
    if exclude_id is not None:
        stmt = stmt.where(LibraryMember.id != exclude_id)
    return (await db.execute(stmt.limit(1))).scalar_one_or_none() is not None


async def member_stats(
    db: AsyncSession, member_ids: Iterable[int], today: date
) -> dict[int, tuple[int, int, Decimal]]:
    """``{member_id: (open loans, overdue loans, unpaid fines)}``."""
    ids = list(set(member_ids))
    if not ids:
        return {}
    loans = (
        await db.execute(
            select(
                LibraryLoan.member_id,
                func.count(),
                func.count().filter(LibraryLoan.due_on < today),
            )
            .where(LibraryLoan.member_id.in_(ids), LibraryLoan.status == LibraryLoanStatus.ISSUED)
            .group_by(LibraryLoan.member_id)
        )
    ).all()
    fines = (
        await db.execute(
            select(LibraryFine.member_id, func.sum(LibraryFine.amount))
            .where(LibraryFine.member_id.in_(ids), LibraryFine.status == LibraryFineStatus.UNPAID)
            .group_by(LibraryFine.member_id)
        )
    ).all()
    out: dict[int, tuple[int, int, Decimal]] = {i: (0, 0, Decimal("0.00")) for i in ids}
    for member_id, count, overdue in loans:
        out[member_id] = (int(count), int(overdue), out[member_id][2])
    for member_id, total in fines:
        out[member_id] = (out[member_id][0], out[member_id][1], Decimal(total or 0))
    return out


async def class_labels(
    db: AsyncSession, student_ids: Iterable[int], academic_year_id: int
) -> dict[int, str]:
    ids = list(set(student_ids))
    if not ids:
        return {}
    stmt = (
        select(Enrollment.student_id, ClassSection)
        .join(ClassSection, ClassSection.id == Enrollment.class_section_id)
        .where(Enrollment.student_id.in_(ids), Enrollment.academic_year_id == academic_year_id)
    )
    return {sid: cs.label for sid, cs in (await db.execute(stmt)).all()}


async def open_loan_count(db: AsyncSession, member_id: int) -> int:
    stmt = select(func.count()).where(
        LibraryLoan.member_id == member_id, LibraryLoan.status == LibraryLoanStatus.ISSUED
    )
    return int((await db.execute(stmt)).scalar_one())


async def member_has_open_loan_for_book(db: AsyncSession, member_id: int, book_id: int) -> bool:
    stmt = select(LibraryLoan.id).where(
        LibraryLoan.member_id == member_id,
        LibraryLoan.book_id == book_id,
        LibraryLoan.status == LibraryLoanStatus.ISSUED,
    )
    return (await db.execute(stmt.limit(1))).scalar_one_or_none() is not None


async def unpaid_fines_total(db: AsyncSession, member_id: int) -> Decimal:
    stmt = select(func.coalesce(func.sum(LibraryFine.amount), 0)).where(
        LibraryFine.member_id == member_id, LibraryFine.status == LibraryFineStatus.UNPAID
    )
    return Decimal((await db.execute(stmt)).scalar_one())


# --- Loans and fines ----------------------------------------------------------------------------


def loans_stmt(
    search: str | None,
    *,
    status: LibraryLoanStatus | None = None,
    member_id: int | None = None,
    book_id: int | None = None,
    member_type: LibraryMemberType | None = None,
    overdue_on: date | None = None,
    issued_from: date | None = None,
    issued_to: date | None = None,
    due_from: date | None = None,
    due_to: date | None = None,
    closed_from: date | None = None,
    closed_to: date | None = None,
) -> Select[Any]:
    stmt = (
        select(
            LibraryLoan,
            LibraryBook.title,
            LibraryBook.author,
            LibraryBook.isbn,
            LibraryBookCopy.accession_no,
            LibraryMember.member_type,
            LibraryMember.card_no,
            LibraryMember.student_id,
            *member_name_columns(),
            User.username,
        )
        .join(LibraryBook, LibraryBook.id == LibraryLoan.book_id)
        .join(LibraryBookCopy, LibraryBookCopy.id == LibraryLoan.copy_id)
        .join(LibraryMember, LibraryMember.id == LibraryLoan.member_id)
        .outerjoin(Student, Student.id == LibraryMember.student_id)
        .outerjoin(Staff, Staff.id == LibraryMember.staff_id)
        .outerjoin(User, User.id == LibraryLoan.issued_by_id)
    )
    conditions: list[ColumnElement[bool]] = []
    if status is not None:
        conditions.append(LibraryLoan.status == status)
    if member_id is not None:
        conditions.append(LibraryLoan.member_id == member_id)
    if book_id is not None:
        conditions.append(LibraryLoan.book_id == book_id)
    if member_type is not None:
        conditions.append(LibraryMember.member_type == member_type)
    if overdue_on is not None:
        conditions.append(
            and_(LibraryLoan.status == LibraryLoanStatus.ISSUED, LibraryLoan.due_on < overdue_on)
        )
    for column, low, high in (
        (LibraryLoan.issued_on, issued_from, issued_to),
        (LibraryLoan.due_on, due_from, due_to),
        (LibraryLoan.returned_on, closed_from, closed_to),
    ):
        if low is not None:
            conditions.append(column >= low)
        if high is not None:
            conditions.append(column <= high)
    if search:
        conditions.append(
            or_(
                ilike(LibraryBook.title, search),
                ilike(LibraryBookCopy.accession_no, search),
                ilike(LibraryMember.card_no, search),
                ilike(Student.first_name, search),
                ilike(Student.last_name, search),
                ilike(Student.admission_no, search),
                ilike(Staff.first_name, search),
                ilike(Staff.last_name, search),
                ilike(Staff.employee_id, search),
            )
        )
    return stmt.where(*conditions) if conditions else stmt


async def lock_loan(db: AsyncSession, loan_id: int) -> LibraryLoan | None:
    stmt = (
        select(LibraryLoan)
        .where(LibraryLoan.id == loan_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    return (await db.execute(stmt)).scalar_one_or_none()


async def fines_for_loans(
    db: AsyncSession, loan_ids: Iterable[int]
) -> dict[int, list[LibraryFine]]:
    ids = list(set(loan_ids))
    if not ids:
        return {}
    stmt = select(LibraryFine).where(LibraryFine.loan_id.in_(ids)).order_by(LibraryFine.id)
    out: dict[int, list[LibraryFine]] = {}
    for fine in (await db.execute(stmt)).scalars():
        out.setdefault(fine.loan_id, []).append(fine)
    return out


def fines_stmt(
    search: str | None,
    *,
    status: LibraryFineStatus | None = None,
    member_id: int | None = None,
    member_ids: Iterable[int] | None = None,
) -> Select[Any]:
    stmt = (
        select(
            LibraryFine,
            LibraryMember.member_type,
            LibraryMember.card_no,
            LibraryBook.title,
            LibraryBookCopy.accession_no,
            *member_name_columns(),
        )
        .join(LibraryLoan, LibraryLoan.id == LibraryFine.loan_id)
        .join(LibraryBook, LibraryBook.id == LibraryLoan.book_id)
        .join(LibraryBookCopy, LibraryBookCopy.id == LibraryLoan.copy_id)
        .join(LibraryMember, LibraryMember.id == LibraryFine.member_id)
        .outerjoin(Student, Student.id == LibraryMember.student_id)
        .outerjoin(Staff, Staff.id == LibraryMember.staff_id)
    )
    if status is not None:
        stmt = stmt.where(LibraryFine.status == status)
    if member_id is not None:
        stmt = stmt.where(LibraryFine.member_id == member_id)
    if member_ids is not None:
        stmt = stmt.where(LibraryFine.member_id.in_(list(member_ids)))
    if search:
        stmt = stmt.where(
            or_(
                ilike(LibraryBook.title, search),
                ilike(LibraryMember.card_no, search),
                ilike(Student.first_name, search),
                ilike(Student.last_name, search),
                ilike(Staff.first_name, search),
                ilike(Staff.last_name, search),
            )
        )
    return stmt


async def lock_fine(db: AsyncSession, fine_id: int) -> LibraryFine | None:
    stmt = (
        select(LibraryFine)
        .where(LibraryFine.id == fine_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    return (await db.execute(stmt)).scalar_one_or_none()


def fines_charged_subquery() -> Any:
    """Per loan: the total of fines that were not waived."""
    return (
        select(
            LibraryFine.loan_id.label("loan_id"),
            func.sum(
                case((LibraryFine.status != LibraryFineStatus.WAIVED, LibraryFine.amount), else_=0)
            ).label("charged"),
        )
        .group_by(LibraryFine.loan_id)
        .subquery()
    )
