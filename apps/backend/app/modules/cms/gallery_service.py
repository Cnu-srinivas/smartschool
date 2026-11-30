"""Gallery albums with their images, and the home-page banners (slider)."""

from __future__ import annotations

from collections.abc import Iterable
from datetime import date
from typing import Any

from sqlalchemy import delete, func, or_, select
from sqlalchemy.dialects.postgresql import distinct_on
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import audit
from app.core.deps import CurrentUser
from app.core.errors import NotFound, ValidationFailed
from app.core.pagination import Page, PageParams, apply_sort, like_pattern, paginate
from app.modules.cms.common import (
    album_path,
    apply_publish_defaults,
    check_media_fields,
    content_state,
    media_ref,
    now,
    require_image,
    resolve_slug,
    school_today,
    state_clause,
)
from app.modules.cms.models import CmsBanner, CmsGalleryAlbum, CmsGalleryImage, CmsMedia
from app.modules.cms.schemas import (
    CmsAlbumCreate,
    CmsAlbumImageRead,
    CmsAlbumImagesAdd,
    CmsAlbumImageUpdate,
    CmsAlbumListItem,
    CmsAlbumRead,
    CmsAlbumUpdate,
    CmsBannerCreate,
    CmsBannerRead,
    CmsBannerState,
    CmsBannerUpdate,
    CmsContentState,
    CmsIdOrder,
)

ALBUM_FIELDS = ("title", "slug", "description", "cover_media_id", "status", "publish_at")
ALBUM_SORT = {
    "title": CmsGalleryAlbum.title,
    "publish_at": CmsGalleryAlbum.publish_at,
    "created_at": CmsGalleryAlbum.created_at,
    "updated_at": CmsGalleryAlbum.updated_at,
}
BANNER_FIELDS = (
    "title", "caption", "media_id", "link_url", "link_label", "is_active", "starts_on", "ends_on",
)  # fmt: skip


# --- Album helpers -------------------------------------------------------------------------------


async def image_counts(db: AsyncSession, album_ids: Iterable[int]) -> dict[int, int]:
    ids = list(album_ids)
    if not ids:
        return {}
    stmt = (
        select(CmsGalleryImage.album_id, func.count())
        .where(CmsGalleryImage.album_id.in_(ids))
        .group_by(CmsGalleryImage.album_id)
    )
    return {album_id: int(count) for album_id, count in (await db.execute(stmt)).all()}


async def first_images(db: AsyncSession, album_ids: Iterable[int]) -> dict[int, CmsMedia]:
    """The first image of each album (used as the cover when none is chosen)."""
    ids = list(album_ids)
    if not ids:
        return {}
    stmt = (
        select(CmsGalleryImage)
        .where(CmsGalleryImage.album_id.in_(ids))
        .ext(distinct_on(CmsGalleryImage.album_id))
        .order_by(CmsGalleryImage.album_id, CmsGalleryImage.sort_order, CmsGalleryImage.id)
    )
    return {img.album_id: img.media for img in (await db.execute(stmt)).scalars()}


async def album_images(db: AsyncSession, album_id: int) -> list[CmsGalleryImage]:
    stmt = (
        select(CmsGalleryImage)
        .where(CmsGalleryImage.album_id == album_id)
        .order_by(CmsGalleryImage.sort_order, CmsGalleryImage.id)
    )
    return list((await db.execute(stmt)).scalars())


def _album_item(album: CmsGalleryAlbum, count: int, first: CmsMedia | None) -> CmsAlbumListItem:
    return CmsAlbumListItem(
        id=album.id,
        title=album.title,
        slug=album.slug,
        description=album.description,
        status=album.status,
        state=content_state(album.status, album.publish_at, now()),
        publish_at=album.publish_at,
        cover=media_ref(album.cover or first),
        image_count=count,
        public_path=album_path(album.slug),
        created_at=album.created_at,
        updated_at=album.updated_at,
    )


async def _album_read(db: AsyncSession, album: CmsGalleryAlbum) -> CmsAlbumRead:
    images = await album_images(db, album.id)
    item = _album_item(album, len(images), images[0].media if images else None)
    return CmsAlbumRead(
        **item.model_dump(),
        cover_media_id=album.cover_media_id,
        images=[
            CmsAlbumImageRead(
                id=img.id,
                media_id=img.media_id,
                media=media_ref(img.media),  # type: ignore[arg-type]
                caption=img.caption,
                sort_order=img.sort_order,
            )
            for img in images
        ],
    )


async def _get_album(db: AsyncSession, album_id: int) -> CmsGalleryAlbum:
    album = await db.get(CmsGalleryAlbum, album_id)
    if album is None or album.deleted_at is not None:
        raise NotFound("Album not found")
    return album


# --- Albums --------------------------------------------------------------------------------------


async def list_albums(
    db: AsyncSession, params: PageParams, state: CmsContentState | None
) -> Page[CmsAlbumListItem]:
    stmt = select(CmsGalleryAlbum).where(CmsGalleryAlbum.deleted_at.is_(None))
    if state is not None:
        stmt = stmt.where(state_clause(CmsGalleryAlbum, state, now()))
    if params.search:
        pattern = like_pattern(params.search)
        stmt = stmt.where(
            or_(
                CmsGalleryAlbum.title.ilike(pattern, escape="\\"),
                CmsGalleryAlbum.slug.ilike(pattern, escape="\\"),
            )
        )
    stmt = apply_sort(
        stmt,
        params.sort,
        ALBUM_SORT,
        [CmsGalleryAlbum.publish_at.desc().nulls_first(), CmsGalleryAlbum.id.desc()],
    )
    rows, total = await paginate(db, stmt, params)
    ids = [a.id for a in rows]
    counts, firsts = await image_counts(db, ids), await first_images(db, ids)
    return Page[CmsAlbumListItem](
        items=[_album_item(a, counts.get(a.id, 0), firsts.get(a.id)) for a in rows],
        total=total,
        page=params.page,
        size=params.size,
    )


async def get_album(db: AsyncSession, album_id: int) -> CmsAlbumRead:
    return await _album_read(db, await _get_album(db, album_id))


async def create_album(db: AsyncSession, actor: CurrentUser, data: CmsAlbumCreate) -> CmsAlbumRead:
    await check_media_fields(db, data.model_dump(), "cover_media_id")
    slug = await resolve_slug(
        db, CmsGalleryAlbum, requested=data.slug, title=data.title, fallback="album"
    )
    album = CmsGalleryAlbum(**{**data.model_dump(), "slug": slug})
    apply_publish_defaults(album)
    db.add(album)
    await db.flush()
    await audit.record(db, actor, "create", "cms_gallery_album", album.id, {"title": album.title})
    await db.commit()
    await db.refresh(album)
    return await _album_read(db, album)


async def update_album(
    db: AsyncSession, actor: CurrentUser, album_id: int, data: CmsAlbumUpdate
) -> CmsAlbumRead:
    album = await _get_album(db, album_id)
    changes = data.model_dump(exclude_unset=True)
    for required in ("title", "slug", "status"):
        if required in changes and changes[required] is None:
            changes.pop(required)
    await check_media_fields(db, changes, "cover_media_id")
    if "slug" in changes:
        changes["slug"] = await resolve_slug(
            db,
            CmsGalleryAlbum,
            requested=changes["slug"],
            title=album.title,
            fallback="album",
            exclude_id=album.id,
        )
    before = audit.snapshot(album, ALBUM_FIELDS)
    for field, value in changes.items():
        setattr(album, field, value)
    apply_publish_defaults(album)
    await audit.record(
        db,
        actor,
        "update",
        "cms_gallery_album",
        album.id,
        audit.diff(before, audit.snapshot(album, ALBUM_FIELDS)),
    )
    await db.commit()
    await db.refresh(album)
    return await _album_read(db, album)


async def delete_album(db: AsyncSession, actor: CurrentUser, album_id: int) -> None:
    """Soft-deletes the album and removes its image links (the media stay in the library)."""
    album = await _get_album(db, album_id)
    result = await db.execute(delete(CmsGalleryImage).where(CmsGalleryImage.album_id == album.id))
    album.soft_delete()
    await audit.record(
        db,
        actor,
        "delete",
        "cms_gallery_album",
        album.id,
        {"title": album.title, "images_removed": getattr(result, "rowcount", 0)},
    )
    await db.commit()


async def add_album_images(
    db: AsyncSession, actor: CurrentUser, album_id: int, data: CmsAlbumImagesAdd
) -> CmsAlbumRead:
    album = await _get_album(db, album_id)
    wanted = list(dict.fromkeys(data.media_ids))
    for media_id in wanted:
        await require_image(db, media_id, "media_ids")
    existing = {img.media_id for img in await album_images(db, album.id)}
    max_order = await db.scalar(
        select(func.max(CmsGalleryImage.sort_order)).where(CmsGalleryImage.album_id == album.id)
    )
    order = -1 if max_order is None else int(max_order)
    added: list[int] = []
    for media_id in wanted:
        if media_id in existing:
            continue
        order += 1
        db.add(CmsGalleryImage(album_id=album.id, media_id=media_id, sort_order=order))
        added.append(media_id)
    await db.flush()
    await audit.record(db, actor, "add_images", "cms_gallery_album", album.id, {"media_ids": added})
    await db.commit()
    return await _album_read(db, album)


async def _get_album_image(db: AsyncSession, album_id: int, image_id: int) -> CmsGalleryImage:
    await _get_album(db, album_id)
    image = await db.get(CmsGalleryImage, image_id)
    if image is None or image.album_id != album_id:
        raise NotFound("Image not found in this album")
    return image


async def update_album_image(
    db: AsyncSession, actor: CurrentUser, album_id: int, image_id: int, data: CmsAlbumImageUpdate
) -> CmsAlbumRead:
    image = await _get_album_image(db, album_id, image_id)
    before = image.caption
    image.caption = data.caption
    await audit.record(
        db,
        actor,
        "update_image",
        "cms_gallery_album",
        album_id,
        {"image_id": image.id, "caption": {"from": before, "to": image.caption}},
    )
    await db.commit()
    return await get_album(db, album_id)


async def remove_album_image(
    db: AsyncSession, actor: CurrentUser, album_id: int, image_id: int
) -> CmsAlbumRead:
    image = await _get_album_image(db, album_id, image_id)
    media_id = image.media_id
    await db.delete(image)
    await audit.record(
        db, actor, "remove_image", "cms_gallery_album", album_id, {"media_id": media_id}
    )
    await db.commit()
    return await get_album(db, album_id)


def _check_complete_order(ids: list[int], current: set[int], what: str) -> None:
    if len(ids) != len(set(ids)) or set(ids) != current:
        raise ValidationFailed(
            f"Send every {what} exactly once",
            code="invalid_order",
            details={"expected": sorted(current)},
        )


async def reorder_album_images(
    db: AsyncSession, actor: CurrentUser, album_id: int, data: CmsIdOrder
) -> CmsAlbumRead:
    album = await _get_album(db, album_id)
    images = {img.id: img for img in await album_images(db, album.id)}
    _check_complete_order(data.ids, set(images), "image of the album")
    for position, image_id in enumerate(data.ids):
        images[image_id].sort_order = position
    await audit.record(
        db, actor, "reorder_images", "cms_gallery_album", album.id, {"ids": data.ids}
    )
    await db.commit()
    return await _album_read(db, album)


# --- Banners -------------------------------------------------------------------------------------


def banner_state(banner: CmsBanner, today: date) -> CmsBannerState:
    if not banner.is_active:
        return "inactive"
    if banner.starts_on is not None and banner.starts_on > today:
        return "scheduled"
    if banner.ends_on is not None and banner.ends_on < today:
        return "ended"
    return "active"


def banner_read(banner: CmsBanner, today: date) -> CmsBannerRead:
    return CmsBannerRead(
        id=banner.id,
        title=banner.title,
        caption=banner.caption,
        media_id=banner.media_id,
        media=media_ref(banner.media),  # type: ignore[arg-type]
        link_url=banner.link_url,
        link_label=banner.link_label,
        sort_order=banner.sort_order,
        is_active=banner.is_active,
        starts_on=banner.starts_on,
        ends_on=banner.ends_on,
        state=banner_state(banner, today),
        created_at=banner.created_at,
        updated_at=banner.updated_at,
    )


async def _get_banner(db: AsyncSession, banner_id: int) -> CmsBanner:
    banner = await db.get(CmsBanner, banner_id)
    if banner is None:
        raise NotFound("Banner not found")
    return banner


async def list_banners(
    db: AsyncSession, params: PageParams, is_active: bool | None
) -> Page[CmsBannerRead]:
    stmt = select(CmsBanner)
    if is_active is not None:
        stmt = stmt.where(CmsBanner.is_active.is_(is_active))
    if params.search:
        pattern = like_pattern(params.search)
        stmt = stmt.where(
            or_(
                CmsBanner.title.ilike(pattern, escape="\\"),
                CmsBanner.caption.ilike(pattern, escape="\\"),
            )
        )
    stmt = stmt.order_by(CmsBanner.sort_order, CmsBanner.id)
    rows, total = await paginate(db, stmt, params)
    today = await school_today(db)
    return Page[CmsBannerRead](
        items=[banner_read(b, today) for b in rows], total=total, page=params.page, size=params.size
    )


def _check_banner_dates(starts_on: date | None, ends_on: date | None) -> None:
    if starts_on and ends_on and ends_on < starts_on:
        raise ValidationFailed(
            "The end date cannot be before the start date",
            code="invalid_date_range",
            details={"field": "ends_on"},
        )


async def create_banner(
    db: AsyncSession, actor: CurrentUser, data: CmsBannerCreate
) -> CmsBannerRead:
    await require_image(db, data.media_id, "media_id")
    max_order = await db.scalar(select(func.max(CmsBanner.sort_order)))
    banner = CmsBanner(**data.model_dump(), sort_order=0 if max_order is None else max_order + 1)
    db.add(banner)
    await db.flush()
    await audit.record(
        db, actor, "create", "cms_banner", banner.id, audit.snapshot(banner, BANNER_FIELDS)
    )
    await db.commit()
    await db.refresh(banner)
    return banner_read(banner, await school_today(db))


async def update_banner(
    db: AsyncSession, actor: CurrentUser, banner_id: int, data: CmsBannerUpdate
) -> CmsBannerRead:
    banner = await _get_banner(db, banner_id)
    changes: dict[str, Any] = data.model_dump(exclude_unset=True)
    for required in ("media_id", "is_active"):
        if required in changes and changes[required] is None:
            changes.pop(required)
    if "media_id" in changes:
        await require_image(db, changes["media_id"], "media_id")
    _check_banner_dates(
        changes.get("starts_on", banner.starts_on), changes.get("ends_on", banner.ends_on)
    )
    before = audit.snapshot(banner, BANNER_FIELDS)
    for field, value in changes.items():
        setattr(banner, field, value)
    await audit.record(
        db,
        actor,
        "update",
        "cms_banner",
        banner.id,
        audit.diff(before, audit.snapshot(banner, BANNER_FIELDS)),
    )
    await db.commit()
    await db.refresh(banner)
    return banner_read(banner, await school_today(db))


async def delete_banner(db: AsyncSession, actor: CurrentUser, banner_id: int) -> None:
    banner = await _get_banner(db, banner_id)
    snapshot = {"title": banner.title, "media_id": banner.media_id}
    await db.delete(banner)
    await audit.record(db, actor, "delete", "cms_banner", banner_id, snapshot)
    await db.commit()


async def reorder_banners(
    db: AsyncSession, actor: CurrentUser, data: CmsIdOrder
) -> Page[CmsBannerRead]:
    stmt = select(CmsBanner)
    banners = {b.id: b for b in (await db.execute(stmt)).scalars()}
    _check_complete_order(data.ids, set(banners), "banner")
    for position, banner_id in enumerate(data.ids):
        banners[banner_id].sort_order = position
    await audit.record(db, actor, "reorder", "cms_banner", None, {"ids": data.ids})
    await db.commit()
    today = await school_today(db)
    items = [banner_read(banners[i], today) for i in data.ids]
    return Page[CmsBannerRead](items=items, total=len(items), page=1, size=max(len(items), 1))
