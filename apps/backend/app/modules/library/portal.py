"""Student/parent portal reads. Every function checks the module, the portal feature and
ownership first (404 for a student that is not the user's own / child)."""

from __future__ import annotations

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.deps import CurrentUser, get_school_settings_row
from app.core.errors import PermissionDenied
from app.core.ownership import ensure_student_access
from app.core.pagination import Page, PageParams, apply_sort, paginate
from app.modules.library import calc, catalog
from app.modules.library import repository as repo
from app.modules.library.common import effective_policy, today
from app.modules.library.loans import FINE_SORT, LOAN_SORT
from app.modules.library.models import (
    LibraryFine,
    LibraryLoan,
    LibraryLoanStatus,
    LibraryMemberType,
)
from app.modules.library.schemas import (
    LibraryCatalogBook,
    LibraryPortalFine,
    LibraryPortalLoan,
    LibraryPortalSummary,
)
from app.modules.settings.service import effective_portal, is_module_enabled
from app.modules.users.models import UserType


async def ensure_portal_enabled(db: AsyncSession, current: CurrentUser) -> None:
    if not await is_module_enabled(db, "library"):
        raise PermissionDenied("The library is not enabled", code="module_disabled")
    row = await get_school_settings_row(db)
    if row is None:
        return
    panel = "parent" if current.user_type is UserType.PARENT else "student"
    if not effective_portal(row, panel).get("library", False):
        raise PermissionDenied("The library is not enabled in the portal", code="feature_disabled")


async def _check(db: AsyncSession, current: CurrentUser, student_id: int) -> None:
    await ensure_portal_enabled(db, current)
    await ensure_student_access(db, current, student_id)


async def summary(db: AsyncSession, current: CurrentUser, student_id: int) -> LibraryPortalSummary:
    await _check(db, current, student_id)
    member = await repo.member_for_student(db, student_id)
    if member is None:
        return LibraryPortalSummary(is_member=False)
    policy = await effective_policy(db, LibraryMemberType.STUDENT)
    open_loans, overdue, fines = (await repo.member_stats(db, [member.id], await today(db)))[
        member.id
    ]
    return LibraryPortalSummary(
        is_member=True,
        card_no=member.card_no,
        joined_on=member.joined_on,
        member_active=member.is_active,
        max_books=policy.max_books,
        loan_days=policy.loan_days,
        open_loans=open_loans,
        overdue_loans=overdue,
        unpaid_fines=calc.money(fines),
    )


async def loans(
    db: AsyncSession,
    current: CurrentUser,
    student_id: int,
    params: PageParams,
    *,
    current_only: bool,
) -> Page[LibraryPortalLoan]:
    await _check(db, current, student_id)
    member = await repo.member_for_student(db, student_id)
    if member is None:
        return Page[LibraryPortalLoan](items=[], total=0, page=params.page, size=params.size)
    stmt = repo.loans_stmt(
        params.search,
        member_id=member.id,
        status=LibraryLoanStatus.ISSUED if current_only else None,
    )
    stmt = apply_sort(stmt, params.sort or "-issued_on", LOAN_SORT, [LibraryLoan.id.desc()])
    rows, total = await paginate(db, stmt, params, scalars=False)
    on = await today(db)
    policy = await effective_policy(db, LibraryMemberType.STUDENT)
    items = []
    for row in rows:
        loan: LibraryLoan = row[0]
        is_open = loan.status is LibraryLoanStatus.ISSUED
        days = calc.overdue_days(loan.due_on, on if is_open else (loan.returned_on or on))
        items.append(
            LibraryPortalLoan(
                id=loan.id,
                book_title=row[1],
                author=row[2],
                accession_no=row[4],
                issued_on=loan.issued_on,
                due_on=loan.due_on,
                returned_on=loan.returned_on,
                status=loan.status,
                renew_count=loan.renew_count,
                days_overdue=days,
                fine_estimate=(
                    calc.overdue_fine(days, policy.fine_per_day, policy.max_fine)
                    if is_open
                    else calc.ZERO
                ),
            )
        )
    return Page[LibraryPortalLoan](items=items, total=total, page=params.page, size=params.size)


async def fines(
    db: AsyncSession, current: CurrentUser, student_id: int, params: PageParams
) -> Page[LibraryPortalFine]:
    await _check(db, current, student_id)
    member = await repo.member_for_student(db, student_id)
    if member is None:
        return Page[LibraryPortalFine](items=[], total=0, page=params.page, size=params.size)
    stmt = repo.fines_stmt(None, member_id=member.id)
    stmt = apply_sort(stmt, params.sort or "-created_at", FINE_SORT, [LibraryFine.id.desc()])
    rows, total = await paginate(db, stmt, params, scalars=False)
    items = [
        LibraryPortalFine(
            id=row[0].id,
            book_title=row[3],
            reason=row[0].reason,
            days_overdue=row[0].days_overdue,
            amount=row[0].amount,
            status=row[0].status,
            settled_on=row[0].settled_on,
            created_at=row[0].created_at,
        )
        for row in rows
    ]
    return Page[LibraryPortalFine](items=items, total=total, page=params.page, size=params.size)


async def catalogue(
    db: AsyncSession,
    current: CurrentUser,
    params: PageParams,
    *,
    subject: str | None,
    available_only: bool,
) -> Page[LibraryCatalogBook]:
    await ensure_portal_enabled(db, current)
    return await catalog.list_catalog(db, params, subject=subject, available_only=available_only)
