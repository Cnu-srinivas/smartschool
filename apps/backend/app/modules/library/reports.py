"""Library reports (JSON pages or CSV): issued, due/overdue, inventory, issue/return history."""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import Any, Literal

from fastapi.responses import Response
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import ValidationFailed
from app.core.pagination import Page, PageParams, apply_sort, paginate
from app.modules.library import calc
from app.modules.library import repository as repo
from app.modules.library.common import (
    CSV_ROW_LIMIT,
    PersonColumns,
    csv_response,
    effective_policy,
    today,
)
from app.modules.library.models import (
    LibraryBook,
    LibraryBookCopy,
    LibraryCopyStatus,
    LibraryFine,
    LibraryFineStatus,
    LibraryLoan,
    LibraryLoanStatus,
    LibraryMemberType,
)
from app.modules.library.schemas import LibraryInventoryReportRow, LibraryLoanReportRow

ReportKind = Literal["issued", "due", "history"]
LOAN_REPORT_SORT: dict[str, Any] = {
    "issued_on": LibraryLoan.issued_on,
    "due_on": LibraryLoan.due_on,
    "returned_on": LibraryLoan.returned_on,
    "book_title": func.lower(LibraryBook.title),
}
LOAN_CSV_HEADER = (
    "Book", "Author", "ISBN", "Accession no", "Member type", "Member", "Admission/Employee ID",
    "Card no", "Class", "Issued on", "Due on", "Returned on", "Status", "Days overdue",
    "Fine estimate", "Fines charged",
)  # fmt: skip


def _check_range(date_from: date | None, date_to: date | None) -> None:
    if date_from and date_to and date_to < date_from:
        raise ValidationFailed(
            "The end date must be on or after the start date",
            details={"date_to": "Before date_from"},
        )


async def _loan_rows(
    db: AsyncSession, rows: list[Any], year_id: int | None
) -> list[LibraryLoanReportRow]:
    on = await today(db)
    policies = {t: await effective_policy(db, t) for t in LibraryMemberType}
    loan_ids = [row[0].id for row in rows]
    charged: dict[int, Decimal] = {}
    if loan_ids:
        stmt = (
            select(LibraryFine.loan_id, func.sum(LibraryFine.amount))
            .where(
                LibraryFine.loan_id.in_(loan_ids), LibraryFine.status != LibraryFineStatus.WAIVED
            )
            .group_by(LibraryFine.loan_id)
        )
        charged = {lid: Decimal(total) for lid, total in (await db.execute(stmt)).all()}
    student_ids = [row[7] for row in rows if row[7]]
    labels = await repo.class_labels(db, student_ids, year_id) if year_id else {}
    out = []
    for row in rows:
        loan: LibraryLoan = row[0]
        title, author, isbn, accession, member_type, card_no, student_id = row[1:8]
        person = PersonColumns(row[8:19])
        is_open = loan.status is LibraryLoanStatus.ISSUED
        days = calc.overdue_days(loan.due_on, on if is_open else (loan.returned_on or on))
        policy = policies[member_type]
        out.append(
            LibraryLoanReportRow(
                loan_id=loan.id,
                book_title=title,
                author=author,
                isbn=isbn,
                accession_no=accession,
                member_type=member_type,
                member_name=person.full_name,
                member_code=person.code,
                card_no=card_no,
                class_section=labels.get(student_id) if student_id else None,
                issued_on=loan.issued_on,
                due_on=loan.due_on,
                returned_on=loan.returned_on,
                status=loan.status,
                days_overdue=days,
                fine_estimate=(
                    calc.overdue_fine(days, policy.fine_per_day, policy.max_fine)
                    if is_open
                    else calc.ZERO
                ),
                fines_charged=calc.money(charged.get(loan.id, Decimal("0"))),
            )
        )
    return out


async def loan_report(
    db: AsyncSession,
    kind: ReportKind,
    params: PageParams,
    *,
    date_from: date | None,
    date_to: date | None,
    member_type: LibraryMemberType | None,
    status: LibraryLoanStatus | None,
    overdue_only: bool,
    year_id: int | None,
) -> Page[LibraryLoanReportRow]:
    stmt = await _loan_report_stmt(
        db, kind, date_from, date_to, member_type, status, overdue_only, params.search
    )
    default = "due_on" if kind == "due" else "-issued_on"
    stmt = apply_sort(stmt, params.sort or default, LOAN_REPORT_SORT, [LibraryLoan.id])
    rows, total = await paginate(db, stmt, params, scalars=False)
    return Page[LibraryLoanReportRow](
        items=await _loan_rows(db, rows, year_id), total=total, page=params.page, size=params.size
    )


async def _loan_report_stmt(
    db: AsyncSession,
    kind: ReportKind,
    date_from: date | None,
    date_to: date | None,
    member_type: LibraryMemberType | None,
    status: LibraryLoanStatus | None,
    overdue_only: bool,
    search: str | None,
) -> Any:
    _check_range(date_from, date_to)
    if kind == "issued":
        # Books currently out, issued in the period (legacy Book Issue report).
        return repo.loans_stmt(
            search,
            status=LibraryLoanStatus.ISSUED,
            member_type=member_type,
            issued_from=date_from,
            issued_to=date_to,
        )
    if kind == "due":
        # Open loans due in the period; overdue_only keeps those already past due.
        return repo.loans_stmt(
            search,
            status=LibraryLoanStatus.ISSUED,
            member_type=member_type,
            due_from=date_from,
            due_to=date_to,
            overdue_on=await today(db) if overdue_only else None,
        )
    # History: every loan issued in the period, optionally one status.
    return repo.loans_stmt(
        search, status=status, member_type=member_type, issued_from=date_from, issued_to=date_to
    )


async def loan_report_csv(
    db: AsyncSession,
    kind: ReportKind,
    *,
    date_from: date | None,
    date_to: date | None,
    member_type: LibraryMemberType | None,
    status: LibraryLoanStatus | None,
    overdue_only: bool,
    search: str | None,
    year_id: int | None,
) -> Response:
    stmt = await _loan_report_stmt(
        db, kind, date_from, date_to, member_type, status, overdue_only, search
    )
    default = "due_on" if kind == "due" else "-issued_on"
    stmt = apply_sort(stmt, default, LOAN_REPORT_SORT, [LibraryLoan.id]).limit(CSV_ROW_LIMIT)
    rows = await _loan_rows(db, list((await db.execute(stmt)).all()), year_id)
    return csv_response(
        LOAN_CSV_HEADER,
        (
            (
                r.book_title,
                r.author,
                r.isbn,
                r.accession_no,
                r.member_type.value,
                r.member_name,
                r.member_code,
                r.card_no,
                r.class_section,
                r.issued_on,
                r.due_on,
                r.returned_on,
                r.status.value,
                r.days_overdue,
                r.fine_estimate,
                r.fines_charged,
            )
            for r in rows
        ),
        f"library-{kind}-report.csv",
    )


# --- Inventory --------------------------------------------------------------------------------

INVENTORY_SORT: dict[str, Any] = {
    "title": func.lower(LibraryBook.title),
    "subject": func.lower(LibraryBook.subject),
    "acquired_on": LibraryBook.acquired_on,
}
INVENTORY_CSV_HEADER = (
    "Title", "Author", "ISBN", "Subject", "Rack", "Acquired on", "Price", "Copies",
    "Available", "Issued", "Lost", "Damaged", "Withdrawn",
)  # fmt: skip


def _inventory_stmt(
    search: str | None, date_from: date | None, date_to: date | None, subject: str | None
) -> Any:
    _check_range(date_from, date_to)

    def count(status: LibraryCopyStatus) -> Any:
        return func.count(LibraryBookCopy.id).filter(LibraryBookCopy.status == status)

    stmt = (
        select(
            LibraryBook,
            func.count(LibraryBookCopy.id),
            count(LibraryCopyStatus.AVAILABLE),
            count(LibraryCopyStatus.ISSUED),
            count(LibraryCopyStatus.LOST),
            count(LibraryCopyStatus.DAMAGED),
            count(LibraryCopyStatus.WITHDRAWN),
        )
        .outerjoin(LibraryBookCopy, LibraryBookCopy.book_id == LibraryBook.id)
        .where(LibraryBook.deleted_at.is_(None))
        .group_by(LibraryBook.id)
    )
    if date_from:
        stmt = stmt.where(LibraryBook.acquired_on >= date_from)
    if date_to:
        stmt = stmt.where(LibraryBook.acquired_on <= date_to)
    if subject:
        stmt = stmt.where(func.lower(LibraryBook.subject) == subject.strip().lower())
    if search:
        stmt = stmt.where(
            repo.ilike(LibraryBook.title, search)
            | repo.ilike(LibraryBook.author, search)
            | repo.ilike(LibraryBook.isbn, search)
        )
    return stmt


def _inventory_row(row: Any) -> LibraryInventoryReportRow:
    book: LibraryBook = row[0]
    total, available, issued, lost, damaged, withdrawn = (int(v) for v in row[1:7])
    return LibraryInventoryReportRow(
        book_id=book.id,
        title=book.title,
        author=book.author,
        isbn=book.isbn,
        subject=book.subject,
        rack_no=book.rack_no,
        acquired_on=book.acquired_on,
        price=book.price,
        total_copies=total,
        available=available,
        issued=issued,
        lost=lost,
        damaged=damaged,
        withdrawn=withdrawn,
    )


async def inventory_report(
    db: AsyncSession,
    params: PageParams,
    *,
    date_from: date | None,
    date_to: date | None,
    subject: str | None,
) -> Page[LibraryInventoryReportRow]:
    stmt = _inventory_stmt(params.search, date_from, date_to, subject)
    stmt = apply_sort(stmt, params.sort or "title", INVENTORY_SORT, [LibraryBook.id])
    rows, total = await paginate(db, stmt, params, scalars=False)
    return Page[LibraryInventoryReportRow](
        items=[_inventory_row(r) for r in rows], total=total, page=params.page, size=params.size
    )


async def inventory_report_csv(
    db: AsyncSession,
    *,
    date_from: date | None,
    date_to: date | None,
    subject: str | None,
    search: str | None,
) -> Response:
    stmt = _inventory_stmt(search, date_from, date_to, subject)
    stmt = apply_sort(stmt, "title", INVENTORY_SORT, [LibraryBook.id]).limit(CSV_ROW_LIMIT)
    rows = [_inventory_row(r) for r in (await db.execute(stmt)).all()]
    return csv_response(
        INVENTORY_CSV_HEADER,
        (
            (
                r.title,
                r.author,
                r.isbn,
                r.subject,
                r.rack_no,
                r.acquired_on,
                r.price,
                r.total_copies,
                r.available,
                r.issued,
                r.lost,
                r.damaged,
                r.withdrawn,
            )
            for r in rows
        ),
        "library-inventory-report.csv",
    )
