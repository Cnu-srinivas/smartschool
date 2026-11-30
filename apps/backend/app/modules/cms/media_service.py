"""Media library: uploads (through the files service), listing, usage check and delete.

Fixes legacy S2/B9: uploads are validated *before* anything is stored (extension, sniffed
content and size; SVG/HTML/scripts never accepted), stored under random names and served
through ``/files/public/{id}``; deleting removes the stored bytes, and an item that is still
used by a page, post, album, banner or the settings is refused (409 ``in_use``).
"""

from __future__ import annotations

from typing import Any

from fastapi import UploadFile
from sqlalchemy import ColumnElement, Select, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import InstrumentedAttribute

from app.core import audit
from app.core.db import delete_or_conflict
from app.core.deps import CurrentUser
from app.core.errors import Conflict, NotFound
from app.core.pagination import Page, PageParams, apply_sort, like_pattern, paginate
from app.core.storage import FileKind, Storage
from app.modules.cms.common import media_url
from app.modules.cms.models import (
    CmsBanner,
    CmsEvent,
    CmsGalleryAlbum,
    CmsGalleryImage,
    CmsMedia,
    CmsMediaKind,
    CmsNews,
    CmsPage,
    CmsSettings,
)
from app.modules.cms.schemas import CmsMediaRead, CmsMediaUpdate, CmsMediaUsage, CmsMediaUsageList
from app.modules.files import service as file_service
from app.modules.files.models import StoredFile

MEDIA_SORT = {
    "created_at": CmsMedia.created_at,
    "title": CmsMedia.title,
    "original_name": StoredFile.original_name,
    "size_bytes": StoredFile.size_bytes,
}
_FILE_KINDS = {CmsMediaKind.IMAGE: FileKind.IMAGE, CmsMediaKind.DOCUMENT: FileKind.DOCUMENT}


def media_read(media: CmsMedia) -> CmsMediaRead:
    return CmsMediaRead(
        id=media.id,
        file_id=media.file_id,
        kind=media.kind,
        title=media.title,
        url=media_url(media),
        original_name=media.file.original_name,
        content_type=media.file.content_type,
        size_bytes=media.file.size_bytes,
        created_at=media.created_at,
        updated_at=media.updated_at,
    )


async def _get(db: AsyncSession, media_id: int) -> CmsMedia:
    media = await db.get(CmsMedia, media_id)
    if media is None:
        raise NotFound("Media item not found")
    return media


async def list_media(
    db: AsyncSession, params: PageParams, kind: CmsMediaKind | None
) -> Page[CmsMediaRead]:
    stmt: Select[Any] = select(CmsMedia).join(StoredFile, StoredFile.id == CmsMedia.file_id)
    if kind is not None:
        stmt = stmt.where(CmsMedia.kind == kind)
    if params.search:
        pattern = like_pattern(params.search)
        stmt = stmt.where(
            or_(
                CmsMedia.title.ilike(pattern, escape="\\"),
                StoredFile.original_name.ilike(pattern, escape="\\"),
            )
        )
    stmt = apply_sort(stmt, params.sort, MEDIA_SORT, [CmsMedia.created_at.desc(), CmsMedia.id])
    rows, total = await paginate(db, stmt, params)
    return Page[CmsMediaRead](
        items=[media_read(m) for m in rows], total=total, page=params.page, size=params.size
    )


async def get_media(db: AsyncSession, media_id: int) -> CmsMediaRead:
    return media_read(await _get(db, media_id))


async def upload_media(
    db: AsyncSession,
    storage: Storage,
    actor: CurrentUser,
    upload: UploadFile,
    kind: CmsMediaKind,
    title: str | None,
) -> CmsMediaRead:
    stored = await file_service.save_upload(
        db, storage, actor, upload, kind=_FILE_KINDS[kind], category="cms_media", is_public=True
    )
    media = CmsMedia(file_id=stored.id, kind=kind, title=(title or "").strip()[:200] or None)
    db.add(media)
    await db.flush()
    await audit.record(
        db,
        actor,
        "upload",
        "cms_media",
        media.id,
        {"name": stored.original_name, "kind": kind, "file_id": stored.id},
    )
    await db.commit()
    await db.refresh(media)
    return media_read(media)


async def update_media(
    db: AsyncSession, actor: CurrentUser, media_id: int, data: CmsMediaUpdate
) -> CmsMediaRead:
    media = await _get(db, media_id)
    before = media.title
    media.title = data.title
    await audit.record(
        db, actor, "update", "cms_media", media.id, {"title": {"from": before, "to": media.title}}
    )
    await db.commit()
    await db.refresh(media)
    return media_read(media)


def _in_body(column: InstrumentedAttribute[str], file_id: int) -> ColumnElement[bool]:
    """Pasted links/images pointing at the file (``.../files/public/<id>``)."""
    return or_(
        column.like(f'%/files/public/{file_id}"%'),
        column.like(f"%/files/public/{file_id}'%"),
    )


async def media_usages(db: AsyncSession, media: CmsMedia) -> list[CmsMediaUsage]:
    usages: list[CmsMediaUsage] = []
    pages = select(CmsPage.id, CmsPage.title).where(
        CmsPage.deleted_at.is_(None),
        or_(CmsPage.featured_media_id == media.id, _in_body(CmsPage.body_html, media.file_id)),
    )
    usages += [CmsMediaUsage(entity="page", id=i, title=t) for i, t in await db.execute(pages)]
    news = select(CmsNews.id, CmsNews.title).where(
        CmsNews.deleted_at.is_(None),
        or_(CmsNews.image_media_id == media.id, _in_body(CmsNews.body_html, media.file_id)),
    )
    usages += [CmsMediaUsage(entity="news", id=i, title=t) for i, t in await db.execute(news)]
    events = select(CmsEvent.id, CmsEvent.title).where(
        CmsEvent.deleted_at.is_(None),
        or_(CmsEvent.image_media_id == media.id, _in_body(CmsEvent.body_html, media.file_id)),
    )
    usages += [CmsMediaUsage(entity="event", id=i, title=t) for i, t in await db.execute(events)]
    covers = select(CmsGalleryAlbum.id, CmsGalleryAlbum.title).where(
        CmsGalleryAlbum.deleted_at.is_(None), CmsGalleryAlbum.cover_media_id == media.id
    )
    usages += [CmsMediaUsage(entity="album", id=i, title=t) for i, t in await db.execute(covers)]
    in_albums = (
        select(CmsGalleryAlbum.id, CmsGalleryAlbum.title)
        .join(CmsGalleryImage, CmsGalleryImage.album_id == CmsGalleryAlbum.id)
        .where(CmsGalleryAlbum.deleted_at.is_(None), CmsGalleryImage.media_id == media.id)
    )
    usages += [
        CmsMediaUsage(entity="album_image", id=i, title=t) for i, t in await db.execute(in_albums)
    ]
    banners = select(CmsBanner.id, CmsBanner.title).where(CmsBanner.media_id == media.id)
    usages += [
        CmsMediaUsage(entity="banner", id=i, title=t or f"#{i}")
        for i, t in await db.execute(banners)
    ]
    settings = select(CmsSettings.id).where(CmsSettings.favicon_media_id == media.id)
    usages += [
        CmsMediaUsage(entity="settings", id=i, title="Favicon")
        for i in (await db.execute(settings)).scalars()
    ]
    return usages


async def get_usage(db: AsyncSession, media_id: int) -> CmsMediaUsageList:
    media = await _get(db, media_id)
    return CmsMediaUsageList(media_id=media.id, usages=await media_usages(db, media))


async def _release_deleted_references(db: AsyncSession, media_id: int) -> None:
    """Soft-deleted content still holds its FK; clear it so the media can go."""
    for model, column in (
        (CmsPage, CmsPage.featured_media_id),
        (CmsNews, CmsNews.image_media_id),
        (CmsEvent, CmsEvent.image_media_id),
        (CmsGalleryAlbum, CmsGalleryAlbum.cover_media_id),
    ):
        await db.execute(
            update(model)
            .where(column == media_id, model.deleted_at.is_not(None))
            .values({column.key: None})
            .execution_options(synchronize_session=False)
        )


async def delete_media(
    db: AsyncSession, storage: Storage, actor: CurrentUser, media_id: int
) -> None:
    media = await _get(db, media_id)
    usages = await media_usages(db, media)
    if usages:
        raise Conflict(
            "This media item is still in use",
            code="in_use",
            details={"usages": [u.model_dump() for u in usages]},
        )
    await _release_deleted_references(db, media.id)
    file_id, title = media.file_id, media.title
    await delete_or_conflict(db, media, "This media item is still in use")
    await audit.record(db, actor, "delete", "cms_media", media_id, {"title": title})
    # Deletes the files row and the stored bytes, audits, and commits.
    await file_service.delete_file(db, storage, actor, file_id)
