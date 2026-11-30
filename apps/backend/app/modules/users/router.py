from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Query, status

from app.core.deps import CurrentUser, DbSession, require_permission
from app.core.pagination import Page, PageParams, page_params
from app.modules.users import service
from app.modules.users.models import UserType
from app.modules.users.schemas import AdminPasswordReset, UserCreate, UserRead, UserUpdate

router = APIRouter(prefix="/users", tags=["users"])

CanView = Annotated[CurrentUser, Depends(require_permission("user_account", "view"))]
CanAdd = Annotated[CurrentUser, Depends(require_permission("user_account", "add"))]
CanEdit = Annotated[CurrentUser, Depends(require_permission("user_account", "edit"))]
CanDelete = Annotated[CurrentUser, Depends(require_permission("user_account", "delete"))]


@router.get("", response_model=Page[UserRead], summary="List user accounts")
async def list_users(
    db: DbSession,
    _: CanView,
    params: Annotated[PageParams, Depends(page_params)],
    user_type: Annotated[UserType | None, Query()] = None,
    is_active: Annotated[bool | None, Query()] = None,
    role_id: Annotated[int | None, Query(ge=1)] = None,
) -> Page[UserRead]:
    return await service.list_users(
        db, params, user_type=user_type, is_active=is_active, role_id=role_id
    )


@router.post(
    "",
    response_model=UserRead,
    status_code=status.HTTP_201_CREATED,
    summary="Create a staff login account",
)
async def create_user(db: DbSession, actor: CanAdd, body: UserCreate) -> UserRead:
    return await service.create_staff_account(db, actor, body)


@router.get("/{user_id}", response_model=UserRead, summary="Get user account")
async def get_user(db: DbSession, _: CanView, user_id: int) -> UserRead:
    return await service.read_user(db, await service.get_or_404(db, user_id))


@router.patch("/{user_id}", response_model=UserRead, summary="Update user account")
async def update_user(db: DbSession, actor: CanEdit, user_id: int, body: UserUpdate) -> UserRead:
    return await service.update_user(db, actor, user_id, body)


@router.post(
    "/{user_id}/password",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Reset another user's password",
)
async def reset_password(
    db: DbSession, actor: CanEdit, user_id: int, body: AdminPasswordReset
) -> None:
    await service.admin_reset_password(db, actor, user_id, body)


@router.delete(
    "/{user_id}", status_code=status.HTTP_204_NO_CONTENT, summary="Delete (deactivate) account"
)
async def delete_user(db: DbSession, actor: CanDelete, user_id: int) -> None:
    await service.delete_user(db, actor, user_id)
