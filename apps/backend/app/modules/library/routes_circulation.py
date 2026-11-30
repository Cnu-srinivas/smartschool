"""Members, borrowing policies, loans (issue / return / renew / lost) and fines."""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Depends, Query, status

from app.core.deps import (
    AcademicYearDep,
    CurrentUser,
    DbSession,
    require_any_permission,
    require_permission,
)
from app.core.pagination import Page, PageParams, page_params
from app.modules.library import loans, members
from app.modules.library.models import LibraryFineStatus, LibraryLoanStatus, LibraryMemberType
from app.modules.library.schemas import (
    LibraryFinePay,
    LibraryFineRead,
    LibraryFineWaive,
    LibraryIssueCreate,
    LibraryLoanRead,
    LibraryLostCreate,
    LibraryMemberDetail,
    LibraryMemberRead,
    LibraryMemberUpdate,
    LibraryPolicyRead,
    LibraryPolicyUpdate,
    LibraryRenewCreate,
    LibraryReturnCreate,
    LibraryStaffCandidate,
    LibraryStaffMemberCreate,
    LibraryStudentCandidate,
    LibraryStudentMemberCreate,
)

router = APIRouter(prefix="/library", tags=["library"])
Params = Annotated[PageParams, Depends(page_params)]


def perm(resource: str, action: str) -> Any:
    return Annotated[CurrentUser, Depends(require_permission(resource, action))]


def any_perm(*keys: str) -> Any:
    return Annotated[CurrentUser, Depends(require_any_permission(*keys))]


P_issue_view = perm("book_issue_return", "view")
P_issue_add = perm("book_issue_return", "add")
P_issue_edit = perm("book_issue_return", "edit")
P_student_view = perm("library_member_student", "view")
P_student_add = perm("library_member_student", "add")
P_staff_view = perm("library_member_staff", "view")
P_staff_add = perm("library_member_staff", "add")
Any_member_view = any_perm(
    "book_issue_return:view", "library_member_student:view", "library_member_staff:view"
)
Any_member_add = any_perm("library_member_student:add", "library_member_staff:add")
Any_member_delete = any_perm("library_member_student:delete", "library_member_staff:delete")


# --- Policies ---------------------------------------------------------------------------------


@router.get(
    "/policies",
    response_model=list[LibraryPolicyRead],
    summary="Borrowing rules per member type (limits, loan days, fines)",
)
async def list_policies(db: DbSession, _: Any_member_view) -> list[LibraryPolicyRead]:
    return await members.list_policies(db)


@router.put(
    "/policies/{member_type}",
    response_model=LibraryPolicyRead,
    summary="Update the borrowing rules of a member type",
)
async def update_policy(
    db: DbSession, actor: P_issue_edit, member_type: LibraryMemberType, body: LibraryPolicyUpdate
) -> LibraryPolicyRead:
    return await members.update_policy(db, actor, member_type, body)


# --- Members ----------------------------------------------------------------------------------


@router.get(
    "/members",
    response_model=Page[LibraryMemberRead],
    summary="All members (issue desk search by name, card, admission no or employee ID)",
)
async def list_members(
    db: DbSession,
    _: P_issue_view,
    year: AcademicYearDep,
    params: Params,
    member_type: LibraryMemberType | None = None,
    is_active: bool | None = None,
) -> Page[LibraryMemberRead]:
    return await members.list_members(
        db, params, member_type=member_type, is_active=is_active, class_section_id=None, year=year
    )


@router.get(
    "/members/students",
    response_model=Page[LibraryMemberRead],
    summary="Student members (optionally of one class-section)",
)
async def list_student_members(
    db: DbSession,
    _: P_student_view,
    year: AcademicYearDep,
    params: Params,
    class_section_id: Annotated[int | None, Query(ge=1)] = None,
    is_active: bool | None = None,
) -> Page[LibraryMemberRead]:
    return await members.list_members(
        db,
        params,
        member_type=LibraryMemberType.STUDENT,
        is_active=is_active,
        class_section_id=class_section_id,
        year=year,
    )


@router.get(
    "/members/staff",
    response_model=Page[LibraryMemberRead],
    summary="Staff members",
)
async def list_staff_members(
    db: DbSession,
    _: P_staff_view,
    year: AcademicYearDep,
    params: Params,
    is_active: bool | None = None,
) -> Page[LibraryMemberRead]:
    return await members.list_members(
        db,
        params,
        member_type=LibraryMemberType.STAFF,
        is_active=is_active,
        class_section_id=None,
        year=year,
    )


@router.get(
    "/members/student-candidates",
    response_model=Page[LibraryStudentCandidate],
    summary="Enrolled students of the year with their membership (to add members)",
)
async def student_candidates(
    db: DbSession,
    _: P_student_view,
    year: AcademicYearDep,
    params: Params,
    class_section_id: Annotated[int | None, Query(ge=1)] = None,
) -> Page[LibraryStudentCandidate]:
    return await members.student_candidates(
        db, params, class_section_id=class_section_id, year=year
    )


@router.get(
    "/members/staff-candidates",
    response_model=Page[LibraryStaffCandidate],
    summary="Active staff with their membership (to add members)",
)
async def staff_candidates(
    db: DbSession, _: P_staff_view, params: Params
) -> Page[LibraryStaffCandidate]:
    return await members.staff_candidates(db, params)


@router.post(
    "/members/students",
    response_model=LibraryMemberRead,
    status_code=status.HTTP_201_CREATED,
    summary="Make a student a library member (card number given or generated)",
)
async def add_student_member(
    db: DbSession, actor: P_student_add, year: AcademicYearDep, body: LibraryStudentMemberCreate
) -> LibraryMemberRead:
    return await members.add_student_member(db, actor, body, year)


@router.post(
    "/members/staff",
    response_model=LibraryMemberRead,
    status_code=status.HTTP_201_CREATED,
    summary="Make a staff member a library member (card number given or generated)",
)
async def add_staff_member(
    db: DbSession, actor: P_staff_add, year: AcademicYearDep, body: LibraryStaffMemberCreate
) -> LibraryMemberRead:
    return await members.add_staff_member(db, actor, body, year)


@router.get(
    "/members/{member_id}",
    response_model=LibraryMemberDetail,
    summary="Member card: counts, unpaid fines and the borrowing rules that apply",
)
async def get_member(
    db: DbSession, actor: Any_member_view, year: AcademicYearDep, member_id: int
) -> LibraryMemberDetail:
    return await members.member_detail(db, actor, member_id, year)


@router.patch(
    "/members/{member_id}",
    response_model=LibraryMemberRead,
    summary="Change the card number, suspend or reactivate (needs the type's add permission)",
)
async def update_member(
    db: DbSession,
    actor: Any_member_add,
    year: AcademicYearDep,
    member_id: int,
    body: LibraryMemberUpdate,
) -> LibraryMemberRead:
    return await members.update_member(db, actor, member_id, body, year)


@router.delete(
    "/members/{member_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Surrender a membership (refused while books are out or fines unpaid)",
)
async def surrender_member(db: DbSession, actor: Any_member_delete, member_id: int) -> None:
    await members.surrender_member(db, actor, member_id)


# --- Loans ------------------------------------------------------------------------------------


@router.get("/loans", response_model=Page[LibraryLoanRead], summary="Loans (issue/return log)")
async def list_loans(
    db: DbSession,
    _: P_issue_view,
    params: Params,
    loan_status: Annotated[LibraryLoanStatus | None, Query(alias="status")] = None,
    member_id: Annotated[int | None, Query(ge=1)] = None,
    book_id: Annotated[int | None, Query(ge=1)] = None,
    member_type: LibraryMemberType | None = None,
    overdue: bool = False,
) -> Page[LibraryLoanRead]:
    return await loans.list_loans(
        db,
        params,
        status=loan_status,
        member_id=member_id,
        book_id=book_id,
        member_type=member_type,
        overdue=overdue,
    )


@router.post(
    "/loans",
    response_model=LibraryLoanRead,
    status_code=status.HTTP_201_CREATED,
    summary="Issue a copy to a member (limit, availability and status checked under lock)",
)
async def issue_book(
    db: DbSession, actor: P_issue_add, body: LibraryIssueCreate
) -> LibraryLoanRead:
    return await loans.issue_book(db, actor, body)


@router.get("/loans/{loan_id}", response_model=LibraryLoanRead, summary="One loan")
async def get_loan(db: DbSession, _: P_issue_view, loan_id: int) -> LibraryLoanRead:
    return await loans.loan_read(db, loan_id)


@router.post(
    "/loans/{loan_id}/return",
    response_model=LibraryLoanRead,
    summary="Return a copy (overdue fine computed on the server)",
)
async def return_book(
    db: DbSession, actor: P_issue_edit, loan_id: int, body: LibraryReturnCreate
) -> LibraryLoanRead:
    return await loans.return_book(db, actor, loan_id, body)


@router.post("/loans/{loan_id}/renew", response_model=LibraryLoanRead, summary="Renew a loan")
async def renew_loan(
    db: DbSession, actor: P_issue_edit, loan_id: int, body: LibraryRenewCreate
) -> LibraryLoanRead:
    return await loans.renew_loan(db, actor, loan_id, body)


@router.post(
    "/loans/{loan_id}/lost",
    response_model=LibraryLoanRead,
    summary="Report the copy lost (overdue fine + replacement charge)",
)
async def mark_lost(
    db: DbSession, actor: P_issue_edit, loan_id: int, body: LibraryLostCreate
) -> LibraryLoanRead:
    return await loans.mark_lost(db, actor, loan_id, body)


# --- Fines ------------------------------------------------------------------------------------


@router.get("/fines", response_model=Page[LibraryFineRead], summary="Library fines")
async def list_fines(
    db: DbSession,
    _: P_issue_view,
    params: Params,
    fine_status: Annotated[LibraryFineStatus | None, Query(alias="status")] = None,
    member_id: Annotated[int | None, Query(ge=1)] = None,
) -> Page[LibraryFineRead]:
    return await loans.list_fines(db, params, status=fine_status, member_id=member_id)


@router.post("/fines/{fine_id}/pay", response_model=LibraryFineRead, summary="Mark a fine paid")
async def pay_fine(
    db: DbSession, actor: P_issue_edit, fine_id: int, body: LibraryFinePay
) -> LibraryFineRead:
    return await loans.pay_fine(db, actor, fine_id, body)


@router.post("/fines/{fine_id}/waive", response_model=LibraryFineRead, summary="Waive a fine")
async def waive_fine(
    db: DbSession, actor: P_issue_edit, fine_id: int, body: LibraryFineWaive
) -> LibraryFineRead:
    return await loans.waive_fine(db, actor, fine_id, body)
