"""Reports -> User Log: login history (``user_log:view``); settings and purge are super-admin
only (fix P22: the legacy log could be wiped by any staff member, over GET)."""

from __future__ import annotations

from datetime import date
from typing import Annotated

from fastapi import APIRouter, Depends, Query
from fastapi.responses import Response

from app.core.deps import CurrentUser, DbSession, require_permission
from app.core.errors import PermissionDenied
from app.core.pagination import Page, PageParams, page_params
from app.modules.user_logs import service
from app.modules.user_logs.models import LoginResult
from app.modules.user_logs.schemas import (
    UserLogPurgeRequest,
    UserLogPurgeResult,
    UserLogRead,
    UserLogSettingsRead,
    UserLogSettingsUpdate,
)
from app.modules.users.models import UserType

router = APIRouter(prefix="/user-logs", tags=["user-logs"])
Params = Annotated[PageParams, Depends(page_params)]
LogView = Annotated[CurrentUser, Depends(require_permission("user_log", "view"))]


async def _superadmin_log_admin(
    current: CurrentUser = Depends(require_permission("user_log", "view")),
) -> CurrentUser:
    if not current.is_superadmin:
        raise PermissionDenied("Only a super admin can change or purge the login history")
    return current


LogAdmin = Annotated[CurrentUser, Depends(_superadmin_log_admin)]


class _Filters:
    def __init__(
        self,
        result: Annotated[LoginResult | None, Query()] = None,
        user_type: Annotated[UserType | None, Query()] = None,
        user_id: Annotated[int | None, Query(ge=1)] = None,
        date_from: Annotated[date | None, Query()] = None,
        date_to: Annotated[date | None, Query()] = None,
    ) -> None:
        self.values = {
            "result": result,
            "user_type": user_type,
            "user_id": user_id,
            "date_from": date_from,
            "date_to": date_to,
        }


Filters = Annotated[_Filters, Depends()]


@router.get("", response_model=Page[UserLogRead], summary="Login history")
async def list_user_logs(
    db: DbSession, _: LogView, params: Params, filters: Filters
) -> Page[UserLogRead]:
    return await service.list_entries(db, params, **filters.values)


@router.get(
    "/export",
    response_class=Response,
    responses={200: {"content": {"text/csv": {}}}},
    summary="Login history as CSV (same filters, newest first, up to 50,000 rows)",
)
async def export_user_logs(
    db: DbSession,
    actor: LogView,
    filters: Filters,
    q: Annotated[str | None, Query(max_length=200)] = None,
) -> Response:
    content = await service.export_csv(db, actor, (q or "").strip() or None, **filters.values)
    return Response(
        content="﻿" + content,
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": 'attachment; filename="user-log.csv"'},
    )


@router.get("/settings", response_model=UserLogSettingsRead, summary="Login history retention")
async def get_user_log_settings(db: DbSession, _: LogView) -> UserLogSettingsRead:
    return await service.read_settings(db)


@router.put(
    "/settings", response_model=UserLogSettingsRead, summary="Change the retention (super admin)"
)
async def put_user_log_settings(
    db: DbSession, actor: LogAdmin, body: UserLogSettingsUpdate
) -> UserLogSettingsRead:
    return await service.update_settings(db, actor, body)


@router.post(
    "/purge",
    response_model=UserLogPurgeResult,
    summary="Delete entries older than N days (super admin)",
)
async def purge_user_logs(
    db: DbSession, actor: LogAdmin, body: UserLogPurgeRequest
) -> UserLogPurgeResult:
    return await service.purge(db, actor, body.older_than_days)
