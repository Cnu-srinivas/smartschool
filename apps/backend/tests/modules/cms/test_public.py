"""Public website API: only published content inside its window, site on/off."""

from __future__ import annotations

from datetime import date, timedelta

import httpx
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.cms.models import CmsLinkType, CmsMenuItem, CmsMenuLocation, CmsPublishStatus
from app.modules.settings.models import SchoolSettings
from tests.modules.cms.conftest import API, CmsFactory, error_code, future, past

PUBLIC = f"{API}/public/cms"


async def test_disabled_site(client: httpx.AsyncClient, cms: CmsFactory) -> None:
    site = await client.get(f"{PUBLIC}/site")
    assert site.status_code == 200
    assert site.json()["enabled"] is False
    assert site.json()["menus"] == {"header": [], "footer": []}
    assert site.json()["contact_email"] is None
    for path in ("/home", "/menus", "/news", "/events", "/gallery", "/pages/home", "/sitemap"):
        res = await client.get(f"{PUBLIC}{path}")
        assert res.status_code == 404, path
        assert error_code(res) == "site_disabled"
    contact = await client.post(
        f"{PUBLIC}/contact",
        json={"name": "A", "email": "a@example.com", "subject": "S", "message": "M"},
    )
    assert contact.status_code == 404


async def test_module_toggle_turns_the_site_off(
    client: httpx.AsyncClient, db: AsyncSession, cms: CmsFactory
) -> None:
    await cms.enable_site()
    assert (await client.get(f"{PUBLIC}/site")).json()["enabled"] is True
    row = (await db.execute(select(SchoolSettings).limit(1))).scalar_one()
    row.modules = {**(row.modules or {}), "front_cms": False}
    await db.flush()
    assert (await client.get(f"{PUBLIC}/site")).json()["enabled"] is False
    assert (await client.get(f"{PUBLIC}/home")).status_code == 404


async def test_site_config_and_cache_headers(
    client: httpx.AsyncClient, db: AsyncSession, cms: CmsFactory
) -> None:
    await cms.enable_site(
        contact_email="office@greenvalley.example.com",
        social_links={"facebook": "https://facebook.com/school"},
        primary_color="#112233",
    )
    about = await cms.page(title="About", slug="about")
    hidden = await cms.page(title="Hidden", slug="hidden", status=CmsPublishStatus.DRAFT)
    parent = CmsMenuItem(
        location=CmsMenuLocation.HEADER,
        label="About",
        link_type=CmsLinkType.PAGE,
        page_id=about.id,
        sort_order=0,
    )
    db.add(parent)
    await db.flush()
    db.add_all(
        [
            CmsMenuItem(
                location=CmsMenuLocation.HEADER,
                parent_id=parent.id,
                label="Events",
                link_type=CmsLinkType.EVENTS,
                sort_order=0,
            ),
            CmsMenuItem(
                location=CmsMenuLocation.HEADER,
                label="Hidden",
                link_type=CmsLinkType.PAGE,
                page_id=hidden.id,
                sort_order=1,
            ),
            CmsMenuItem(
                location=CmsMenuLocation.HEADER,
                label="Off",
                is_active=False,
                link_type=CmsLinkType.NEWS,
                sort_order=2,
            ),
            CmsMenuItem(
                location=CmsMenuLocation.FOOTER,
                label="Blog",
                link_type=CmsLinkType.URL,
                url="https://blog.example.com",
                open_in_new_tab=True,
                sort_order=0,
            ),
        ]
    )
    await db.flush()

    res = await client.get(f"{PUBLIC}/site")
    assert res.status_code == 200
    assert res.headers["cache-control"].startswith("public, max-age=60")
    site = res.json()
    assert site["enabled"] is True
    assert site["primary_color"] == "#112233"
    assert site["contact_email"] == "office@greenvalley.example.com"
    assert site["social_links"] == {"facebook": "https://facebook.com/school"}
    header = site["menus"]["header"]
    assert [i["label"] for i in header] == ["About"]
    assert header[0]["href"] == "/p/about"
    assert header[0]["children"][0] == {
        "label": "Events",
        "href": "/events",
        "external": False,
        "open_in_new_tab": False,
        "children": [],
    }
    footer = site["menus"]["footer"]
    assert footer[0]["external"] is True
    menus = await client.get(f"{PUBLIC}/menus")
    assert menus.json() == site["menus"]


async def test_pages_respect_publish_state(client: httpx.AsyncClient, cms: CmsFactory) -> None:
    await cms.enable_site()
    await cms.page(slug="live", title="Live", seo_title="Live SEO")
    await cms.page(slug="draft", status=CmsPublishStatus.DRAFT)
    await cms.page(slug="later", publish_at=future())
    deleted = await cms.page(slug="gone")
    deleted.soft_delete()

    live = await client.get(f"{PUBLIC}/pages/live")
    assert live.status_code == 200
    assert live.json()["seo_title"] == "Live SEO"
    for slug in ("draft", "later", "gone", "missing"):
        res = await client.get(f"{PUBLIC}/pages/{slug}")
        assert res.status_code == 404, slug
    bad = await client.get(f"{PUBLIC}/pages/Bad%20Slug")
    assert bad.status_code == 422
    # System pages exist out of the box.
    assert (await client.get(f"{PUBLIC}/pages/contact")).json()["system_key"] == "contact"


async def test_news_window(client: httpx.AsyncClient, cms: CmsFactory) -> None:
    await cms.enable_site()
    newest = await cms.news(slug="newest", publish_at=past(1))
    await cms.news(slug="older", publish_at=past(3), expires_at=future(3))
    await cms.news(slug="expired", publish_at=past(5), expires_at=past(1))
    await cms.news(slug="scheduled", publish_at=future(1))
    await cms.news(slug="draft", status=CmsPublishStatus.DRAFT)

    res = await client.get(f"{PUBLIC}/news")
    assert [n["slug"] for n in res.json()["items"]] == ["newest", "older"]
    assert (await client.get(f"{PUBLIC}/news/newest")).json()["body_html"] == newest.body_html
    for slug in ("expired", "scheduled", "draft"):
        assert (await client.get(f"{PUBLIC}/news/{slug}")).status_code == 404
    paged = await client.get(f"{PUBLIC}/news", params={"size": 1, "page": 2})
    assert [n["slug"] for n in paged.json()["items"]] == ["older"]
    assert (await client.get(f"{PUBLIC}/news", params={"size": 500})).status_code == 422


async def test_events_upcoming_and_past(client: httpx.AsyncClient, cms: CmsFactory) -> None:
    await cms.enable_site()
    today = date.today()
    await cms.event(today - timedelta(days=1), today + timedelta(days=1), slug="running")
    await cms.event(today + timedelta(days=10), slug="soon")
    await cms.event(today - timedelta(days=10), slug="done")
    await cms.event(today + timedelta(days=5), slug="draft", status=CmsPublishStatus.DRAFT)

    upcoming = await client.get(f"{PUBLIC}/events")
    assert [e["slug"] for e in upcoming.json()["items"]] == ["running", "soon"]
    past_events = await client.get(f"{PUBLIC}/events", params={"when": "past"})
    assert [e["slug"] for e in past_events.json()["items"]] == ["done"]
    every = await client.get(f"{PUBLIC}/events", params={"when": "all"})
    assert every.json()["total"] == 3
    assert (await client.get(f"{PUBLIC}/events/soon")).status_code == 200
    assert (await client.get(f"{PUBLIC}/events/draft")).status_code == 404


async def test_gallery_and_home(client: httpx.AsyncClient, cms: CmsFactory) -> None:
    await cms.enable_site(home_sections={"news": False})
    album = await cms.album(images=2, slug="sports")
    await cms.album(images=0, slug="empty")
    await cms.album(images=1, slug="draft", status=CmsPublishStatus.DRAFT)
    today = date.today()
    live_banner = await cms.banner(title="Live", sort_order=1)
    await cms.banner(title="Off", is_active=False)
    await cms.banner(title="Later", starts_on=today + timedelta(days=3))
    await cms.banner(title="Ended", ends_on=today - timedelta(days=1))
    await cms.news(slug="hidden-on-home")
    await cms.event(today + timedelta(days=2), slug="next")

    albums = await client.get(f"{PUBLIC}/gallery")
    assert [a["slug"] for a in albums.json()["items"]] == ["sports"]
    assert albums.json()["items"][0]["image_count"] == 2
    assert albums.json()["items"][0]["cover"] is not None
    detail = await client.get(f"{PUBLIC}/gallery/sports")
    assert len(detail.json()["images"]) == 2
    assert (await client.get(f"{PUBLIC}/gallery/empty")).status_code == 404

    home = await client.get(f"{PUBLIC}/home")
    assert home.status_code == 200, home.text
    data = home.json()
    assert data["sections"]["news"] is False
    assert data["news"] == []
    assert [b["id"] for b in data["banners"]] == [live_banner.id]
    assert [e["slug"] for e in data["events"]] == ["next"]
    assert [a["slug"] for a in data["gallery"]] == [album.slug]
    assert data["page"]["system_key"] == "home"


async def test_sitemap(client: httpx.AsyncClient, cms: CmsFactory) -> None:
    await cms.enable_site()
    await cms.page(slug="about")
    await cms.page(slug="secret", status=CmsPublishStatus.DRAFT)
    await cms.news(slug="hello")
    await cms.event(date.today(), slug="fair")
    await cms.album(images=1, slug="photos")
    res = await client.get(f"{PUBLIC}/sitemap")
    paths = {e["path"] for e in res.json()["entries"]}
    assert {"/", "/news", "/events", "/gallery", "/contact", "/p/about", "/news/hello",
            "/events/fair", "/gallery/photos"} <= paths  # fmt: skip
    assert "/p/secret" not in paths
    assert "/p/home" not in paths
