"""Custom fields, System Fields, student profile update (settings, queue, portal)."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Query

from app.core.deps import (
    AcademicYearDep,
    CurrentUser,
    DbSession,
    require_permission,
    require_portal_user,
    require_staff_user,
)
from app.core.errors import PermissionDenied
from app.core.pagination import Page, PageParams, page_params
from app.modules.custom_fields import profile_service, service
from app.modules.custom_fields.models import CustomFieldEntity, ProfileRequestStatus
from app.modules.custom_fields.schemas import (
    CustomFieldCreate,
    CustomFieldListItem,
    CustomFieldRead,
    CustomFieldReorder,
    CustomFieldSystemFieldsRead,
    CustomFieldSystemFieldsUpdate,
    CustomFieldUpdate,
    ProfileUpdatePortalEdit,
    ProfileUpdatePortalInfo,
    ProfileUpdatePortalResult,
    ProfileUpdateRequestRead,
    ProfileUpdateReview,
    ProfileUpdateSettingsRead,
    ProfileUpdateSettingsUpdate,
)

router = APIRouter()
Params = Annotated[PageParams, Depends(page_params)]
StaffUser = Annotated[CurrentUser, Depends(require_staff_user())]
PortalUser = Annotated[CurrentUser, Depends(require_portal_user())]

CfView = Annotated[CurrentUser, Depends(require_permission("custom_field", "view"))]
CfAdd = Annotated[CurrentUser, Depends(require_permission("custom_field", "add"))]
CfEdit = Annotated[CurrentUser, Depends(require_permission("custom_field", "edit"))]
CfDelete = Annotated[CurrentUser, Depends(require_permission("custom_field", "delete"))]
SfEdit = Annotated[CurrentUser, Depends(require_permission("system_field", "edit"))]
SpuView = Annotated[CurrentUser, Depends(require_permission("student_profile_update", "view"))]
SpuEdit = Annotated[CurrentUser, Depends(require_permission("student_profile_update", "edit"))]

# Forms (student / staff create & edit) need the definitions and toggles of their entity.
FORM_PERMISSIONS = {
    CustomFieldEntity.STUDENT: ("student:view", "student:add", "student:edit"),
    CustomFieldEntity.STAFF: ("staff:view", "staff:add", "staff:edit"),
}


def ensure_form_access(current: CurrentUser, entity: CustomFieldEntity, admin_key: str) -> None:
    keys = (admin_key, *FORM_PERMISSIONS[entity])
    if not any(current.has_key(k) for k in keys):
        raise PermissionDenied(details={"required_any": list(keys)})


# --- Custom field definitions -----------------------------------------------------------------

defs = APIRouter(prefix="/custom-fields", tags=["custom-fields"])


@defs.get("", response_model=Page[CustomFieldListItem], summary="List custom field definitions")
async def list_definitions(
    db: DbSession,
    _: CfView,
    params: Params,
    entity: CustomFieldEntity | None = None,
    is_active: bool | None = None,
) -> Page[CustomFieldListItem]:
    return await service.list_definitions(db, params, entity, is_active)


@defs.get(
    "/active",
    response_model=list[CustomFieldRead],
    summary="Active definitions of an entity, in display order (for the profile forms)",
)
async def active_definitions(
    db: DbSession, current: StaffUser, entity: Annotated[CustomFieldEntity, Query()]
) -> list[CustomFieldRead]:
    ensure_form_access(current, entity, "custom_field:view")
    return await service.active_definitions(db, entity)


@defs.put("/order", response_model=list[CustomFieldRead], summary="Change the display order")
async def reorder(db: DbSession, actor: CfEdit, body: CustomFieldReorder) -> list[CustomFieldRead]:
    return await service.reorder_definitions(db, actor, body)


@defs.post("", response_model=CustomFieldListItem, status_code=201, summary="Create a custom field")
async def create_definition(
    db: DbSession, actor: CfAdd, body: CustomFieldCreate
) -> CustomFieldListItem:
    return await service.create_definition(db, actor, body)


@defs.get("/{definition_id}", response_model=CustomFieldListItem, summary="Get a custom field")
async def read_definition(db: DbSession, _: CfView, definition_id: int) -> CustomFieldListItem:
    return await service.read_definition(db, definition_id)


@defs.patch("/{definition_id}", response_model=CustomFieldListItem, summary="Update a custom field")
async def update_definition(
    db: DbSession, actor: CfEdit, definition_id: int, body: CustomFieldUpdate
) -> CustomFieldListItem:
    return await service.update_definition(db, actor, definition_id, body)


@defs.delete(
    "/{definition_id}",
    status_code=204,
    summary="Delete a custom field that has no stored values (409 otherwise)",
)
async def delete_definition(db: DbSession, actor: CfDelete, definition_id: int) -> None:
    await service.delete_definition(db, actor, definition_id)


# --- System fields ----------------------------------------------------------------------------

system = APIRouter(prefix="/system-fields", tags=["system-fields"])


@system.get(
    "/{entity}",
    response_model=CustomFieldSystemFieldsRead,
    summary="Built-in optional fields: shown / required (for settings and the profile forms)",
)
async def read_system_fields(
    db: DbSession, current: StaffUser, entity: CustomFieldEntity
) -> CustomFieldSystemFieldsRead:
    ensure_form_access(current, entity, "system_field:view")
    return await service.read_system_fields(db, entity)


@system.put(
    "/{entity}", response_model=CustomFieldSystemFieldsRead, summary="Update System Fields toggles"
)
async def update_system_fields(
    db: DbSession, actor: SfEdit, entity: CustomFieldEntity, body: CustomFieldSystemFieldsUpdate
) -> CustomFieldSystemFieldsRead:
    return await service.update_system_fields(db, actor, entity, body)


# --- Student profile update (staff) -----------------------------------------------------------

spu = APIRouter(prefix="/student-profile-update", tags=["student-profile-update"])


@spu.get(
    "/settings",
    response_model=ProfileUpdateSettingsRead,
    summary="Which profile fields students / parents may edit",
)
async def read_profile_settings(db: DbSession, _: SpuView) -> ProfileUpdateSettingsRead:
    return await service.read_profile_settings(db)


@spu.put(
    "/settings", response_model=ProfileUpdateSettingsRead, summary="Update profile edit settings"
)
async def update_profile_settings(
    db: DbSession, actor: SpuEdit, body: ProfileUpdateSettingsUpdate
) -> ProfileUpdateSettingsRead:
    return await service.update_profile_settings(db, actor, body)


@spu.get(
    "/requests",
    response_model=Page[ProfileUpdateRequestRead],
    summary="Profile change requests (approval queue)",
)
async def list_requests(
    db: DbSession,
    _: SpuView,
    params: Params,
    year: AcademicYearDep,
    status: ProfileRequestStatus | None = None,
    student_id: int | None = None,
) -> Page[ProfileUpdateRequestRead]:
    return await profile_service.list_requests(db, params, year, status, student_id)


@spu.get(
    "/requests/{request_id}",
    response_model=ProfileUpdateRequestRead,
    summary="Get a profile change request",
)
async def read_request(
    db: DbSession, _: SpuView, request_id: int, year: AcademicYearDep
) -> ProfileUpdateRequestRead:
    return await profile_service.read_request(db, request_id, year)


@spu.post(
    "/requests/{request_id}/approve",
    response_model=ProfileUpdateRequestRead,
    summary="Approve and apply a profile change",
)
async def approve_request(
    db: DbSession,
    actor: SpuEdit,
    request_id: int,
    year: AcademicYearDep,
    body: ProfileUpdateReview | None = None,
) -> ProfileUpdateRequestRead:
    return await profile_service.approve_request(
        db, actor, request_id, year, body or ProfileUpdateReview()
    )


@spu.post(
    "/requests/{request_id}/reject",
    response_model=ProfileUpdateRequestRead,
    summary="Reject a profile change",
)
async def reject_request(
    db: DbSession,
    actor: SpuEdit,
    request_id: int,
    year: AcademicYearDep,
    body: ProfileUpdateReview | None = None,
) -> ProfileUpdateRequestRead:
    return await profile_service.reject_request(
        db, actor, request_id, year, body or ProfileUpdateReview()
    )


# --- Portal -----------------------------------------------------------------------------------

portal = APIRouter(prefix="/portal/students/{student_id}", tags=["portal"])


@portal.get(
    "/profile-update",
    response_model=ProfileUpdatePortalInfo,
    summary="Editable profile fields, pending request and portal custom fields",
)
async def portal_info(
    db: DbSession, current: PortalUser, student_id: int, year: AcademicYearDep
) -> ProfileUpdatePortalInfo:
    return await profile_service.portal_info(db, current, student_id, year)


@portal.patch(
    "/profile",
    response_model=ProfileUpdatePortalResult,
    summary="Edit my / my child's profile (applied, or queued for approval)",
)
async def portal_submit(
    db: DbSession,
    current: PortalUser,
    student_id: int,
    year: AcademicYearDep,
    body: ProfileUpdatePortalEdit,
) -> ProfileUpdatePortalResult:
    return await profile_service.portal_submit(db, current, student_id, year, body)


@portal.post(
    "/profile-update/requests/{request_id}/cancel",
    response_model=ProfileUpdateRequestRead,
    summary="Cancel my pending profile change",
)
async def portal_cancel(
    db: DbSession, current: PortalUser, student_id: int, request_id: int, year: AcademicYearDep
) -> ProfileUpdateRequestRead:
    return await profile_service.portal_cancel(db, current, student_id, request_id, year)


router.include_router(defs)
router.include_router(system)
router.include_router(spu)
router.include_router(portal)
