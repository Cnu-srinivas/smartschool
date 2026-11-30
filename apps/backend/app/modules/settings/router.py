from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, File, UploadFile

from app.core.deps import CurrentUser, DbSession, require_permission
from app.core.storage import Storage, get_storage
from app.modules.settings import service
from app.modules.settings.schemas import (
    ModuleSettingsRead,
    ModuleSettingsUpdate,
    PublicSettingsRead,
    SchoolSettingsRead,
    SchoolSettingsUpdate,
)

router = APIRouter(prefix="/settings", tags=["settings"])

CanView = Annotated[CurrentUser, Depends(require_permission("general_setting", "view"))]
CanEdit = Annotated[CurrentUser, Depends(require_permission("general_setting", "edit"))]
CanViewModules = Annotated[CurrentUser, Depends(require_permission("module_setting", "view"))]
CanEditModules = Annotated[CurrentUser, Depends(require_permission("module_setting", "edit"))]


@router.get("/public", response_model=PublicSettingsRead, summary="Public school branding")
async def public_settings(db: DbSession) -> PublicSettingsRead:
    return await service.read_public(db)


@router.get("", response_model=SchoolSettingsRead, summary="Get school settings")
async def get_settings(db: DbSession, _: CanView) -> SchoolSettingsRead:
    return await service.read_settings(db)


@router.put("", response_model=SchoolSettingsRead, summary="Update school settings")
async def update_settings(
    db: DbSession, actor: CanEdit, body: SchoolSettingsUpdate
) -> SchoolSettingsRead:
    return await service.update_settings(db, actor, body)


@router.get(
    "/modules",
    response_model=ModuleSettingsRead,
    summary="Module toggles and portal features",
)
async def get_modules(db: DbSession, _: CanViewModules) -> ModuleSettingsRead:
    return await service.read_modules(db)


@router.put(
    "/modules",
    response_model=SchoolSettingsRead,
    summary="Enable/disable modules and portal features",
)
async def update_modules(
    db: DbSession, actor: CanEditModules, body: ModuleSettingsUpdate
) -> SchoolSettingsRead:
    return await service.update_modules(db, actor, body)


@router.post("/logo", response_model=SchoolSettingsRead, summary="Upload the school logo")
async def upload_logo(
    db: DbSession,
    actor: CanEdit,
    storage: Annotated[Storage, Depends(get_storage)],
    file: Annotated[UploadFile, File(description="PNG, JPG, GIF or WEBP image")],
) -> SchoolSettingsRead:
    return await service.upload_logo(db, storage, actor, file)
