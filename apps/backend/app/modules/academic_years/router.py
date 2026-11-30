from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Query, status

from app.core.deps import (
    CurrentUser,
    CurrentUserDep,
    DbSession,
    require_any_permission,
    require_permission,
)
from app.core.pagination import Page, PageParams, page_params
from app.modules.academic_years import service
from app.modules.academic_years.schemas import (
    AcademicYearCreate,
    AcademicYearRead,
    AcademicYearUpdate,
)

router = APIRouter(prefix="/academic-years", tags=["academic-years"])

# Listing is also allowed with the "quick session change" (year switcher) permission.
CanList = Annotated[
    CurrentUser,
    Depends(require_any_permission("academic_year:view", "academic_year_switch:view")),
]
CanView = Annotated[CurrentUser, Depends(require_permission("academic_year", "view"))]
CanAdd = Annotated[CurrentUser, Depends(require_permission("academic_year", "add"))]
CanEdit = Annotated[CurrentUser, Depends(require_permission("academic_year", "edit"))]
CanDelete = Annotated[CurrentUser, Depends(require_permission("academic_year", "delete"))]


@router.get("", response_model=Page[AcademicYearRead], summary="List academic years")
async def list_years(
    db: DbSession,
    _: CanList,
    params: Annotated[PageParams, Depends(page_params)],
    is_active: Annotated[bool | None, Query()] = None,
) -> Page[AcademicYearRead]:
    return await service.list_years(db, params, is_active)


@router.get("/current", response_model=AcademicYearRead, summary="Current academic year")
async def current_year(db: DbSession, _: CurrentUserDep) -> AcademicYearRead:
    return await service.read_current(db)


@router.post(
    "",
    response_model=AcademicYearRead,
    status_code=status.HTTP_201_CREATED,
    summary="Create academic year",
)
async def create_year(db: DbSession, actor: CanAdd, body: AcademicYearCreate) -> AcademicYearRead:
    return await service.create_year(db, actor, body)


@router.get("/{year_id}", response_model=AcademicYearRead, summary="Get academic year")
async def get_year(db: DbSession, _: CanView, year_id: int) -> AcademicYearRead:
    return await service.read_year(db, year_id)


@router.patch("/{year_id}", response_model=AcademicYearRead, summary="Update academic year")
async def update_year(
    db: DbSession, actor: CanEdit, year_id: int, body: AcademicYearUpdate
) -> AcademicYearRead:
    return await service.update_year(db, actor, year_id, body)


@router.post(
    "/{year_id}/set-current",
    response_model=AcademicYearRead,
    summary="Make this the school's current academic year",
)
async def set_current(db: DbSession, actor: CanEdit, year_id: int) -> AcademicYearRead:
    return await service.set_current(db, actor, year_id)


@router.delete("/{year_id}", status_code=status.HTTP_204_NO_CONTENT, summary="Delete academic year")
async def delete_year(db: DbSession, actor: CanDelete, year_id: int) -> None:
    await service.delete_year(db, actor, year_id)
