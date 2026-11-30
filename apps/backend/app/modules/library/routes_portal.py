"""Portal library endpoints (students and parents; ownership checked in the service)."""

from __future__ import annotations

from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Query

from app.core.deps import CurrentUser, DbSession, require_portal_user
from app.core.pagination import Page, PageParams, page_params
from app.modules.library import portal
from app.modules.library.schemas import (
    LibraryCatalogBook,
    LibraryPortalFine,
    LibraryPortalLoan,
    LibraryPortalSummary,
)

router = APIRouter(prefix="/portal/library", tags=["portal"])
PortalUser = Annotated[CurrentUser, Depends(require_portal_user())]
Params = Annotated[PageParams, Depends(page_params)]


@router.get(
    "/students/{student_id}/summary",
    response_model=LibraryPortalSummary,
    summary="Library card, limits, books out and unpaid fines of the student / child",
)
async def summary(db: DbSession, current: PortalUser, student_id: int) -> LibraryPortalSummary:
    return await portal.summary(db, current, student_id)


@router.get(
    "/students/{student_id}/loans",
    response_model=Page[LibraryPortalLoan],
    summary="Books issued to the student / child (current or all) with due dates",
)
async def loans(
    db: DbSession,
    current: PortalUser,
    student_id: int,
    params: Params,
    scope: Literal["current", "all"] = "current",
) -> Page[LibraryPortalLoan]:
    return await portal.loans(db, current, student_id, params, current_only=scope == "current")


@router.get(
    "/students/{student_id}/fines",
    response_model=Page[LibraryPortalFine],
    summary="Library fines of the student / child",
)
async def fines(
    db: DbSession, current: PortalUser, student_id: int, params: Params
) -> Page[LibraryPortalFine]:
    return await portal.fines(db, current, student_id, params)


@router.get(
    "/catalog",
    response_model=Page[LibraryCatalogBook],
    summary="Search the catalogue (availability only)",
)
async def catalog(
    db: DbSession,
    current: PortalUser,
    params: Params,
    subject: Annotated[str | None, Query(max_length=100)] = None,
    available_only: bool = False,
) -> Page[LibraryCatalogBook]:
    return await portal.catalogue(
        db, current, params, subject=subject, available_only=available_only
    )
