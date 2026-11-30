from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Depends, File, Form, Query, UploadFile, status
from fastapi.responses import Response

from app.core.deps import CurrentUser, CurrentUserDep, DbSession, require_permission
from app.core.errors import NotFound
from app.core.storage import FileKind, Storage, get_storage
from app.modules.files import repository as repo
from app.modules.files import service
from app.modules.files.schemas import FileRead, SignedUrlRead

router = APIRouter(prefix="/files", tags=["files"])

StorageDep = Annotated[Storage, Depends(get_storage)]
CanAdd = Annotated[CurrentUser, Depends(require_permission("file", "add"))]
CanDelete = Annotated[CurrentUser, Depends(require_permission("file", "delete"))]
_FILE_RESPONSE: dict[int | str, dict[str, Any]] = {
    200: {"content": {"application/octet-stream": {}}}
}


@router.post(
    "",
    response_model=FileRead,
    status_code=status.HTTP_201_CREATED,
    summary="Upload a file (validated by extension, content and size)",
)
async def upload_file(
    db: DbSession,
    actor: CanAdd,
    storage: StorageDep,
    file: Annotated[UploadFile, File()],
    category: Annotated[str, Form(max_length=50, pattern=r"^[a-z0-9_]+$")] = "general",
    kind: Annotated[FileKind, Form()] = FileKind.ANY,
) -> FileRead:
    stored = await service.save_upload(db, storage, actor, file, kind=kind, category=category)
    await db.commit()
    return FileRead.model_validate(stored)


@router.get("/{file_id}", response_model=FileRead, summary="File metadata")
async def get_file(db: DbSession, actor: CurrentUserDep, file_id: int) -> FileRead:
    return FileRead.model_validate(await service.get_accessible(db, actor, file_id))


@router.get(
    "/{file_id}/download",
    response_class=Response,
    responses=_FILE_RESPONSE,
    summary="Download a file (authenticated)",
)
async def download_file(
    db: DbSession, actor: CurrentUserDep, storage: StorageDep, file_id: int
) -> Response:
    file = await service.get_accessible(db, actor, file_id)
    return await service.file_response(storage, file)


@router.get(
    "/{file_id}/signed-url", response_model=SignedUrlRead, summary="Short-lived download URL"
)
async def get_signed_url(db: DbSession, actor: CurrentUserDep, file_id: int) -> SignedUrlRead:
    file = await service.get_accessible(db, actor, file_id)
    url, expires_at = service.signed_url(file.id)
    return SignedUrlRead(url=url, expires_at=expires_at)


@router.get(
    "/signed/{file_id}",
    response_class=Response,
    responses=_FILE_RESPONSE,
    summary="Serve a file from a signed URL (no auth header needed)",
)
async def signed_download(
    db: DbSession,
    storage: StorageDep,
    file_id: int,
    expires: Annotated[int, Query()],
    signature: Annotated[str, Query(max_length=128)],
) -> Response:
    if not service.check_signature(file_id, expires, signature):
        raise NotFound("Link expired or invalid")
    file = await repo.get(db, file_id)
    if file is None:
        raise NotFound("File not found")
    return await service.file_response(storage, file, inline=True)


@router.get(
    "/public/{file_id}",
    response_class=Response,
    responses=_FILE_RESPONSE,
    summary="Serve a public file (e.g. the school logo)",
)
async def public_download(db: DbSession, storage: StorageDep, file_id: int) -> Response:
    file = await repo.get(db, file_id)
    if file is None or not file.is_public:
        raise NotFound("File not found")
    return await service.file_response(storage, file, inline=True)


@router.delete("/{file_id}", status_code=status.HTTP_204_NO_CONTENT, summary="Delete a file")
async def delete_file(db: DbSession, actor: CanDelete, storage: StorageDep, file_id: int) -> None:
    await service.delete_file(db, storage, actor, file_id)
