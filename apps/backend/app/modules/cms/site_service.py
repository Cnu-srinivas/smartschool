"""CMS settings, contact messages and the public (anonymous) website API.

Legacy quirks fixed (docs/45 §9, §10, §12):
- only published content inside its publish / expiry window is served (legacy ignored the
  publish flags), unknown slugs are real 404s (B4/B5);
- the events listing has explicit upcoming / past views (B3);
- the site is live only when the ``front_cms`` module is on **and** the CMS is enabled;
- the contact form is rate-limited per IP, has a honeypot and length limits, is stored in
  ``cms_contact_messages`` for review, and notifies the configured address through the
  ``cms_contact_message`` template with escaped values (S8: legacy mailed every raw POST
  field and took the subject from the form);
- saving the settings never touches the school language (B16); no raw analytics/HTML
  snippets are stored (S5); the map URL must be a Google Maps embed link.
"""

from __future__ import annotations

from collections.abc import Sequence
from datetime import date
from typing import Any, Literal

import structlog
from sqlalchemy import exists, or_, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import audit
from app.core.deps import CurrentUser, get_school_settings_row
from app.core.errors import NotFound, RateLimited
from app.core.logging import get_request_context
from app.core.pagination import Page, PageParams, apply_sort, like_pattern, paginate
from app.core.rate_limit import RateLimiter
from app.modules.cms import content_service, gallery_service, menus_service
from app.modules.cms.common import (
    album_path,
    event_path,
    live_clause,
    media_ref,
    news_path,
    now,
    page_path,
    public_media,
    require_image,
    school_today,
)
from app.modules.cms.models import (
    CmsBanner,
    CmsContactMessage,
    CmsContactStatus,
    CmsEvent,
    CmsGalleryAlbum,
    CmsGalleryImage,
    CmsMenuLocation,
    CmsNews,
    CmsPage,
    CmsSettings,
    CmsSystemPage,
)
from app.modules.cms.schemas import (
    CmsContactAccepted,
    CmsContactMessageRead,
    CmsContactMessageUpdate,
    CmsContactSubmit,
    CmsHomeSections,
    CmsSettingsRead,
    CmsSettingsUpdate,
    PublicCmsAlbum,
    PublicCmsAlbumCard,
    PublicCmsAlbumImage,
    PublicCmsBanner,
    PublicCmsEvent,
    PublicCmsEventCard,
    PublicCmsHome,
    PublicCmsMenus,
    PublicCmsNews,
    PublicCmsNewsCard,
    PublicCmsPage,
    PublicCmsSite,
    PublicCmsSitemap,
    PublicCmsSitemapEntry,
)
from app.modules.communications.models import RecipientType
from app.modules.communications.notify import notify_safely
from app.modules.communications.recipients import Recipient
from app.modules.files import service as file_service
from app.modules.settings import service as settings_service
from app.workers.queue import JobQueue

logger = structlog.get_logger(__name__)

MODULE_KEY = "front_cms"
CONTACT_EVENT = "cms_contact_message"
CONTACT_ATTEMPT_LIMIT = (20, 3600)  # contact form posts (valid or not) per IP per hour
CONTACT_STORE_LIMIT = (5, 3600)  # stored messages per IP per hour
SETTINGS_FIELDS = (
    "is_enabled", "primary_color", "accent_color", "favicon_media_id", "contact_email",
    "contact_phone", "contact_address", "footer_text", "map_embed_url", "seo_description",
    "show_apply_link", "social_links", "home_sections",
)  # fmt: skip
NOT_NULLABLE = frozenset(
    {"is_enabled", "primary_color", "accent_color", "show_apply_link", "social_links",
     "home_sections"}
)  # fmt: skip
CONTACT_SORT = {
    "created_at": CmsContactMessage.created_at,
    "name": CmsContactMessage.name,
    "status": CmsContactMessage.status,
}
HOME_NEWS, HOME_EVENTS, HOME_ALBUMS, HOME_BANNERS = 3, 3, 6, 10
SITEMAP_LIMIT = 5000
EventWhen = Literal["upcoming", "past", "all"]


# --- Settings ------------------------------------------------------------------------------------


async def settings_row(db: AsyncSession) -> CmsSettings:
    stmt = select(CmsSettings).limit(1)
    row = (await db.execute(stmt)).scalar_one_or_none()
    if row is None:
        await db.execute(pg_insert(CmsSettings).values(singleton=True).on_conflict_do_nothing())
        row = (await db.execute(stmt)).scalar_one()
    return row


def home_sections(row: CmsSettings) -> CmsHomeSections:
    stored = {k: bool(v) for k, v in (row.home_sections or {}).items()}
    known = CmsHomeSections.model_fields
    return CmsHomeSections(**{k: v for k, v in stored.items() if k in known})


async def module_enabled(db: AsyncSession) -> bool:
    return await settings_service.is_module_enabled(db, MODULE_KEY)


async def is_site_live(db: AsyncSession) -> bool:
    row = await settings_row(db)
    return row.is_enabled and await module_enabled(db)


async def _school(db: AsyncSession) -> tuple[str, str | None, str, bool, str | None]:
    """(name, logo url, locale, is_rtl, email) from the school settings (branding)."""
    school = await get_school_settings_row(db)
    if school is None:
        return "", None, "en", False, None
    logo = file_service.public_url(school.logo_file_id) if school.logo_file_id else None
    return school.name, logo, school.locale, school.is_rtl, school.email


async def _settings_read(db: AsyncSession, row: CmsSettings) -> CmsSettingsRead:
    name, logo, _, _, _ = await _school(db)
    enabled_module = await module_enabled(db)
    return CmsSettingsRead(
        is_enabled=row.is_enabled,
        module_enabled=enabled_module,
        site_live=row.is_enabled and enabled_module,
        primary_color=row.primary_color,
        accent_color=row.accent_color,
        favicon_media_id=row.favicon_media_id,
        favicon=media_ref(row.favicon),
        contact_email=row.contact_email,
        contact_phone=row.contact_phone,
        contact_address=row.contact_address,
        footer_text=row.footer_text,
        map_embed_url=row.map_embed_url,
        seo_description=row.seo_description,
        show_apply_link=row.show_apply_link,
        social_links=dict(row.social_links or {}),
        home_sections=home_sections(row),
        school_name=name,
        school_logo_url=logo,
        updated_at=row.updated_at,
    )


async def read_settings(db: AsyncSession) -> CmsSettingsRead:
    row = await settings_row(db)
    await db.commit()
    return await _settings_read(db, row)


async def update_settings(
    db: AsyncSession, actor: CurrentUser, data: CmsSettingsUpdate
) -> CmsSettingsRead:
    row = await settings_row(db)
    changes: dict[str, Any] = data.model_dump(exclude_unset=True)
    for field in NOT_NULLABLE:
        if field in changes and changes[field] is None:
            changes.pop(field)
    if changes.get("favicon_media_id") is not None:
        await require_image(db, changes["favicon_media_id"], "favicon_media_id")
    if changes.get("contact_email") is not None:
        changes["contact_email"] = str(changes["contact_email"])
    before = audit.snapshot(row, SETTINGS_FIELDS)
    for field, value in changes.items():
        setattr(row, field, value)
    await db.flush()
    await db.refresh(row, attribute_names=["favicon"])
    await audit.record(
        db,
        actor,
        "update",
        "cms_settings",
        row.id,
        audit.diff(before, audit.snapshot(row, SETTINGS_FIELDS)),
    )
    await db.commit()
    return await _settings_read(db, row)


# --- Contact messages (admin) --------------------------------------------------------------------


def _message_read(row: CmsContactMessage) -> CmsContactMessageRead:
    return CmsContactMessageRead.model_validate(row, from_attributes=True)


async def _get_message(db: AsyncSession, message_id: int) -> CmsContactMessage:
    row = await db.get(CmsContactMessage, message_id)
    if row is None:
        raise NotFound("Message not found")
    return row


async def list_messages(
    db: AsyncSession, params: PageParams, status: CmsContactStatus | None
) -> Page[CmsContactMessageRead]:
    stmt = select(CmsContactMessage)
    if status is not None:
        stmt = stmt.where(CmsContactMessage.status == status)
    if params.search:
        pattern = like_pattern(params.search)
        stmt = stmt.where(
            or_(
                CmsContactMessage.name.ilike(pattern, escape="\\"),
                CmsContactMessage.email.ilike(pattern, escape="\\"),
                CmsContactMessage.subject.ilike(pattern, escape="\\"),
            )
        )
    stmt = apply_sort(
        stmt,
        params.sort,
        CONTACT_SORT,
        [CmsContactMessage.created_at.desc(), CmsContactMessage.id.desc()],
    )
    rows, total = await paginate(db, stmt, params)
    return Page[CmsContactMessageRead](
        items=[_message_read(r) for r in rows], total=total, page=params.page, size=params.size
    )


async def get_message(db: AsyncSession, message_id: int) -> CmsContactMessageRead:
    return _message_read(await _get_message(db, message_id))


async def update_message(
    db: AsyncSession, actor: CurrentUser, message_id: int, data: CmsContactMessageUpdate
) -> CmsContactMessageRead:
    row = await _get_message(db, message_id)
    before = row.status
    row.status = data.status
    await audit.record(
        db,
        actor,
        "update",
        "cms_contact_message",
        row.id,
        {"status": {"from": before, "to": row.status}},
    )
    await db.commit()
    await db.refresh(row)
    return _message_read(row)


async def delete_message(db: AsyncSession, actor: CurrentUser, message_id: int) -> None:
    row = await _get_message(db, message_id)
    summary = {"email": row.email, "subject": row.subject}
    await db.delete(row)
    await audit.record(db, actor, "delete", "cms_contact_message", message_id, summary)
    await db.commit()


# --- Public: site and menus ----------------------------------------------------------------------


async def _require_live(db: AsyncSession) -> CmsSettings:
    row = await settings_row(db)
    if not (row.is_enabled and await module_enabled(db)):
        raise NotFound("The public website is not enabled", code="site_disabled")
    return row


async def public_menus(db: AsyncSession) -> PublicCmsMenus:
    await _require_live(db)
    return PublicCmsMenus(
        header=await menus_service.public_menu(db, CmsMenuLocation.HEADER),
        footer=await menus_service.public_menu(db, CmsMenuLocation.FOOTER),
    )


async def public_site(db: AsyncSession) -> PublicCmsSite:
    """Always 200: ``enabled`` tells the frontend whether to render the site or redirect."""
    row = await settings_row(db)
    await db.commit()
    name, logo, locale, is_rtl, school_email = await _school(db)
    enabled = row.is_enabled and await module_enabled(db)
    menus = PublicCmsMenus(header=[], footer=[])
    if enabled:
        menus = PublicCmsMenus(
            header=await menus_service.public_menu(db, CmsMenuLocation.HEADER),
            footer=await menus_service.public_menu(db, CmsMenuLocation.FOOTER),
        )
    apply_enabled = await settings_service.is_module_enabled(db, "online_admission")
    favicon = public_media(row.favicon)
    return PublicCmsSite(
        enabled=enabled,
        school_name=name,
        logo_url=logo,
        favicon_url=favicon.url if favicon else logo,
        locale=locale,
        is_rtl=is_rtl,
        primary_color=row.primary_color,
        accent_color=row.accent_color,
        contact_email=(row.contact_email or school_email) if enabled else None,
        contact_phone=row.contact_phone if enabled else None,
        contact_address=row.contact_address if enabled else None,
        footer_text=row.footer_text if enabled else None,
        map_embed_url=row.map_embed_url if enabled else None,
        seo_description=row.seo_description,
        show_apply_link=row.show_apply_link and apply_enabled,
        social_links=dict(row.social_links or {}) if enabled else {},
        home_sections=home_sections(row),
        menus=menus,
    )


# --- Public: content -----------------------------------------------------------------------------


def _public_page(page: CmsPage) -> PublicCmsPage:
    return PublicCmsPage(
        title=page.title,
        slug=page.slug,
        system_key=page.system_key,
        body_html=page.body_html,
        seo_title=page.seo_title,
        seo_description=page.seo_description,
        image=public_media(page.featured_media),
        published_at=page.publish_at,
        updated_at=page.updated_at,
    )


def _news_card(row: CmsNews) -> PublicCmsNewsCard:
    return PublicCmsNewsCard(
        title=row.title,
        slug=row.slug,
        summary=row.summary,
        image=public_media(row.image),
        published_at=row.publish_at,
    )


def _event_card(row: CmsEvent) -> PublicCmsEventCard:
    return PublicCmsEventCard(
        title=row.title,
        slug=row.slug,
        summary=row.summary,
        venue=row.venue,
        start_date=row.start_date,
        end_date=row.end_date,
        image=public_media(row.image),
    )


async def _album_cards(db: AsyncSession, albums: Sequence[CmsGalleryAlbum]) -> list[Any]:
    ids = [a.id for a in albums]
    counts = await gallery_service.image_counts(db, ids)
    firsts = await gallery_service.first_images(db, ids)
    return [
        PublicCmsAlbumCard(
            title=a.title,
            slug=a.slug,
            description=a.description,
            cover=public_media(a.cover or firsts.get(a.id)),
            image_count=counts.get(a.id, 0),
            published_at=a.publish_at,
        )
        for a in albums
    ]


def _has_images() -> Any:
    return exists().where(CmsGalleryImage.album_id == CmsGalleryAlbum.id)


async def _live_page(db: AsyncSession, **where: Any) -> CmsPage | None:
    stmt = select(CmsPage).where(live_clause(CmsPage, now())).filter_by(**where).limit(1)
    return (await db.execute(stmt)).scalar_one_or_none()


def _banner_live(today: date) -> Any:
    return (
        CmsBanner.is_active.is_(True),
        or_(CmsBanner.starts_on.is_(None), CmsBanner.starts_on <= today),
        or_(CmsBanner.ends_on.is_(None), CmsBanner.ends_on >= today),
    )


async def public_home(db: AsyncSession) -> PublicCmsHome:
    row = await _require_live(db)
    await content_service.ensure_system_pages(db)
    await db.commit()
    sections = home_sections(row)
    at, today = now(), await school_today(db)
    page = await _live_page(db, system_key=CmsSystemPage.HOME) if sections.intro else None
    banners: list[PublicCmsBanner] = []
    if sections.banners:
        stmt = (
            select(CmsBanner)
            .where(*_banner_live(today))
            .order_by(CmsBanner.sort_order, CmsBanner.id)
            .limit(HOME_BANNERS)
        )
        banners = [
            PublicCmsBanner(
                id=b.id,
                title=b.title,
                caption=b.caption,
                image=public_media(b.media),  # type: ignore[arg-type]
                link_url=b.link_url,
                link_label=b.link_label,
            )
            for b in (await db.execute(stmt)).scalars()
        ]
    news: list[PublicCmsNewsCard] = []
    if sections.news:
        stmt_news = (
            select(CmsNews)
            .where(live_clause(CmsNews, at))
            .order_by(CmsNews.publish_at.desc(), CmsNews.id.desc())
            .limit(HOME_NEWS)
        )
        news = [_news_card(n) for n in (await db.execute(stmt_news)).scalars()]
    events: list[PublicCmsEventCard] = []
    if sections.events:
        stmt_events = (
            select(CmsEvent)
            .where(live_clause(CmsEvent, at), CmsEvent.end_date >= today)
            .order_by(CmsEvent.start_date, CmsEvent.id)
            .limit(HOME_EVENTS)
        )
        events = [_event_card(e) for e in (await db.execute(stmt_events)).scalars()]
    gallery: list[PublicCmsAlbumCard] = []
    if sections.gallery:
        stmt_albums = (
            select(CmsGalleryAlbum)
            .where(live_clause(CmsGalleryAlbum, at), _has_images())
            .order_by(CmsGalleryAlbum.publish_at.desc(), CmsGalleryAlbum.id.desc())
            .limit(HOME_ALBUMS)
        )
        gallery = await _album_cards(db, list((await db.execute(stmt_albums)).scalars()))
    return PublicCmsHome(
        sections=sections,
        page=_public_page(page) if page else None,
        banners=banners,
        news=news,
        events=events,
        gallery=gallery,
    )


async def public_page(db: AsyncSession, slug: str) -> PublicCmsPage:
    await _require_live(db)
    await content_service.ensure_system_pages(db)
    await db.commit()
    page = await _live_page(db, slug=slug)
    if page is None:
        raise NotFound("Page not found")
    return _public_page(page)


async def public_news_list(db: AsyncSession, params: PageParams) -> Page[PublicCmsNewsCard]:
    await _require_live(db)
    stmt = (
        select(CmsNews)
        .where(live_clause(CmsNews, now()))
        .order_by(CmsNews.publish_at.desc(), CmsNews.id.desc())
    )
    rows, total = await paginate(db, stmt, params)
    return Page[PublicCmsNewsCard](
        items=[_news_card(r) for r in rows], total=total, page=params.page, size=params.size
    )


async def public_news(db: AsyncSession, slug: str) -> PublicCmsNews:
    await _require_live(db)
    stmt = select(CmsNews).where(live_clause(CmsNews, now()), CmsNews.slug == slug).limit(1)
    row = (await db.execute(stmt)).scalar_one_or_none()
    if row is None:
        raise NotFound("News item not found")
    return PublicCmsNews(
        **_news_card(row).model_dump(), body_html=row.body_html, updated_at=row.updated_at
    )


async def public_events(
    db: AsyncSession, params: PageParams, when: EventWhen
) -> Page[PublicCmsEventCard]:
    await _require_live(db)
    today = await school_today(db)
    stmt = select(CmsEvent).where(live_clause(CmsEvent, now()))
    if when == "upcoming":
        stmt = stmt.where(CmsEvent.end_date >= today).order_by(CmsEvent.start_date, CmsEvent.id)
    elif when == "past":
        stmt = stmt.where(CmsEvent.end_date < today).order_by(
            CmsEvent.start_date.desc(), CmsEvent.id.desc()
        )
    else:
        stmt = stmt.order_by(CmsEvent.start_date.desc(), CmsEvent.id.desc())
    rows, total = await paginate(db, stmt, params)
    return Page[PublicCmsEventCard](
        items=[_event_card(r) for r in rows], total=total, page=params.page, size=params.size
    )


async def public_event(db: AsyncSession, slug: str) -> PublicCmsEvent:
    await _require_live(db)
    stmt = select(CmsEvent).where(live_clause(CmsEvent, now()), CmsEvent.slug == slug).limit(1)
    row = (await db.execute(stmt)).scalar_one_or_none()
    if row is None:
        raise NotFound("Event not found")
    return PublicCmsEvent(
        **_event_card(row).model_dump(), body_html=row.body_html, updated_at=row.updated_at
    )


async def public_albums(db: AsyncSession, params: PageParams) -> Page[PublicCmsAlbumCard]:
    await _require_live(db)
    stmt = (
        select(CmsGalleryAlbum)
        .where(live_clause(CmsGalleryAlbum, now()), _has_images())
        .order_by(CmsGalleryAlbum.publish_at.desc(), CmsGalleryAlbum.id.desc())
    )
    rows, total = await paginate(db, stmt, params)
    return Page[PublicCmsAlbumCard](
        items=await _album_cards(db, rows), total=total, page=params.page, size=params.size
    )


async def public_album(db: AsyncSession, slug: str) -> PublicCmsAlbum:
    await _require_live(db)
    stmt = (
        select(CmsGalleryAlbum)
        .where(live_clause(CmsGalleryAlbum, now()), CmsGalleryAlbum.slug == slug)
        .limit(1)
    )
    album = (await db.execute(stmt)).scalar_one_or_none()
    if album is None:
        raise NotFound("Album not found")
    images = await gallery_service.album_images(db, album.id)
    if not images:
        raise NotFound("Album not found")
    card = (await _album_cards(db, [album]))[0]
    return PublicCmsAlbum(
        **card.model_dump(),
        images=[
            PublicCmsAlbumImage(
                url=public_media(img.media).url,  # type: ignore[union-attr]
                title=img.media.title,
                caption=img.caption,
            )
            for img in images
        ],
        updated_at=album.updated_at,
    )


async def public_sitemap(db: AsyncSession) -> PublicCmsSitemap:
    await _require_live(db)
    at = now()
    entries = [
        PublicCmsSitemapEntry(path=path, updated_at=None)
        for path in ("/", "/news", "/events", "/gallery", "/contact")
    ]
    pages = select(CmsPage).where(live_clause(CmsPage, at), CmsPage.system_key.is_(None))
    entries += [
        PublicCmsSitemapEntry(path=page_path(p), updated_at=p.updated_at)
        for p in (await db.execute(pages.limit(SITEMAP_LIMIT))).scalars()
    ]
    for model, path in (
        (CmsNews, news_path),
        (CmsEvent, event_path),
        (CmsGalleryAlbum, album_path),
    ):
        stmt = select(model.slug, model.updated_at).where(live_clause(model, at))
        if model is CmsGalleryAlbum:
            stmt = stmt.where(_has_images())
        rows = (await db.execute(stmt.limit(SITEMAP_LIMIT))).all()
        entries += [PublicCmsSitemapEntry(path=path(slug), updated_at=u) for slug, u in rows]
    return PublicCmsSitemap(entries=entries)


# --- Public: contact form ------------------------------------------------------------------------


ACCEPTED = "Thank you, your message has been sent."


async def submit_contact(
    db: AsyncSession, limiter: RateLimiter, queue: JobQueue | None, data: CmsContactSubmit
) -> CmsContactAccepted:
    ctx = get_request_context()
    ip = ctx.client_ip or "unknown"
    await limiter.enforce(f"cms:contact:attempt:{ip}", *CONTACT_ATTEMPT_LIMIT)
    row = await _require_live(db)
    if data.website:  # honeypot filled in: pretend success, store nothing
        logger.info("cms_contact_honeypot", ip=ip)
        return CmsContactAccepted(message=ACCEPTED)
    quota = await limiter.peek(f"cms:contact:store:{ip}", *CONTACT_STORE_LIMIT)
    if not quota.allowed:
        raise RateLimited(retry_after=quota.retry_after)
    message = CmsContactMessage(
        name=data.name,
        email=str(data.email),
        phone=data.phone,
        subject=data.subject,
        message=data.message,
        ip_address=ip[:64],
        user_agent=(ctx.user_agent or "")[:300] or None,
    )
    db.add(message)
    await db.flush()
    await audit.record(
        db, None, "submit", "cms_contact_message", message.id, {"subject": message.subject}
    )
    await db.commit()
    await limiter.record(f"cms:contact:store:{ip}", CONTACT_STORE_LIMIT[1])

    _, _, _, _, school_email = await _school(db)
    recipient = row.contact_email or school_email
    if recipient:
        result = await notify_safely(
            db,
            CONTACT_EVENT,
            [Recipient(type=RecipientType.ADDRESS, email=recipient)],
            {
                "sender_name": message.name,
                "sender_email": message.email,
                "sender_phone": message.phone or "",
                "subject": message.subject,
                "message": message.message,
                "received_at": message.created_at.isoformat(timespec="minutes"),
            },
            channels=["email"],
            queue=queue,
            dedupe_key=f"cms_contact:{message.id}",
        )
        if result is not None and result.queued > 0:
            message.notified_at = now()
            await db.commit()
    return CmsContactAccepted(message=ACCEPTED)
