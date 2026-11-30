"""Front CMS test helpers."""

from __future__ import annotations

import hashlib
from datetime import date, datetime, timedelta
from typing import Any

import httpx
import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db import utcnow
from app.modules.cms.models import (
    CmsBanner,
    CmsEvent,
    CmsGalleryAlbum,
    CmsGalleryImage,
    CmsMedia,
    CmsMediaKind,
    CmsNews,
    CmsPage,
    CmsPublishStatus,
)
from app.modules.cms.site_service import settings_row
from app.modules.files.models import StoredFile
from tests.factories import next_id

API = "/api/v1"
PNG = (
    b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01\x08\x06\x00\x00\x00\x1f"
    b"\x15\xc4\x89\x00\x00\x00\rIDATx\x9cc\xf8\x0f\x00\x00\x01\x01\x00\x05\x18\xd8N\x00\x00\x00"
    b"\x00IEND\xaeB`\x82"
)


def error_code(response: httpx.Response) -> str:
    return str(response.json()["error"]["code"])


async def audit_actions(
    client: httpx.AsyncClient, headers: dict[str, str], entity: str, entity_id: Any
) -> list[str]:
    res = await client.get(
        f"{API}/audit-logs",
        headers=headers,
        params={"entity_type": entity, "entity_id": str(entity_id)},
    )
    assert res.status_code == 200, res.text
    return [row["action"] for row in res.json()["items"]]


def past(days: int = 1) -> datetime:
    return utcnow() - timedelta(days=days)


def future(days: int = 1) -> datetime:
    return utcnow() + timedelta(days=days)


class CmsFactory:
    """Builds CMS rows directly (no storage I/O)."""

    def __init__(self, db: AsyncSession) -> None:
        self.db = db

    async def media(self, *, kind: CmsMediaKind = CmsMediaKind.IMAGE, title: str | None = None):
        n = next_id()
        is_image = kind is CmsMediaKind.IMAGE
        file = StoredFile(
            storage_key=f"test/cms-{n}.{'png' if is_image else 'pdf'}",
            original_name=f"file-{n}.{'png' if is_image else 'pdf'}",
            content_type="image/png" if is_image else "application/pdf",
            extension="png" if is_image else "pdf",
            size_bytes=len(PNG),
            sha256=hashlib.sha256(f"{n}".encode()).hexdigest(),
            category="cms_media",
            is_public=True,
        )
        self.db.add(file)
        await self.db.flush()
        media = CmsMedia(file_id=file.id, kind=kind, title=title or f"Media {n}")
        self.db.add(media)
        await self.db.flush()
        await self.db.refresh(media)
        return media

    async def enable_site(self, **fields: Any) -> None:
        row = await settings_row(self.db)
        row.is_enabled = True
        for key, value in fields.items():
            setattr(row, key, value)
        await self.db.flush()

    async def page(self, **fields: Any) -> CmsPage:
        n = next_id()
        values: dict[str, Any] = {
            "title": f"Page {n}",
            "slug": f"page-{n}",
            "body_html": "<p>Body</p>",
            "status": CmsPublishStatus.PUBLISHED,
            "publish_at": past(),
        }
        values.update(fields)
        page = CmsPage(**values)
        self.db.add(page)
        await self.db.flush()
        return page

    async def news(self, **fields: Any) -> CmsNews:
        n = next_id()
        values: dict[str, Any] = {
            "title": f"News {n}",
            "slug": f"news-{n}",
            "body_html": "<p>News body</p>",
            "status": CmsPublishStatus.PUBLISHED,
            "publish_at": past(),
        }
        values.update(fields)
        row = CmsNews(**values)
        self.db.add(row)
        await self.db.flush()
        return row

    async def event(self, start: date, end: date | None = None, **fields: Any) -> CmsEvent:
        n = next_id()
        values: dict[str, Any] = {
            "title": f"Event {n}",
            "slug": f"event-{n}",
            "start_date": start,
            "end_date": end or start,
            "status": CmsPublishStatus.PUBLISHED,
            "publish_at": past(),
        }
        values.update(fields)
        row = CmsEvent(**values)
        self.db.add(row)
        await self.db.flush()
        return row

    async def album(self, images: int = 1, **fields: Any) -> CmsGalleryAlbum:
        n = next_id()
        values: dict[str, Any] = {
            "title": f"Album {n}",
            "slug": f"album-{n}",
            "status": CmsPublishStatus.PUBLISHED,
            "publish_at": past(),
        }
        values.update(fields)
        album = CmsGalleryAlbum(**values)
        self.db.add(album)
        await self.db.flush()
        for i in range(images):
            media = await self.media()
            self.db.add(CmsGalleryImage(album_id=album.id, media_id=media.id, sort_order=i))
        await self.db.flush()
        return album

    async def banner(self, **fields: Any) -> CmsBanner:
        if "media_id" not in fields:
            fields["media_id"] = (await self.media()).id
        banner = CmsBanner(**fields)
        self.db.add(banner)
        await self.db.flush()
        return banner


@pytest.fixture
def cms(db: AsyncSession) -> CmsFactory:
    return CmsFactory(db)
