"""Public website API (``/public/cms/...``): no authentication.

GET responses are cache-friendly (``Cache-Control: public, max-age=60``); the Next.js site
fetches them from server components with ISR. The only write is the contact form, which is
rate-limited per IP.
"""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Path, Query, Response, status

from app.core.deps import DbSession
from app.core.pagination import Page, PageParams
from app.core.rate_limit import RateLimiter, get_rate_limiter
from app.modules.cms import site_service
from app.modules.cms.schemas import (
    CmsContactAccepted,
    CmsContactSubmit,
    PublicCmsAlbum,
    PublicCmsAlbumCard,
    PublicCmsEvent,
    PublicCmsEventCard,
    PublicCmsHome,
    PublicCmsMenus,
    PublicCmsNews,
    PublicCmsNewsCard,
    PublicCmsPage,
    PublicCmsSite,
    PublicCmsSitemap,
)
from app.modules.cms.validators import SLUG_MAX
from app.workers.queue import JobQueue, get_queue

router = APIRouter(prefix="/public/cms", tags=["public website"])
CACHE_CONTROL = "public, max-age=60, stale-while-revalidate=300"
PUBLIC_MAX_PAGE_SIZE = 50
Slug = Annotated[str, Path(min_length=1, max_length=SLUG_MAX, pattern=r"^[a-z0-9-]+$")]


def _cache(response: Response) -> None:
    response.headers["Cache-Control"] = CACHE_CONTROL


def public_page_params(
    page: int = Query(1, ge=1, le=10_000),
    size: int = Query(12, ge=1, le=PUBLIC_MAX_PAGE_SIZE),
) -> PageParams:
    return PageParams(page=page, size=size)


Cached = Annotated[None, Depends(_cache)]
Params = Annotated[PageParams, Depends(public_page_params)]


@router.get(
    "/site",
    response_model=PublicCmsSite,
    summary="Site configuration (always 200; `enabled` false means: redirect to /login)",
)
async def site(db: DbSession, _: Cached) -> PublicCmsSite:
    return await site_service.public_site(db)


@router.get("/menus", response_model=PublicCmsMenus, summary="Header and footer menus")
async def menus(db: DbSession, _: Cached) -> PublicCmsMenus:
    return await site_service.public_menus(db)


@router.get(
    "/home", response_model=PublicCmsHome, summary="Home page: banners, intro, latest content"
)
async def home(db: DbSession, _: Cached) -> PublicCmsHome:
    return await site_service.public_home(db)


@router.get("/pages/{slug}", response_model=PublicCmsPage, summary="A published page")
async def page(db: DbSession, _: Cached, slug: Slug) -> PublicCmsPage:
    return await site_service.public_page(db, slug)


@router.get("/news", response_model=Page[PublicCmsNewsCard], summary="Published news")
async def news_list(db: DbSession, _: Cached, params: Params) -> Page[PublicCmsNewsCard]:
    return await site_service.public_news_list(db, params)


@router.get("/news/{slug}", response_model=PublicCmsNews, summary="A news item")
async def news(db: DbSession, _: Cached, slug: Slug) -> PublicCmsNews:
    return await site_service.public_news(db, slug)


@router.get("/events", response_model=Page[PublicCmsEventCard], summary="Published events")
async def events(
    db: DbSession,
    _: Cached,
    params: Params,
    when: Annotated[site_service.EventWhen, Query()] = "upcoming",
) -> Page[PublicCmsEventCard]:
    return await site_service.public_events(db, params, when)


@router.get("/events/{slug}", response_model=PublicCmsEvent, summary="An event")
async def event(db: DbSession, _: Cached, slug: Slug) -> PublicCmsEvent:
    return await site_service.public_event(db, slug)


@router.get("/gallery", response_model=Page[PublicCmsAlbumCard], summary="Published albums")
async def albums(db: DbSession, _: Cached, params: Params) -> Page[PublicCmsAlbumCard]:
    return await site_service.public_albums(db, params)


@router.get("/gallery/{slug}", response_model=PublicCmsAlbum, summary="An album with images")
async def album(db: DbSession, _: Cached, slug: Slug) -> PublicCmsAlbum:
    return await site_service.public_album(db, slug)


@router.get("/sitemap", response_model=PublicCmsSitemap, summary="Every public path (sitemap)")
async def sitemap(db: DbSession, _: Cached) -> PublicCmsSitemap:
    return await site_service.public_sitemap(db)


@router.post(
    "/contact",
    response_model=CmsContactAccepted,
    status_code=status.HTTP_202_ACCEPTED,
    summary="Send a message through the contact form (rate-limited per IP)",
)
async def contact(
    db: DbSession,
    limiter: Annotated[RateLimiter, Depends(get_rate_limiter)],
    queue: Annotated[JobQueue, Depends(get_queue)],
    body: CmsContactSubmit,
) -> CmsContactAccepted:
    return await site_service.submit_contact(db, limiter, queue, body)
