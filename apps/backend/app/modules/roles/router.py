from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Query, status

from app.core.deps import CurrentUser, DbSession, require_any_permission, require_permission
from app.core.pagination import Page, PageParams, page_params
from app.modules.roles import service
from app.modules.roles.schemas import (
    CatalogModule,
    RoleBrief,
    RoleCreate,
    RolePermissionsUpdate,
    RoleRead,
    RoleUpdate,
)

router = APIRouter(tags=["roles"])

CanView = Annotated[CurrentUser, Depends(require_permission("role", "view"))]
CanAdd = Annotated[CurrentUser, Depends(require_permission("role", "add"))]
CanEdit = Annotated[CurrentUser, Depends(require_permission("role", "edit"))]
CanDelete = Annotated[CurrentUser, Depends(require_permission("role", "delete"))]
CanListOptions = Annotated[
    CurrentUser, Depends(require_any_permission("role:view", "user_account:view"))
]


@router.get("/permissions", response_model=list[CatalogModule], summary="Permission catalog")
async def get_catalog(_: CanView) -> list[CatalogModule]:
    return service.catalog()


@router.get("/roles", response_model=Page[RoleRead], summary="List roles")
async def list_roles(
    db: DbSession, _: CanView, params: Annotated[PageParams, Depends(page_params)]
) -> Page[RoleRead]:
    return await service.list_roles(db, params)


@router.get(
    "/roles/options",
    response_model=Page[RoleBrief],
    summary="Light role list (id, name) for pickers and filters",
)
async def list_role_options(
    db: DbSession,
    _: CanListOptions,
    params: Annotated[PageParams, Depends(page_params)],
    active_only: Annotated[bool, Query()] = False,
) -> Page[RoleBrief]:
    return await service.list_role_options(db, params, active_only=active_only)


@router.post(
    "/roles", response_model=RoleRead, status_code=status.HTTP_201_CREATED, summary="Create role"
)
async def create_role(db: DbSession, actor: CanAdd, body: RoleCreate) -> RoleRead:
    return await service.create_role(db, actor, body)


@router.get("/roles/{role_id}", response_model=RoleRead, summary="Get role")
async def get_role(db: DbSession, _: CanView, role_id: int) -> RoleRead:
    return await service.read_role(db, role_id)


@router.patch("/roles/{role_id}", response_model=RoleRead, summary="Update role")
async def update_role(db: DbSession, actor: CanEdit, role_id: int, body: RoleUpdate) -> RoleRead:
    return await service.update_role(db, actor, role_id, body)


@router.put(
    "/roles/{role_id}/permissions", response_model=RoleRead, summary="Replace role permissions"
)
async def set_role_permissions(
    db: DbSession, actor: CanEdit, role_id: int, body: RolePermissionsUpdate
) -> RoleRead:
    return await service.set_permissions(db, actor, role_id, body.permissions)


@router.delete("/roles/{role_id}", status_code=status.HTTP_204_NO_CONTENT, summary="Delete role")
async def delete_role(db: DbSession, actor: CanDelete, role_id: int) -> None:
    await service.delete_role(db, actor, role_id)
