"""Circulation: issue, return, renew, lost, and the fines they produce.

Concurrency: an issue locks the member row (so two desks cannot both pass the borrowing
limit) and then the copy row (``SELECT ... FOR UPDATE``), and re-checks the copy's status
under the lock; a partial unique index (one open loan per copy) is the database backstop.
Returns and lost reports lock the loan, then the copy. Fines are computed on the server
from the member type's policy at the moment the loan is closed.
"""

from __future__ import annotations

from datetime import date
from typing import Any

from sqlalchemy import func
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import audit
from app.core.deps import CurrentUser
from app.core.errors import Conflict, NotFound, ValidationFailed
from app.core.pagination import Page, PageParams, apply_sort, paginate
from app.modules.library import calc
from app.modules.library import repository as repo
from app.modules.library.common import PersonColumns, effective_policy, today
from app.modules.library.models import (
    LibraryBook,
    LibraryBookCopy,
    LibraryCopyStatus,
    LibraryFine,
    LibraryFineReason,
    LibraryFineStatus,
    LibraryLoan,
    LibraryLoanStatus,
    LibraryMember,
    LibraryMemberType,
)
from app.modules.library.schemas import (
    LibraryFineBrief,
    LibraryFinePay,
    LibraryFineRead,
    LibraryFineWaive,
    LibraryIssueCreate,
    LibraryLoanRead,
    LibraryLostCreate,
    LibraryRenewCreate,
    LibraryReturnCreate,
)

LOAN_SORT: dict[str, Any] = {
    "issued_on": LibraryLoan.issued_on,
    "due_on": LibraryLoan.due_on,
    "returned_on": LibraryLoan.returned_on,
    "book_title": func.lower(LibraryBook.title),
    "status": LibraryLoan.status,
}
FINE_SORT: dict[str, Any] = {
    "created_at": LibraryFine.created_at,
    "amount": LibraryFine.amount,
    "status": LibraryFine.status,
    "settled_on": LibraryFine.settled_on,
}


# --- Reads ------------------------------------------------------------------------------------


async def _policies(db: AsyncSession) -> dict[LibraryMemberType, Any]:
    return {t: await effective_policy(db, t) for t in LibraryMemberType}


async def loan_reads(db: AsyncSession, rows: list[Any]) -> list[LibraryLoanRead]:
    on = await today(db)
    policies = await _policies(db)
    fines = await repo.fines_for_loans(db, [row[0].id for row in rows])
    out = []
    for row in rows:
        loan: LibraryLoan = row[0]
        title, author, _isbn, accession, member_type, card_no, _student_id = row[1:8]
        person = PersonColumns(row[8:19])
        issued_by = row[19]
        is_open = loan.status is LibraryLoanStatus.ISSUED
        days = calc.overdue_days(loan.due_on, on if is_open else (loan.returned_on or on))
        policy = policies[member_type]
        estimate = (
            calc.overdue_fine(days, policy.fine_per_day, policy.max_fine) if is_open else calc.ZERO
        )
        out.append(
            LibraryLoanRead(
                id=loan.id,
                copy_id=loan.copy_id,
                accession_no=accession,
                book_id=loan.book_id,
                book_title=title,
                author=author,
                member_id=loan.member_id,
                member_type=member_type,
                member_name=person.full_name,
                card_no=card_no,
                issued_on=loan.issued_on,
                due_on=loan.due_on,
                returned_on=loan.returned_on,
                status=loan.status,
                renew_count=loan.renew_count,
                days_overdue=days,
                fine_estimate=estimate,
                fines=[
                    LibraryFineBrief(id=f.id, reason=f.reason, amount=f.amount, status=f.status)
                    for f in fines.get(loan.id, [])
                ],
                note=loan.note,
                return_note=loan.return_note,
                issued_by=issued_by,
            )
        )
    return out


async def list_loans(
    db: AsyncSession,
    params: PageParams,
    *,
    status: LibraryLoanStatus | None = None,
    member_id: int | None = None,
    book_id: int | None = None,
    member_type: LibraryMemberType | None = None,
    overdue: bool = False,
) -> Page[LibraryLoanRead]:
    stmt = repo.loans_stmt(
        params.search,
        status=status,
        member_id=member_id,
        book_id=book_id,
        member_type=member_type,
        overdue_on=await today(db) if overdue else None,
    )
    stmt = apply_sort(stmt, params.sort or "-issued_on", LOAN_SORT, [LibraryLoan.id.desc()])
    rows, total = await paginate(db, stmt, params, scalars=False)
    return Page[LibraryLoanRead](
        items=await loan_reads(db, rows), total=total, page=params.page, size=params.size
    )


async def loan_read(db: AsyncSession, loan_id: int) -> LibraryLoanRead:
    row = (await db.execute(repo.loans_stmt(None).where(LibraryLoan.id == loan_id))).one_or_none()
    if row is None:
        raise NotFound("Loan not found")
    return (await loan_reads(db, [row]))[0]


# --- Issue ------------------------------------------------------------------------------------


async def _borrowable_member(db: AsyncSession, member_id: int) -> LibraryMember:
    member = await repo.lock_member(db, member_id)
    if member is None:
        raise NotFound("Library member not found")
    if not member.is_active:
        raise Conflict("This membership is suspended", code="member_inactive")
    row = (await db.execute(repo.members_stmt(None).where(LibraryMember.id == member.id))).one()
    if not PersonColumns(row[1:]).active:
        raise Conflict(
            "This student or staff member is disabled and cannot borrow", code="member_inactive"
        )
    return member


async def _resolve_copy_id(db: AsyncSession, data: LibraryIssueCreate) -> int:
    if data.copy_id is not None:
        return data.copy_id
    assert data.code is not None  # noqa: S101 - schema guarantees one of the two
    copy = await repo.find_copy_by_code(db, data.code)
    if copy is None:
        raise NotFound("No copy has this accession number or barcode", details={"code": data.code})
    return copy.id


async def issue_locked(
    db: AsyncSession, actor: CurrentUser | None, data: LibraryIssueCreate, on: date
) -> LibraryLoan:
    """Checks and creates the loan under row locks (flushes, does not commit)."""
    member = await _borrowable_member(db, data.member_id)
    copy = await repo.lock_copy(db, await _resolve_copy_id(db, data))
    if copy is None:
        raise NotFound("Copy not found")
    book = await repo.get_book(db, copy.book_id)
    if book is None:
        raise NotFound("Copy not found")
    if not book.is_active:
        raise Conflict("This title is not in circulation", code="book_inactive")
    if copy.status is not LibraryCopyStatus.AVAILABLE:
        raise Conflict(
            f"This copy is not available ({copy.status.value})",
            code="copy_not_available",
            details={"status": copy.status.value},
        )
    policy = await effective_policy(db, member.member_type)
    open_count = await repo.open_loan_count(db, member.id)
    if open_count >= policy.max_books:
        raise Conflict(
            f"Borrowing limit reached ({policy.max_books} books)",
            code="loan_limit_reached",
            details={"max_books": policy.max_books, "open_loans": open_count},
        )
    if await repo.member_has_open_loan_for_book(db, member.id, book.id):
        raise Conflict("This member already has a copy of this title", code="already_borrowed")
    due_on = data.due_on or calc.default_due_date(on, policy.loan_days)
    if due_on < on:
        raise ValidationFailed(
            "The due date cannot be before the issue date",
            details={"due_on": "Must be on or after today"},
        )
    loan = LibraryLoan(
        copy_id=copy.id,
        book_id=book.id,
        member_id=member.id,
        issued_on=on,
        due_on=due_on,
        status=LibraryLoanStatus.ISSUED,
        issued_by_id=actor.id if actor else None,
        note=data.note,
    )
    copy.status = LibraryCopyStatus.ISSUED
    db.add(loan)
    try:
        async with db.begin_nested():
            await db.flush()
    except IntegrityError as exc:  # pragma: no cover - the copy lock prevents this
        raise Conflict("This copy is already on loan", code="copy_not_available") from exc
    await audit.record(
        db,
        actor,
        "issue",
        "library_loan",
        loan.id,
        {
            "member_id": member.id,
            "copy_id": copy.id,
            "accession_no": copy.accession_no,
            "issued_on": on,
            "due_on": due_on,
        },
    )
    return loan


async def issue_book(
    db: AsyncSession, actor: CurrentUser, data: LibraryIssueCreate
) -> LibraryLoanRead:
    loan = await issue_locked(db, actor, data, await today(db))
    await db.commit()
    return await loan_read(db, loan.id)


# --- Close: return / lost ---------------------------------------------------------------------


async def _open_loan(db: AsyncSession, loan_id: int) -> LibraryLoan:
    loan = await repo.lock_loan(db, loan_id)
    if loan is None:
        raise NotFound("Loan not found")
    if loan.status is not LibraryLoanStatus.ISSUED:
        raise Conflict(f"This loan is already {loan.status.value}", code="loan_closed")
    return loan


def _closing_date(loan: LibraryLoan, value: date | None, on: date, field: str) -> date:
    closed = value or on
    if closed > on:
        raise ValidationFailed("The date cannot be in the future", details={field: "In the future"})
    if closed < loan.issued_on:
        raise ValidationFailed(
            "The date cannot be before the issue date", details={field: "Before the issue date"}
        )
    return closed


async def _member_type(db: AsyncSession, member_id: int) -> LibraryMemberType:
    member = await db.get(LibraryMember, member_id)
    assert member is not None  # noqa: S101 - FK
    return member.member_type


async def _overdue_fine(db: AsyncSession, loan: LibraryLoan, closed_on: date) -> LibraryFine | None:
    policy = await effective_policy(db, await _member_type(db, loan.member_id))
    days = calc.overdue_days(loan.due_on, closed_on)
    amount = calc.overdue_fine(days, policy.fine_per_day, policy.max_fine)
    if amount <= 0:
        return None
    return LibraryFine(
        loan_id=loan.id,
        member_id=loan.member_id,
        reason=LibraryFineReason.OVERDUE,
        days_overdue=days,
        amount=amount,
        status=LibraryFineStatus.UNPAID,
    )


async def _locked_copy(db: AsyncSession, loan: LibraryLoan) -> LibraryBookCopy:
    copy = await repo.lock_copy(db, loan.copy_id)
    assert copy is not None  # noqa: S101 - FK
    return copy


async def _record_fines(db: AsyncSession, fines: list[LibraryFine | None]) -> list[LibraryFine]:
    real = [f for f in fines if f is not None]
    db.add_all(real)
    await db.flush()
    return real


async def return_locked(
    db: AsyncSession, actor: CurrentUser | None, loan_id: int, data: LibraryReturnCreate, on: date
) -> LibraryLoan:
    loan = await _open_loan(db, loan_id)
    returned_on = _closing_date(loan, data.returned_on, on, "returned_on")
    copy = await _locked_copy(db, loan)
    fines: list[LibraryFine | None] = [await _overdue_fine(db, loan, returned_on)]
    damaged = data.condition == "damaged"
    if damaged and data.damage_charge and data.damage_charge > 0:
        fines.append(
            LibraryFine(
                loan_id=loan.id,
                member_id=loan.member_id,
                reason=LibraryFineReason.DAMAGED,
                amount=calc.money(data.damage_charge),
                status=LibraryFineStatus.UNPAID,
            )
        )
    loan.status = LibraryLoanStatus.RETURNED
    loan.returned_on = returned_on
    loan.closed_by_id = actor.id if actor else None
    loan.return_note = data.note
    copy.status = LibraryCopyStatus.DAMAGED if damaged else LibraryCopyStatus.AVAILABLE
    recorded = await _record_fines(db, fines)
    await audit.record(
        db,
        actor,
        "return",
        "library_loan",
        loan.id,
        {
            "returned_on": returned_on,
            "condition": data.condition,
            "fines": [{"reason": f.reason.value, "amount": f.amount} for f in recorded],
        },
    )
    return loan


async def return_book(
    db: AsyncSession, actor: CurrentUser, loan_id: int, data: LibraryReturnCreate
) -> LibraryLoanRead:
    loan = await return_locked(db, actor, loan_id, data, await today(db))
    await db.commit()
    return await loan_read(db, loan.id)


async def mark_lost(
    db: AsyncSession, actor: CurrentUser, loan_id: int, data: LibraryLostCreate
) -> LibraryLoanRead:
    on = await today(db)
    loan = await _open_loan(db, loan_id)
    reported_on = _closing_date(loan, data.reported_on, on, "reported_on")
    copy = await _locked_copy(db, loan)
    book = await db.get(LibraryBook, loan.book_id)
    charge = calc.lost_charge(data.charge, copy.price, book.price if book else None)
    fines: list[LibraryFine | None] = [await _overdue_fine(db, loan, reported_on)]
    if charge > 0:
        fines.append(
            LibraryFine(
                loan_id=loan.id,
                member_id=loan.member_id,
                reason=LibraryFineReason.LOST,
                amount=charge,
                status=LibraryFineStatus.UNPAID,
            )
        )
    loan.status = LibraryLoanStatus.LOST
    loan.returned_on = reported_on
    loan.closed_by_id = actor.id
    loan.return_note = data.note
    copy.status = LibraryCopyStatus.LOST
    recorded = await _record_fines(db, fines)
    await audit.record(
        db,
        actor,
        "lost",
        "library_loan",
        loan.id,
        {
            "reported_on": reported_on,
            "fines": [{"reason": f.reason.value, "amount": f.amount} for f in recorded],
        },
    )
    await db.commit()
    return await loan_read(db, loan.id)


async def renew_loan(
    db: AsyncSession, actor: CurrentUser, loan_id: int, data: LibraryRenewCreate
) -> LibraryLoanRead:
    on = await today(db)
    loan = await _open_loan(db, loan_id)
    member = await repo.get_member(db, loan.member_id)
    if member is None or not member.is_active:
        raise Conflict("This membership is suspended", code="member_inactive")
    policy = await effective_policy(db, member.member_type)
    if loan.renew_count >= policy.max_renewals:
        raise Conflict(
            f"Renewal limit reached ({policy.max_renewals})",
            code="renewal_limit_reached",
            details={"max_renewals": policy.max_renewals},
        )
    if loan.due_on < on:
        raise Conflict(
            "Overdue loans cannot be renewed; return the book and settle the fine",
            code="loan_overdue",
        )
    new_due = data.due_on or calc.renewed_due_date(loan.due_on, on, policy.loan_days)
    if new_due <= loan.due_on:
        raise ValidationFailed(
            "The new due date must be after the current one",
            details={"due_on": "Must be after the current due date"},
        )
    old_due = loan.due_on
    loan.due_on = new_due
    loan.renew_count += 1
    await audit.record(
        db,
        actor,
        "renew",
        "library_loan",
        loan.id,
        {"due_on": {"from": old_due, "to": new_due}, "renew_count": loan.renew_count},
    )
    await db.commit()
    return await loan_read(db, loan.id)


# --- Fines ------------------------------------------------------------------------------------


def _fine_read(row: Any) -> LibraryFineRead:
    fine: LibraryFine = row[0]
    member_type, card_no, title, accession = row[1:5]
    return LibraryFineRead(
        id=fine.id,
        loan_id=fine.loan_id,
        member_id=fine.member_id,
        member_type=member_type,
        member_name=PersonColumns(row[5:16]).full_name,
        card_no=card_no,
        book_title=title,
        accession_no=accession,
        reason=fine.reason,
        days_overdue=fine.days_overdue,
        amount=fine.amount,
        status=fine.status,
        settled_on=fine.settled_on,
        note=fine.note,
        created_at=fine.created_at,
    )


async def list_fines(
    db: AsyncSession,
    params: PageParams,
    *,
    status: LibraryFineStatus | None = None,
    member_id: int | None = None,
) -> Page[LibraryFineRead]:
    stmt = repo.fines_stmt(params.search, status=status, member_id=member_id)
    stmt = apply_sort(stmt, params.sort or "-created_at", FINE_SORT, [LibraryFine.id.desc()])
    rows, total = await paginate(db, stmt, params, scalars=False)
    return Page[LibraryFineRead](
        items=[_fine_read(r) for r in rows], total=total, page=params.page, size=params.size
    )


async def fine_read(db: AsyncSession, fine_id: int) -> LibraryFineRead:
    row = (await db.execute(repo.fines_stmt(None).where(LibraryFine.id == fine_id))).one_or_none()
    if row is None:
        raise NotFound("Fine not found")
    return _fine_read(row)


async def _unpaid_fine(db: AsyncSession, fine_id: int) -> LibraryFine:
    fine = await repo.lock_fine(db, fine_id)
    if fine is None:
        raise NotFound("Fine not found")
    if fine.status is not LibraryFineStatus.UNPAID:
        raise Conflict(f"This fine is already {fine.status.value}", code="fine_settled")
    return fine


async def pay_fine(
    db: AsyncSession, actor: CurrentUser, fine_id: int, data: LibraryFinePay
) -> LibraryFineRead:
    on = await today(db)
    fine = await _unpaid_fine(db, fine_id)
    paid_on = data.paid_on or on
    if paid_on > on:
        raise ValidationFailed("The date cannot be in the future", details={"paid_on": "Future"})
    fine.status = LibraryFineStatus.PAID
    fine.settled_on = paid_on
    fine.settled_by_id = actor.id
    fine.note = data.note
    await audit.record(
        db, actor, "pay", "library_fine", fine.id, {"amount": fine.amount, "paid_on": paid_on}
    )
    await db.commit()
    return await fine_read(db, fine.id)


async def waive_fine(
    db: AsyncSession, actor: CurrentUser, fine_id: int, data: LibraryFineWaive
) -> LibraryFineRead:
    on = await today(db)
    fine = await _unpaid_fine(db, fine_id)
    fine.status = LibraryFineStatus.WAIVED
    fine.settled_on = on
    fine.settled_by_id = actor.id
    fine.note = data.reason
    await audit.record(
        db, actor, "waive", "library_fine", fine.id, {"amount": fine.amount, "reason": data.reason}
    )
    await db.commit()
    return await fine_read(db, fine.id)
