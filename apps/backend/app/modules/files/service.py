"""Uploads, authorised downloads and signed URLs.

Module agents reuse :func:`save_upload` (with their own permission check) and
:func:`signed_url` / :func:`public_url` to hand out links; files are never served by path.
"""

from __future__ import annotations

import time
from datetime import UTC, datetime
from urllib.parse import quote

import structlog
from fastapi import UploadFile
from fastapi.responses import Response
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import audit
from app.core.audit import AuditActor
from app.core.config import get_settings
from app.core.db import delete_or_conflict
from app.core.deps import CurrentUser
from app.core.errors import NotFound
from app.core.security import sign_value, verify_signature
from app.core.storage import (
    FileKind,
    Storage,
    generate_storage_key,
    read_upload,
    resolve_upload_limits,
    validate_upload,
)
from app.modules.files import repository as repo
from app.modules.files.models import StoredFile

logger = structlog.get_logger(__name__)
_INLINE_TYPES = ("image/", "application/pdf")


def max_bytes_for(kind: FileKind) -> int:
    settings = get_settings()
    return settings.upload_image_max_bytes if kind is FileKind.IMAGE else settings.upload_max_bytes


async def save_upload(
    db: AsyncSession,
    storage: Storage,
    actor: AuditActor | None,
    upload: UploadFile,
    *,
    kind: FileKind = FileKind.ANY,
    category: str = "general",
    is_public: bool = False,
    allowed_extensions: set[str] | None = None,
) -> StoredFile:
    """Validate, store and record an upload. The caller commits.

    The school's File Types rules (System Settings) narrow ``kind``'s defaults; a caller's
    ``allowed_extensions`` narrows them further.
    """
    limits = await resolve_upload_limits(db, kind, get_settings())
    limit = limits.max_bytes
    extensions = set(limits.extensions)
    if allowed_extensions is not None:
        extensions &= {e.lower() for e in allowed_extensions}
    data = await read_upload(upload, limit)
    checked = validate_upload(
        upload.filename, data, kind=kind, max_bytes=limit, allowed_extensions=extensions
    )
    key = generate_storage_key(checked.extension)
    await storage.save(key, data, checked.content_type)
    record = StoredFile(
        storage_key=key,
        original_name=checked.original_name,
        content_type=checked.content_type,
        extension=checked.extension,
        size_bytes=checked.size,
        sha256=checked.sha256,
        category=category[:50],
        is_public=is_public,
        uploaded_by_id=actor.id if actor else None,
    )
    try:
        db.add(record)
        await db.flush()
    except Exception:
        await storage.delete(key)
        raise
    await audit.record(
        db,
        actor,
        "upload",
        "file",
        record.id,
        {"name": record.original_name, "category": category, "size": record.size_bytes},
    )
    return record


def can_access(actor: CurrentUser, file: StoredFile) -> bool:
    return (
        file.is_public
        or actor.is_superadmin
        or file.uploaded_by_id == actor.id
        or actor.has("file", "view")
    )


async def get_accessible(db: AsyncSession, actor: CurrentUser, file_id: int) -> StoredFile:
    file = await repo.get(db, file_id)
    if file is None or not can_access(actor, file):
        raise NotFound("File not found")
    return file


# --- URLs --------------------------------------------------------------------------------


def _api_base() -> str:
    settings = get_settings()
    return f"{settings.app_base_url.rstrip('/')}{settings.api_v1_prefix}"


def public_url(file_id: int) -> str:
    return f"{_api_base()}/files/public/{file_id}"


def signed_url(file_id: int, expires_in: int | None = None) -> tuple[str, datetime]:
    lifetime = expires_in or get_settings().signed_url_expire_seconds
    expires = int(time.time()) + lifetime
    signature = sign_value(f"file:{file_id}:{expires}")
    url = f"{_api_base()}/files/signed/{file_id}?expires={expires}&signature={signature}"
    return url, datetime.fromtimestamp(expires, tz=UTC)


def check_signature(file_id: int, expires: int, signature: str) -> bool:
    if expires < int(time.time()):
        return False
    return verify_signature(f"file:{file_id}:{expires}", signature)


# --- Serving -----------------------------------------------------------------------------


async def file_response(storage: Storage, file: StoredFile, *, inline: bool = False) -> Response:
    try:
        content = await storage.read(file.storage_key)
    except FileNotFoundError as exc:
        logger.error("file_missing_in_storage", file_id=file.id)
        raise NotFound("File content is missing") from exc
    disposition = (
        "inline" if inline and file.content_type.startswith(_INLINE_TYPES) else "attachment"
    )
    filename = quote(file.original_name)
    return Response(
        content=content,
        media_type=file.content_type,
        headers={
            "Content-Disposition": f"{disposition}; filename*=UTF-8''{filename}",
            "Cache-Control": "private, max-age=300",
            "Content-Security-Policy": "default-src 'none'; sandbox",
            "X-Content-Type-Options": "nosniff",
        },
    )


async def delete_file(db: AsyncSession, storage: Storage, actor: CurrentUser, file_id: int) -> None:
    file = await repo.get(db, file_id)
    if file is None:
        raise NotFound("File not found")
    key, name = file.storage_key, file.original_name
    await delete_or_conflict(db, file, "This file is in use and cannot be deleted")
    await audit.record(db, actor, "delete", "file", file_id, {"name": name})
    await db.commit()
    await storage.delete(key)
