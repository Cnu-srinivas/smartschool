"""Header and footer menus: two levels (top-level items and their children).

Fixes legacy S7/S11/B14/B15: every endpoint checks ``cms_menu`` permissions, external links
must be http(s), page links are foreign keys (a linked page cannot be deleted), the depth is
validated instead of silently flattened, and an item with children cannot be deleted.
"""

from __future__ import annotations

from collections import defaultdict
from datetime import datetime
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import audit
from app.core.deps import CurrentUser
from app.core.errors import Conflict, NotFound, ValidationFailed
from app.modules.cms.common import content_state, now, page_path
from app.modules.cms.models import CmsLinkType, CmsMenuItem, CmsMenuLocation, CmsPage
from app.modules.cms.schemas import (
    CmsLinkOptions,
    CmsMenuItemCreate,
    CmsMenuItemRead,
    CmsMenuItemUpdate,
    CmsMenuOrder,
    CmsMenuRead,
    CmsPageOption,
    PublicCmsMenuItem,
)

STATIC_LINKS = {
    CmsLinkType.NEWS: "/news",
    CmsLinkType.EVENTS: "/events",
    CmsLinkType.GALLERY: "/gallery",
}
ITEM_FIELDS = ("label", "link_type", "page_id", "url", "open_in_new_tab", "is_active")


def page_is_live(page: CmsPage | None, at: datetime) -> bool:
    return (
        page is not None
        and page.deleted_at is None
        and content_state(page.status, page.publish_at, at) == "published"
    )


def item_href(item: CmsMenuItem, at: datetime) -> str | None:
    """Public link of an item, or None when its page is missing / not published."""
    if item.link_type is CmsLinkType.PAGE:
        return page_path(item.page) if item.page and page_is_live(item.page, at) else None
    if item.link_type is CmsLinkType.URL:
        return item.url
    return STATIC_LINKS[item.link_type]


async def _items(db: AsyncSession, location: CmsMenuLocation) -> list[CmsMenuItem]:
    stmt = (
        select(CmsMenuItem)
        .where(CmsMenuItem.location == location)
        .order_by(CmsMenuItem.sort_order, CmsMenuItem.id)
    )
    return list((await db.execute(stmt)).scalars())


def _read(item: CmsMenuItem, at: datetime) -> CmsMenuItemRead:
    return CmsMenuItemRead(
        id=item.id,
        location=item.location,
        parent_id=item.parent_id,
        label=item.label,
        link_type=item.link_type,
        page_id=item.page_id,
        page_title=item.page.title if item.page else None,
        url=item.url,
        open_in_new_tab=item.open_in_new_tab,
        is_active=item.is_active,
        sort_order=item.sort_order,
        href=item_href(item, at),
    )


def _tree(items: list[CmsMenuItem], at: datetime) -> list[CmsMenuItemRead]:
    children: dict[int, list[CmsMenuItemRead]] = defaultdict(list)
    roots: list[CmsMenuItemRead] = []
    for item in items:
        read = _read(item, at)
        if item.parent_id is None:
            roots.append(read)
        else:
            children[item.parent_id].append(read)
    for root in roots:
        root.children = children.get(root.id, [])
    return roots


async def get_menu(db: AsyncSession, location: CmsMenuLocation) -> CmsMenuRead:
    return CmsMenuRead(location=location, items=_tree(await _items(db, location), now()))


async def public_menu(db: AsyncSession, location: CmsMenuLocation) -> list[PublicCmsMenuItem]:
    """Active items whose target is available; children of hidden parents are hidden."""
    at = now()
    items = await _items(db, location)
    children: dict[int, list[PublicCmsMenuItem]] = defaultdict(list)
    roots: list[tuple[int, PublicCmsMenuItem]] = []
    for item in items:
        href = item_href(item, at)
        if not item.is_active or href is None:
            continue
        public = PublicCmsMenuItem(
            label=item.label,
            href=href,
            external=item.link_type is CmsLinkType.URL,
            open_in_new_tab=item.open_in_new_tab,
        )
        if item.parent_id is None:
            roots.append((item.id, public))
        else:
            children[item.parent_id].append(public)
    for item_id, root in roots:
        root.children = children.get(item_id, [])
    return [root for _, root in roots]


async def link_options(db: AsyncSession) -> CmsLinkOptions:
    stmt = select(CmsPage).where(CmsPage.deleted_at.is_(None)).order_by(CmsPage.title)
    at = now()
    return CmsLinkOptions(
        pages=[
            CmsPageOption(
                id=p.id,
                title=p.title,
                slug=p.slug,
                system_key=p.system_key,
                state=content_state(p.status, p.publish_at, at),
            )
            for p in (await db.execute(stmt)).scalars()
        ]
    )


async def _check_link(
    db: AsyncSession, link_type: CmsLinkType, page_id: int | None, url: str | None
) -> tuple[int | None, str | None]:
    """Normalise the link fields for the type (and check the page exists)."""
    if link_type is CmsLinkType.PAGE:
        if page_id is None:
            raise ValidationFailed(
                "Choose the page to link to", code="page_required", details={"field": "page_id"}
            )
        page = await db.get(CmsPage, page_id)
        if page is None or page.deleted_at is not None:
            raise ValidationFailed(
                "Page not found", code="invalid_page", details={"field": "page_id"}
            )
        return page_id, None
    if link_type is CmsLinkType.URL:
        if not url:
            raise ValidationFailed(
                "Enter the link address", code="url_required", details={"field": "url"}
            )
        return None, url
    return None, None


async def _get_item(db: AsyncSession, item_id: int) -> CmsMenuItem:
    item = await db.get(CmsMenuItem, item_id)
    if item is None:
        raise NotFound("Menu item not found")
    return item


async def create_item(
    db: AsyncSession, actor: CurrentUser, location: CmsMenuLocation, data: CmsMenuItemCreate
) -> CmsMenuRead:
    page_id, url = await _check_link(db, data.link_type, data.page_id, data.url)
    if data.parent_id is not None:
        parent = await db.get(CmsMenuItem, data.parent_id)
        if parent is None or parent.location is not location:
            raise ValidationFailed(
                "Parent item not found in this menu",
                code="invalid_parent",
                details={"field": "parent_id"},
            )
        if parent.parent_id is not None:
            raise ValidationFailed(
                "Menus are two levels deep: choose a top-level parent",
                code="menu_too_deep",
                details={"field": "parent_id"},
            )
    max_order = await db.scalar(
        select(func.max(CmsMenuItem.sort_order)).where(
            CmsMenuItem.location == location,
            CmsMenuItem.parent_id.is_(None)
            if data.parent_id is None
            else CmsMenuItem.parent_id == data.parent_id,
        )
    )
    item = CmsMenuItem(
        location=location,
        parent_id=data.parent_id,
        label=data.label,
        link_type=data.link_type,
        page_id=page_id,
        url=url,
        open_in_new_tab=data.open_in_new_tab,
        is_active=data.is_active,
        sort_order=0 if max_order is None else max_order + 1,
    )
    db.add(item)
    await db.flush()
    await audit.record(
        db,
        actor,
        "create",
        "cms_menu_item",
        item.id,
        {"location": location, **audit.snapshot(item, ITEM_FIELDS)},
    )
    await db.commit()
    return await get_menu(db, location)


async def update_item(
    db: AsyncSession, actor: CurrentUser, item_id: int, data: CmsMenuItemUpdate
) -> CmsMenuRead:
    item = await _get_item(db, item_id)
    changes: dict[str, Any] = data.model_dump(exclude_unset=True)
    for required in ("label", "link_type", "open_in_new_tab", "is_active"):
        if required in changes and changes[required] is None:
            changes.pop(required)
    link_type = changes.get("link_type", item.link_type)
    page_id, url = await _check_link(
        db, link_type, changes.get("page_id", item.page_id), changes.get("url", item.url)
    )
    changes.update(link_type=link_type, page_id=page_id, url=url)
    before = audit.snapshot(item, ITEM_FIELDS)
    for field, value in changes.items():
        setattr(item, field, value)
    await db.flush()
    await db.refresh(item, attribute_names=["page"])
    await audit.record(
        db,
        actor,
        "update",
        "cms_menu_item",
        item.id,
        audit.diff(before, audit.snapshot(item, ITEM_FIELDS)),
    )
    await db.commit()
    return await get_menu(db, item.location)


async def delete_item(db: AsyncSession, actor: CurrentUser, item_id: int) -> CmsMenuRead:
    item = await _get_item(db, item_id)
    child = await db.scalar(select(CmsMenuItem.id).where(CmsMenuItem.parent_id == item.id).limit(1))
    if child is not None:
        raise Conflict("This item has sub-items. Move or delete them first.", code="has_children")
    location, label = item.location, item.label
    await db.delete(item)
    await audit.record(
        db, actor, "delete", "cms_menu_item", item_id, {"location": location, "label": label}
    )
    await db.commit()
    return await get_menu(db, location)


async def reorder(
    db: AsyncSession, actor: CurrentUser, location: CmsMenuLocation, data: CmsMenuOrder
) -> CmsMenuRead:
    items = {item.id: item for item in await _items(db, location)}
    ids = [entry.id for entry in data.items]
    if len(ids) != len(set(ids)) or set(ids) != set(items):
        raise ValidationFailed(
            "Send every item of the menu exactly once",
            code="invalid_order",
            details={"expected": sorted(items)},
        )
    parents = {entry.id: entry.parent_id for entry in data.items}
    for item_id, parent_id in parents.items():
        if parent_id is None:
            continue
        if parent_id == item_id or parent_id not in parents:
            raise ValidationFailed("Invalid parent", code="invalid_parent", details={"id": item_id})
        if parents[parent_id] is not None:
            raise ValidationFailed(
                "Menus are two levels deep", code="menu_too_deep", details={"id": item_id}
            )
    positions: dict[int | None, int] = defaultdict(int)
    for entry in data.items:
        item = items[entry.id]
        item.parent_id = entry.parent_id
        item.sort_order = positions[entry.parent_id]
        positions[entry.parent_id] += 1
    await db.flush()
    await audit.record(
        db,
        actor,
        "reorder",
        "cms_menu",
        location.value,
        {"items": [{"id": e.id, "parent_id": e.parent_id} for e in data.items]},
    )
    await db.commit()
    return await get_menu(db, location)
