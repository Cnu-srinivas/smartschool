"""Backup endpoints: super admin only (and the ``backup`` / ``restore`` permission). There is
deliberately no restore endpoint; see ``restore.py``."""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from typing import Annotated, Any

from fastapi import APIRouter, Depends
from fastapi import status as http_status
from fastapi.responses import Response

from app.core.deps import CurrentUser, DbSession, require_permission
from app.core.errors import PermissionDenied
from app.core.pagination import Page, PageParams, page_params
from app.core.storage import Storage, get_storage
from app.modules.backups import service
from app.modules.backups.models import BackupStatus
from app.modules.backups.schemas import (
    BackupRead,
    BackupSettingsRead,
    BackupSettingsUpdate,
    RestoreCommand,
)
from app.workers.queue import JobQueue, get_queue

router = APIRouter(prefix="/backups", tags=["backups"])
Params = Annotated[PageParams, Depends(page_params)]
StorageDep = Annotated[Storage, Depends(get_storage)]
QueueDep = Annotated[JobQueue, Depends(get_queue)]


def _superadmin_with(resource: str, action: str) -> Callable[..., Awaitable[CurrentUser]]:
    """The catalog permission *and* a super admin account (backups hold every password hash
    and all personal data; fix P28)."""
    permission = require_permission(resource, action)

    async def dependency(current: CurrentUser = Depends(permission)) -> CurrentUser:
        if not current.is_superadmin:
            raise PermissionDenied("Only a super admin can manage backups")
        return current

    dependency.__name__ = f"require_superadmin_{resource}_{action}"
    return dependency


BackupView = Annotated[CurrentUser, Depends(_superadmin_with("backup", "view"))]
BackupAdd = Annotated[CurrentUser, Depends(_superadmin_with("backup", "add"))]
BackupDelete = Annotated[CurrentUser, Depends(_superadmin_with("backup", "delete"))]
RestoreView = Annotated[CurrentUser, Depends(_superadmin_with("restore", "view"))]
_BINARY: dict[int | str, dict[str, Any]] = {200: {"content": {"application/octet-stream": {}}}}


@router.get("/settings", response_model=BackupSettingsRead, summary="Backup retention/schedule")
async def get_backup_settings(db: DbSession, _: BackupView) -> BackupSettingsRead:
    return await service.read_settings(db)


@router.put("/settings", response_model=BackupSettingsRead, summary="Change retention/schedule")
async def put_backup_settings(
    db: DbSession, actor: BackupAdd, body: BackupSettingsUpdate
) -> BackupSettingsRead:
    return await service.update_settings(db, actor, body)


@router.get("", response_model=Page[BackupRead], summary="Backups")
async def list_backups(
    db: DbSession, _: BackupView, params: Params, status: BackupStatus | None = None
) -> Page[BackupRead]:
    return await service.list_backups(db, params, status=status)


@router.post(
    "",
    response_model=BackupRead,
    status_code=http_status.HTTP_202_ACCEPTED,
    summary="Start a backup (pg_dump runs in the worker)",
)
async def create_backup(
    db: DbSession, storage: StorageDep, queue: QueueDep, actor: BackupAdd
) -> BackupRead:
    return await service.create_backup(db, storage, queue, actor)


@router.get(
    "/{backup_id}/download",
    response_class=Response,
    responses=_BINARY,
    summary="Download a backup archive (pg_dump custom format)",
)
async def download_backup(
    db: DbSession, storage: StorageDep, actor: BackupView, backup_id: int
) -> Response:
    return await service.download(db, storage, actor, backup_id)


@router.get(
    "/{backup_id}/restore-command",
    response_model=RestoreCommand,
    summary="How to restore this backup (CLI only)",
)
async def restore_command(db: DbSession, _: RestoreView, backup_id: int) -> RestoreCommand:
    return await service.read_restore_command(db, backup_id)


@router.delete(
    "/{backup_id}", status_code=http_status.HTTP_204_NO_CONTENT, summary="Delete a backup"
)
async def delete_backup(
    db: DbSession, storage: StorageDep, actor: BackupDelete, backup_id: int
) -> None:
    await service.delete_backup(db, storage, actor, backup_id)
