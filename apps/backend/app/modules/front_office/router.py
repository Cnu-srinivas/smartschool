"""Front office router (auto-discovered): setup lookups and picker options here, enquiries in
``routes_enquiries``, the registers (visitors, calls, postal, complaints) in ``routes_records``.
"""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Query, status

from app.core.deps import (
    AcademicYearDep,
    CurrentUser,
    DbSession,
    require_any_permission,
    require_permission,
)
from app.core.pagination import Page, PageParams, page_params
from app.modules.front_office import service
from app.modules.front_office.routes_enquiries import router as enquiries_router
from app.modules.front_office.routes_records import router as records_router
from app.modules.front_office.schemas import (
    FrontOfficeClassOption,
    FrontOfficeClassSectionOption,
    FrontOfficeLookupCreate,
    FrontOfficeLookupKind,
    FrontOfficeLookupRead,
    FrontOfficeLookupUpdate,
    FrontOfficeStaffOption,
    FrontOfficeStudentOption,
)

Params = Annotated[PageParams, Depends(page_params)]
# Reading lookups/pickers is needed by every front office form, not only by the setup page.
AnyFrontOffice = Annotated[
    CurrentUser, Depends(require_any_permission(*service.FRONT_OFFICE_VIEW_KEYS))
]
SetupAdd = Annotated[CurrentUser, Depends(require_permission("front_office_setup", "add"))]
SetupEdit = Annotated[CurrentUser, Depends(require_permission("front_office_setup", "edit"))]
SetupDelete = Annotated[CurrentUser, Depends(require_permission("front_office_setup", "delete"))]

setup = APIRouter(prefix="/front-office", tags=["front-office"])


@setup.get(
    "/setup/{kind}",
    response_model=Page[FrontOfficeLookupRead],
    summary="List visitor purposes / complaint types / sources / references",
)
async def list_lookups(
    db: DbSession,
    _: AnyFrontOffice,
    params: Params,
    kind: FrontOfficeLookupKind,
    is_active: bool | None = None,
) -> Page[FrontOfficeLookupRead]:
    return await service.list_lookups(db, kind, params, is_active)


@setup.post(
    "/setup/{kind}",
    response_model=FrontOfficeLookupRead,
    status_code=status.HTTP_201_CREATED,
    summary="Add a front office lookup value",
)
async def create_lookup(
    db: DbSession, actor: SetupAdd, kind: FrontOfficeLookupKind, body: FrontOfficeLookupCreate
) -> FrontOfficeLookupRead:
    return await service.create_lookup(db, actor, kind, body)


@setup.patch(
    "/setup/{kind}/{item_id}",
    response_model=FrontOfficeLookupRead,
    summary="Update a front office lookup value",
)
async def update_lookup(
    db: DbSession,
    actor: SetupEdit,
    kind: FrontOfficeLookupKind,
    item_id: int,
    body: FrontOfficeLookupUpdate,
) -> FrontOfficeLookupRead:
    return await service.update_lookup(db, actor, kind, item_id, body)


@setup.delete(
    "/setup/{kind}/{item_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Delete a lookup value (refused while records use it)",
)
async def delete_lookup(
    db: DbSession, actor: SetupDelete, kind: FrontOfficeLookupKind, item_id: int
) -> None:
    await service.delete_lookup(db, actor, kind, item_id)


@setup.get(
    "/options/staff",
    response_model=Page[FrontOfficeStaffOption],
    summary="Active staff picker (assigned to / meeting with)",
)
async def staff_options(
    db: DbSession, _: AnyFrontOffice, params: Params
) -> Page[FrontOfficeStaffOption]:
    return await service.staff_options(db, params)


@setup.get(
    "/options/classes",
    response_model=Page[FrontOfficeClassOption],
    summary="Active class picker (class of interest)",
)
async def class_options(
    db: DbSession, _: AnyFrontOffice, params: Params
) -> Page[FrontOfficeClassOption]:
    return await service.class_options(db, params)


@setup.get(
    "/options/class-sections",
    response_model=Page[FrontOfficeClassSectionOption],
    summary="Active class-section picker",
)
async def class_section_options(
    db: DbSession,
    _: AnyFrontOffice,
    params: Params,
    class_id: Annotated[int | None, Query(ge=1)] = None,
) -> Page[FrontOfficeClassSectionOption]:
    return await service.class_section_options(db, params, class_id)


@setup.get(
    "/options/students",
    response_model=Page[FrontOfficeStudentOption],
    summary="Students enrolled in the academic year (visitor meeting with)",
)
async def student_options(
    db: DbSession,
    _: AnyFrontOffice,
    params: Params,
    year: AcademicYearDep,
    class_section_id: Annotated[int | None, Query(ge=1)] = None,
) -> Page[FrontOfficeStudentOption]:
    return await service.student_options(db, params, year, class_section_id)


router = APIRouter()
router.include_router(setup)
router.include_router(enquiries_router)
router.include_router(records_router)
