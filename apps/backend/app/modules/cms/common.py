"""Helpers shared by the CMS services: publishing rules, slugs, media references, time."""

from __future__ import annotations

import secrets
from datetime import date, datetime
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from sqlalchemy import ColumnElement, and_, false, not_, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db import utcnow
from app.core.deps import get_school_settings_row
from app.core.errors import Conflict, ValidationFailed
from app.modules.cms.models import (
    CmsEvent,
    CmsGalleryAlbum,
    CmsMedia,
    CmsMediaKind,
    CmsNews,
    CmsPage,
    CmsPublishStatus,
    CmsSystemPage,
)
from app.modules.cms.schemas import CmsContentState, CmsMediaRef, PublicCmsMedia
from app.modules.cms.validators import SLUG_MAX, slugify
from app.modules.files import service as file_service

Publishable = type[CmsPage] | type[CmsNews] | type[CmsEvent] | type[CmsGalleryAlbum]
PublishableRow = CmsPage | CmsNews | CmsEvent | CmsGalleryAlbum


# --- Time ----------------------------------------------------------------------------------------


def now() -> datetime:
    return utcnow()


async def school_today(db: AsyncSession) -> date:
    """Today's date in the school's timezone (events and banner dates are local dates)."""
    row = await get_school_settings_row(db)
    try:
        zone = ZoneInfo(row.timezone) if row and row.timezone else ZoneInfo("UTC")
    except (ZoneInfoNotFoundError, ValueError):
        zone = ZoneInfo("UTC")
    return utcnow().astimezone(zone).date()


# --- Publishing ----------------------------------------------------------------------------------


def content_state(
    status: CmsPublishStatus,
    publish_at: datetime | None,
    at: datetime,
    expires_at: datetime | None = None,
) -> CmsContentState:
    if status is CmsPublishStatus.DRAFT:
        return "draft"
    if publish_at is not None and publish_at > at:
        return "scheduled"
    if expires_at is not None and expires_at <= at:
        return "expired"
    return "published"


def live_clause(model: Publishable, at: datetime) -> ColumnElement[bool]:
    """Visible on the public site: not deleted, published, publish time reached (and, for
    news, not expired). Legacy ignored every publish flag."""
    clause = and_(
        model.deleted_at.is_(None),
        model.status == CmsPublishStatus.PUBLISHED,
        or_(model.publish_at.is_(None), model.publish_at <= at),
    )
    if model is CmsNews:
        clause = and_(clause, or_(CmsNews.expires_at.is_(None), CmsNews.expires_at > at))
    return clause


def state_clause(model: Publishable, state: CmsContentState, at: datetime) -> ColumnElement[bool]:
    """SQL filter matching :func:`content_state`."""
    if state == "draft":
        return model.status == CmsPublishStatus.DRAFT
    published = model.status == CmsPublishStatus.PUBLISHED
    if state == "scheduled":
        return and_(published, model.publish_at > at)
    not_scheduled = or_(model.publish_at.is_(None), model.publish_at <= at)
    if model is CmsNews:
        expired = and_(CmsNews.expires_at.is_not(None), CmsNews.expires_at <= at)
        if state == "expired":
            return and_(published, not_scheduled, expired)
        return and_(published, not_scheduled, not_(expired))
    if state == "expired":
        return false()
    return and_(published, not_scheduled)


def apply_publish_defaults(row: PublishableRow) -> None:
    """Publishing without a date publishes now (the date is shown as the publication date)."""
    if row.status is CmsPublishStatus.PUBLISHED and row.publish_at is None:
        row.publish_at = now()


# --- Slugs ---------------------------------------------------------------------------------------


async def _slug_taken(
    db: AsyncSession, model: Publishable, slug: str, exclude_id: int | None
) -> bool:
    stmt = select(model.id).where(model.slug == slug, model.deleted_at.is_(None))
    if exclude_id is not None:
        stmt = stmt.where(model.id != exclude_id)
    return (await db.execute(stmt.limit(1))).first() is not None


async def resolve_slug(
    db: AsyncSession,
    model: Publishable,
    *,
    requested: str | None,
    title: str,
    fallback: str,
    exclude_id: int | None = None,
) -> str:
    """An explicit slug must be free (409 ``slug_taken``); otherwise one is generated from the
    title with ``-2``, ``-3``... appended when needed."""
    if requested:
        if await _slug_taken(db, model, requested, exclude_id):
            raise Conflict(
                "This slug is already used", code="slug_taken", details={"field": "slug"}
            )
        return requested
    base = slugify(title, SLUG_MAX - 8) or f"{fallback}-{secrets.token_hex(3)}"
    candidate = base
    for n in range(2, 50):
        if not await _slug_taken(db, model, candidate, exclude_id):
            return candidate
        candidate = f"{base}-{n}"
    return f"{base}-{secrets.token_hex(3)}"


# --- Media ---------------------------------------------------------------------------------------


def media_url(media: CmsMedia) -> str:
    return file_service.public_url(media.file_id)


def media_ref(media: CmsMedia | None) -> CmsMediaRef | None:
    if media is None:
        return None
    return CmsMediaRef(id=media.id, kind=media.kind, title=media.title, url=media_url(media))


def public_media(media: CmsMedia | None) -> PublicCmsMedia | None:
    if media is None:
        return None
    return PublicCmsMedia(url=media_url(media), title=media.title)


async def require_image(db: AsyncSession, media_id: int, field: str) -> CmsMedia:
    media = await db.get(CmsMedia, media_id)
    if media is None or media.kind is not CmsMediaKind.IMAGE:
        raise ValidationFailed(
            "Choose an image from the media library",
            code="invalid_media",
            details={"field": field, "media_id": media_id},
        )
    return media


async def check_media_fields(db: AsyncSession, changes: dict[str, Any], *fields: str) -> None:
    for field in fields:
        value = changes.get(field)
        if value is not None:
            await require_image(db, value, field)


# --- Public paths --------------------------------------------------------------------------------


def page_path(page: CmsPage) -> str:
    if page.system_key is CmsSystemPage.HOME:
        return "/"
    if page.system_key is CmsSystemPage.CONTACT:
        return "/contact"
    return f"/p/{page.slug}"


def news_path(slug: str) -> str:
    return f"/news/{slug}"


def event_path(slug: str) -> str:
    return f"/events/{slug}"


def album_path(slug: str) -> str:
    return f"/gallery/{slug}"
