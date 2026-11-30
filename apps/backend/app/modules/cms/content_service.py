"""Pages, news and events (admin side).

Rules (legacy quirks fixed, docs/45 §8 and §12):
- the slug is generated once and only changes when an editor changes it (legacy recomputed
  it on every save, and events got a new ``-1`` suffix each time: B2);
- explicit slugs are validated and unique among live rows (409 ``slug_taken``);
- body HTML is sanitised server-side with the communications allowlist sanitiser (S5);
- the system pages ``home`` and ``contact`` always exist, keep their slug and cannot be
  deleted (legacy hid the delete button only: B1);
- a page linked from a menu cannot be deleted (409 ``in_use``) instead of leaving
  orphaned menu items behind;
- publishing without a date publishes now; drafts and future dates stay off the site.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import ColumnElement, Select, or_, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import audit
from app.core.deps import CurrentUser
from app.core.errors import Conflict, NotFound, ValidationFailed
from app.core.pagination import Page, PageParams, apply_sort, like_pattern, paginate
from app.modules.cms.common import (
    Publishable,
    PublishableRow,
    apply_publish_defaults,
    check_media_fields,
    content_state,
    event_path,
    media_ref,
    news_path,
    now,
    page_path,
    resolve_slug,
    state_clause,
)
from app.modules.cms.models import (
    CmsEvent,
    CmsMenuItem,
    CmsNews,
    CmsPage,
    CmsPublishStatus,
    CmsSystemPage,
)
from app.modules.cms.schemas import (
    CmsContentState,
    CmsEventCreate,
    CmsEventListItem,
    CmsEventRead,
    CmsEventUpdate,
    CmsNewsCreate,
    CmsNewsListItem,
    CmsNewsRead,
    CmsNewsUpdate,
    CmsPageCreate,
    CmsPageListItem,
    CmsPageRead,
    CmsPageUpdate,
)
from app.modules.communications.sanitizer import sanitize_html

SYSTEM_PAGES: dict[CmsSystemPage, tuple[str, str, str]] = {
    CmsSystemPage.HOME: ("Home", "home", "<p>Welcome to our school.</p>"),
    CmsSystemPage.CONTACT: (
        "Contact us",
        "contact",
        "<p>We would love to hear from you. Send us a message using the form.</p>",
    ),
}
PAGE_FIELDS = (
    "title", "slug", "body_html", "seo_title", "seo_description", "featured_media_id", "status",
    "publish_at",
)  # fmt: skip
NEWS_FIELDS = (
    "title", "slug", "summary", "body_html", "image_media_id", "status", "publish_at",
    "expires_at",
)  # fmt: skip
EVENT_FIELDS = (
    "title", "slug", "summary", "body_html", "venue", "start_date", "end_date",
    "image_media_id", "status", "publish_at",
)  # fmt: skip
# None in a PATCH means "unchanged" for these (they cannot be cleared).
REQUIRED_FIELDS = frozenset({"title", "slug", "body_html", "status", "start_date", "end_date"})
PAGE_SORT = {
    "title": CmsPage.title,
    "slug": CmsPage.slug,
    "publish_at": CmsPage.publish_at,
    "created_at": CmsPage.created_at,
    "updated_at": CmsPage.updated_at,
}
NEWS_SORT = {
    "title": CmsNews.title,
    "publish_at": CmsNews.publish_at,
    "expires_at": CmsNews.expires_at,
    "created_at": CmsNews.created_at,
    "updated_at": CmsNews.updated_at,
}
EVENT_SORT = {
    "title": CmsEvent.title,
    "start_date": CmsEvent.start_date,
    "end_date": CmsEvent.end_date,
    "publish_at": CmsEvent.publish_at,
    "updated_at": CmsEvent.updated_at,
}


# --- Shared --------------------------------------------------------------------------------------


def _clean_changes(changes: dict[str, Any]) -> dict[str, Any]:
    cleaned = {k: v for k, v in changes.items() if not (k in REQUIRED_FIELDS and v is None)}
    if "body_html" in cleaned:
        cleaned["body_html"] = sanitize_html(cleaned["body_html"])
    return cleaned


def _audit_changes(before: dict[str, Any], after: dict[str, Any]) -> dict[str, Any]:
    changes = audit.diff(before, after)
    if "body_html" in changes:  # keep the audit log readable: no full HTML bodies
        changes["body_html"] = "changed"
    return changes


def _listing(
    model: Publishable, params: PageParams, state: CmsContentState | None, *columns: Any
) -> Select[Any]:
    stmt = select(model).where(model.deleted_at.is_(None))
    if state is not None:
        stmt = stmt.where(state_clause(model, state, now()))
    if params.search:
        pattern = like_pattern(params.search)
        conditions: list[ColumnElement[bool]] = [c.ilike(pattern, escape="\\") for c in columns]
        stmt = stmt.where(or_(*conditions))
    return stmt


async def _get_live_row[R: PublishableRow](db: AsyncSession, model: type[R], row_id: int) -> R:
    row = await db.get(model, row_id)
    if row is None or row.deleted_at is not None:
        raise NotFound(f"{model.__name__.removeprefix('Cms')} not found")
    return row


async def _apply(
    db: AsyncSession,
    actor: CurrentUser,
    row: PublishableRow,
    model: Publishable,
    changes: dict[str, Any],
    fields: tuple[str, ...],
    *,
    entity: str,
    fallback: str,
) -> None:
    if "slug" in changes:  # the slug never follows title edits on its own
        changes["slug"] = await resolve_slug(
            db,
            model,
            requested=changes["slug"],
            title=changes.get("title", row.title),
            fallback=fallback,
            exclude_id=row.id,
        )
    before = audit.snapshot(row, fields)
    for field, value in changes.items():
        setattr(row, field, value)
    apply_publish_defaults(row)
    await audit.record(
        db, actor, "update", entity, row.id, _audit_changes(before, audit.snapshot(row, fields))
    )


# --- Pages ---------------------------------------------------------------------------------------


async def ensure_system_pages(db: AsyncSession) -> None:
    """Create the ``home`` and ``contact`` pages if they are missing (idempotent)."""
    stmt = select(CmsPage.system_key).where(CmsPage.system_key.is_not(None))
    existing = set((await db.execute(stmt)).scalars())
    for key, (title, slug, body) in SYSTEM_PAGES.items():
        if key in existing:
            continue
        free_slug = await resolve_slug(db, CmsPage, requested=None, title=slug, fallback=slug)
        await db.execute(
            pg_insert(CmsPage)
            .values(
                title=title,
                slug=free_slug,
                system_key=key,
                body_html=body,
                status=CmsPublishStatus.PUBLISHED,
                publish_at=now(),
            )
            .on_conflict_do_nothing()
        )
    await db.flush()


def page_list_item(page: CmsPage) -> CmsPageListItem:
    return CmsPageListItem(
        id=page.id,
        title=page.title,
        slug=page.slug,
        system_key=page.system_key,
        status=page.status,
        state=content_state(page.status, page.publish_at, now()),
        publish_at=page.publish_at,
        featured_media=media_ref(page.featured_media),
        public_path=page_path(page),
        created_at=page.created_at,
        updated_at=page.updated_at,
    )


def page_read(page: CmsPage) -> CmsPageRead:
    return CmsPageRead(
        **page_list_item(page).model_dump(),
        body_html=page.body_html,
        seo_title=page.seo_title,
        seo_description=page.seo_description,
        featured_media_id=page.featured_media_id,
    )


async def list_pages(
    db: AsyncSession, params: PageParams, state: CmsContentState | None
) -> Page[CmsPageListItem]:
    await ensure_system_pages(db)
    await db.commit()
    stmt = _listing(CmsPage, params, state, CmsPage.title, CmsPage.slug)
    # System pages first, then the requested order.
    stmt = stmt.order_by(CmsPage.system_key.is_(None))
    stmt = apply_sort(stmt, params.sort, PAGE_SORT, [CmsPage.title, CmsPage.id])
    rows, total = await paginate(db, stmt, params)
    return Page[CmsPageListItem](
        items=[page_list_item(p) for p in rows], total=total, page=params.page, size=params.size
    )


async def get_page(db: AsyncSession, page_id: int) -> CmsPageRead:
    return page_read(await _get_live_row(db, CmsPage, page_id))


async def create_page(db: AsyncSession, actor: CurrentUser, data: CmsPageCreate) -> CmsPageRead:
    await check_media_fields(db, data.model_dump(), "featured_media_id")
    slug = await resolve_slug(db, CmsPage, requested=data.slug, title=data.title, fallback="page")
    page = CmsPage(
        **{**data.model_dump(), "slug": slug, "body_html": sanitize_html(data.body_html)}
    )
    apply_publish_defaults(page)
    db.add(page)
    await db.flush()
    await audit.record(
        db,
        actor,
        "create",
        "cms_page",
        page.id,
        {"title": page.title, "slug": page.slug, "status": page.status},
    )
    await db.commit()
    await db.refresh(page)
    return page_read(page)


async def update_page(
    db: AsyncSession, actor: CurrentUser, page_id: int, data: CmsPageUpdate
) -> CmsPageRead:
    page = await _get_live_row(db, CmsPage, page_id)
    changes = _clean_changes(data.model_dump(exclude_unset=True))
    if page.system_key is not None and changes.get("slug", page.slug) != page.slug:
        raise ValidationFailed(
            "The slug of a system page cannot be changed",
            code="system_page",
            details={"field": "slug"},
        )
    await check_media_fields(db, changes, "featured_media_id")
    await _apply(db, actor, page, CmsPage, changes, PAGE_FIELDS, entity="cms_page", fallback="page")
    await db.commit()
    await db.refresh(page)
    return page_read(page)


async def delete_page(db: AsyncSession, actor: CurrentUser, page_id: int) -> None:
    page = await _get_live_row(db, CmsPage, page_id)
    if page.system_key is not None:
        raise Conflict("System pages cannot be deleted", code="system_page")
    stmt = select(CmsMenuItem.label).where(CmsMenuItem.page_id == page.id)
    labels = list((await db.execute(stmt)).scalars())
    if labels:
        raise Conflict(
            "This page is linked from a menu. Remove the menu items first.",
            code="in_use",
            details={"menu_items": labels},
        )
    page.soft_delete()
    await audit.record(db, actor, "delete", "cms_page", page.id, {"title": page.title})
    await db.commit()


# --- News ----------------------------------------------------------------------------------------


def news_list_item(row: CmsNews) -> CmsNewsListItem:
    return CmsNewsListItem(
        id=row.id,
        title=row.title,
        slug=row.slug,
        summary=row.summary,
        status=row.status,
        state=content_state(row.status, row.publish_at, now(), row.expires_at),
        publish_at=row.publish_at,
        expires_at=row.expires_at,
        image=media_ref(row.image),
        public_path=news_path(row.slug),
        created_at=row.created_at,
        updated_at=row.updated_at,
    )


def news_read(row: CmsNews) -> CmsNewsRead:
    return CmsNewsRead(
        **news_list_item(row).model_dump(),
        body_html=row.body_html,
        image_media_id=row.image_media_id,
    )


def _check_expiry(
    status: CmsPublishStatus, publish_at: datetime | None, expires_at: datetime | None
) -> None:
    """Checked before anything is changed (publishing without a date means "now")."""
    if publish_at is None and status is CmsPublishStatus.PUBLISHED:
        publish_at = now()
    if expires_at and publish_at and expires_at <= publish_at:
        raise ValidationFailed(
            "The expiry must be after the publication date",
            code="invalid_expiry",
            details={"field": "expires_at"},
        )


async def list_news(
    db: AsyncSession, params: PageParams, state: CmsContentState | None
) -> Page[CmsNewsListItem]:
    stmt = _listing(CmsNews, params, state, CmsNews.title, CmsNews.slug)
    stmt = apply_sort(
        stmt, params.sort, NEWS_SORT, [CmsNews.publish_at.desc().nulls_first(), CmsNews.id.desc()]
    )
    rows, total = await paginate(db, stmt, params)
    return Page[CmsNewsListItem](
        items=[news_list_item(r) for r in rows], total=total, page=params.page, size=params.size
    )


async def get_news(db: AsyncSession, news_id: int) -> CmsNewsRead:
    return news_read(await _get_live_row(db, CmsNews, news_id))


async def create_news(db: AsyncSession, actor: CurrentUser, data: CmsNewsCreate) -> CmsNewsRead:
    await check_media_fields(db, data.model_dump(), "image_media_id")
    slug = await resolve_slug(db, CmsNews, requested=data.slug, title=data.title, fallback="news")
    _check_expiry(data.status, data.publish_at, data.expires_at)
    row = CmsNews(**{**data.model_dump(), "slug": slug, "body_html": sanitize_html(data.body_html)})
    apply_publish_defaults(row)
    db.add(row)
    await db.flush()
    await audit.record(
        db, actor, "create", "cms_news", row.id, {"title": row.title, "status": row.status}
    )
    await db.commit()
    await db.refresh(row)
    return news_read(row)


async def update_news(
    db: AsyncSession, actor: CurrentUser, news_id: int, data: CmsNewsUpdate
) -> CmsNewsRead:
    row = await _get_live_row(db, CmsNews, news_id)
    changes = _clean_changes(data.model_dump(exclude_unset=True))
    _check_expiry(
        changes.get("status", row.status),
        changes.get("publish_at", row.publish_at),
        changes.get("expires_at", row.expires_at),
    )
    await check_media_fields(db, changes, "image_media_id")
    await _apply(db, actor, row, CmsNews, changes, NEWS_FIELDS, entity="cms_news", fallback="news")
    await db.commit()
    await db.refresh(row)
    return news_read(row)


async def delete_news(db: AsyncSession, actor: CurrentUser, news_id: int) -> None:
    row = await _get_live_row(db, CmsNews, news_id)
    row.soft_delete()
    await audit.record(db, actor, "delete", "cms_news", row.id, {"title": row.title})
    await db.commit()


# --- Events --------------------------------------------------------------------------------------


def event_list_item(row: CmsEvent) -> CmsEventListItem:
    return CmsEventListItem(
        id=row.id,
        title=row.title,
        slug=row.slug,
        summary=row.summary,
        venue=row.venue,
        start_date=row.start_date,
        end_date=row.end_date,
        status=row.status,
        state=content_state(row.status, row.publish_at, now()),
        publish_at=row.publish_at,
        image=media_ref(row.image),
        public_path=event_path(row.slug),
        created_at=row.created_at,
        updated_at=row.updated_at,
    )


def event_read(row: CmsEvent) -> CmsEventRead:
    return CmsEventRead(
        **event_list_item(row).model_dump(),
        body_html=row.body_html,
        image_media_id=row.image_media_id,
    )


async def list_events(
    db: AsyncSession, params: PageParams, state: CmsContentState | None
) -> Page[CmsEventListItem]:
    stmt = _listing(CmsEvent, params, state, CmsEvent.title, CmsEvent.slug, CmsEvent.venue)
    stmt = apply_sort(
        stmt, params.sort, EVENT_SORT, [CmsEvent.start_date.desc(), CmsEvent.id.desc()]
    )
    rows, total = await paginate(db, stmt, params)
    return Page[CmsEventListItem](
        items=[event_list_item(r) for r in rows], total=total, page=params.page, size=params.size
    )


async def get_event(db: AsyncSession, event_id: int) -> CmsEventRead:
    return event_read(await _get_live_row(db, CmsEvent, event_id))


async def create_event(db: AsyncSession, actor: CurrentUser, data: CmsEventCreate) -> CmsEventRead:
    await check_media_fields(db, data.model_dump(), "image_media_id")
    slug = await resolve_slug(db, CmsEvent, requested=data.slug, title=data.title, fallback="event")
    row = CmsEvent(
        **{**data.model_dump(), "slug": slug, "body_html": sanitize_html(data.body_html)}
    )
    apply_publish_defaults(row)
    db.add(row)
    await db.flush()
    await audit.record(
        db,
        actor,
        "create",
        "cms_event",
        row.id,
        {"title": row.title, "start_date": row.start_date, "end_date": row.end_date},
    )
    await db.commit()
    await db.refresh(row)
    return event_read(row)


async def update_event(
    db: AsyncSession, actor: CurrentUser, event_id: int, data: CmsEventUpdate
) -> CmsEventRead:
    row = await _get_live_row(db, CmsEvent, event_id)
    changes = _clean_changes(data.model_dump(exclude_unset=True))
    start = changes.get("start_date", row.start_date)
    end = changes.get("end_date", row.end_date)
    if end < start:
        raise ValidationFailed(
            "The end date cannot be before the start date",
            code="invalid_date_range",
            details={"field": "end_date"},
        )
    await check_media_fields(db, changes, "image_media_id")
    await _apply(
        db, actor, row, CmsEvent, changes, EVENT_FIELDS, entity="cms_event", fallback="event"
    )
    await db.commit()
    await db.refresh(row)
    return event_read(row)


async def delete_event(db: AsyncSession, actor: CurrentUser, event_id: int) -> None:
    row = await _get_live_row(db, CmsEvent, event_id)
    row.soft_delete()
    await audit.record(db, actor, "delete", "cms_event", row.id, {"title": row.title})
    await db.commit()
