"""Library reports: JSON pages, or ``?format=csv`` for the whole filtered list."""

from __future__ import annotations

from datetime import date
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, Query
from fastapi.responses import Response

from app.core.deps import AcademicYearDep, CurrentUser, DbSession, require_permission
from app.core.pagination import Page, PageParams, page_params
from app.modules.library import reports
from app.modules.library.models import LibraryLoanStatus, LibraryMemberType
from app.modules.library.schemas import LibraryInventoryReportRow, LibraryLoanReportRow

router = APIRouter(prefix="/library/reports", tags=["library"])
Params = Annotated[PageParams, Depends(page_params)]
Format = Literal["json", "csv"]
_CSV: dict[int | str, dict[str, Any]] = {200: {"content": {"text/csv": {}}}}


def perm(resource: str, action: str) -> Any:
    return Annotated[CurrentUser, Depends(require_permission(resource, action))]


P_issue_report = perm("book_issue_report", "view")
P_due_report = perm("book_due_report", "view")
P_inventory_report = perm("book_inventory_report", "view")
P_history_report = perm("book_issue_return_report", "view")


async def _loan_report(
    db: DbSession,
    kind: reports.ReportKind,
    params: PageParams,
    year_id: int,
    *,
    date_from: date | None,
    date_to: date | None,
    member_type: LibraryMemberType | None,
    status: LibraryLoanStatus | None = None,
    overdue_only: bool = False,
    fmt: Format,
) -> Page[LibraryLoanReportRow] | Response:
    if fmt == "csv":
        return await reports.loan_report_csv(
            db,
            kind,
            date_from=date_from,
            date_to=date_to,
            member_type=member_type,
            status=status,
            overdue_only=overdue_only,
            search=params.search,
            year_id=year_id,
        )
    return await reports.loan_report(
        db,
        kind,
        params,
        date_from=date_from,
        date_to=date_to,
        member_type=member_type,
        status=status,
        overdue_only=overdue_only,
        year_id=year_id,
    )


@router.get(
    "/issued",
    response_model=Page[LibraryLoanReportRow],
    responses=_CSV,
    summary="Book issue report: copies still out, issued in the period",
)
async def issued_report(
    db: DbSession,
    _: P_issue_report,
    year: AcademicYearDep,
    params: Params,
    date_from: date | None = None,
    date_to: date | None = None,
    member_type: LibraryMemberType | None = None,
    fmt: Annotated[Format, Query(alias="format")] = "json",
) -> Any:
    return await _loan_report(
        db, "issued", params, year.id, date_from=date_from, date_to=date_to,
        member_type=member_type, fmt=fmt,
    )  # fmt: skip


@router.get(
    "/due",
    response_model=Page[LibraryLoanReportRow],
    responses=_CSV,
    summary="Due / overdue report: open loans due in the period (overdue_only for late ones)",
)
async def due_report(
    db: DbSession,
    _: P_due_report,
    year: AcademicYearDep,
    params: Params,
    date_from: date | None = None,
    date_to: date | None = None,
    member_type: LibraryMemberType | None = None,
    overdue_only: bool = False,
    fmt: Annotated[Format, Query(alias="format")] = "json",
) -> Any:
    return await _loan_report(
        db, "due", params, year.id, date_from=date_from, date_to=date_to,
        member_type=member_type, overdue_only=overdue_only, fmt=fmt,
    )  # fmt: skip


@router.get(
    "/history",
    response_model=Page[LibraryLoanReportRow],
    responses=_CSV,
    summary="Issue / return history: every loan issued in the period",
)
async def history_report(
    db: DbSession,
    _: P_history_report,
    year: AcademicYearDep,
    params: Params,
    date_from: date | None = None,
    date_to: date | None = None,
    member_type: LibraryMemberType | None = None,
    loan_status: Annotated[LibraryLoanStatus | None, Query(alias="status")] = None,
    fmt: Annotated[Format, Query(alias="format")] = "json",
) -> Any:
    return await _loan_report(
        db, "history", params, year.id, date_from=date_from, date_to=date_to,
        member_type=member_type, status=loan_status, fmt=fmt,
    )  # fmt: skip


@router.get(
    "/inventory",
    response_model=Page[LibraryInventoryReportRow],
    responses=_CSV,
    summary="Book inventory: copies per title by status (acquired in the period)",
)
async def inventory_report(
    db: DbSession,
    _: P_inventory_report,
    params: Params,
    date_from: date | None = None,
    date_to: date | None = None,
    subject: Annotated[str | None, Query(max_length=100)] = None,
    fmt: Annotated[Format, Query(alias="format")] = "json",
) -> Any:
    if fmt == "csv":
        return await reports.inventory_report_csv(
            db, date_from=date_from, date_to=date_to, subject=subject, search=params.search
        )
    return await reports.inventory_report(
        db, params, date_from=date_from, date_to=date_to, subject=subject
    )
