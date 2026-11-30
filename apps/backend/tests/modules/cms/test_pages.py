"""Pages: system pages, slugs, sanitised bodies, publishing, delete rules."""

from __future__ import annotations

import httpx

from app.modules.cms.models import CmsMediaKind
from tests.modules.cms.conftest import API, CmsFactory, audit_actions, error_code, future

BASE = f"{API}/cms/pages"


async def test_system_pages_exist_and_cannot_be_deleted(
    client: httpx.AsyncClient, superadmin_headers: dict[str, str]
) -> None:
    res = await client.get(BASE, headers=superadmin_headers)
    assert res.status_code == 200, res.text
    items = res.json()["items"]
    system = {i["system_key"]: i for i in items if i["system_key"]}
    assert set(system) == {"home", "contact"}
    assert system["home"]["public_path"] == "/"
    assert system["contact"]["public_path"] == "/contact"
    assert items[0]["system_key"] is not None  # system pages are listed first

    home_id = system["home"]["id"]
    blocked = await client.delete(f"{BASE}/{home_id}", headers=superadmin_headers)
    assert blocked.status_code == 409
    assert error_code(blocked) == "system_page"

    slug = await client.patch(
        f"{BASE}/{home_id}", json={"slug": "welcome"}, headers=superadmin_headers
    )
    assert slug.status_code == 422
    assert error_code(slug) == "system_page"

    # Its content can still be edited.
    ok = await client.patch(
        f"{BASE}/{home_id}", json={"body_html": "<p>Hi</p>"}, headers=superadmin_headers
    )
    assert ok.status_code == 200
    assert ok.json()["body_html"] == "<p>Hi</p>"


async def test_create_page_sanitises_and_generates_slug(
    client: httpx.AsyncClient, superadmin_headers: dict[str, str]
) -> None:
    body = {
        "title": "About Our School!",
        "body_html": '<p onclick="x()">Hello<script>alert(1)</script></p>'
        '<a href="javascript:alert(1)">bad</a><img src="https://cdn.test/a.png">',
        "seo_title": "About",
        "status": "published",
    }
    res = await client.post(BASE, json=body, headers=superadmin_headers)
    assert res.status_code == 201, res.text
    page = res.json()
    assert page["slug"] == "about-our-school"
    assert page["public_path"] == "/p/about-our-school"
    assert "script" not in page["body_html"]
    assert "onclick" not in page["body_html"]
    assert "javascript" not in page["body_html"]
    assert '<img src="https://cdn.test/a.png">' in page["body_html"]
    assert page["state"] == "published"
    assert page["publish_at"] is not None  # publishing without a date publishes now

    again = await client.post(BASE, json={"title": "About our school"}, headers=superadmin_headers)
    assert again.json()["slug"] == "about-our-school-2"
    assert again.json()["state"] == "draft"

    taken = await client.post(
        BASE, json={"title": "Other", "slug": "about-our-school"}, headers=superadmin_headers
    )
    assert taken.status_code == 409
    assert error_code(taken) == "slug_taken"
    assert "create" in await audit_actions(client, superadmin_headers, "cms_page", page["id"])


async def test_slug_is_stable_when_the_title_changes(
    client: httpx.AsyncClient, superadmin_headers: dict[str, str]
) -> None:
    res = await client.post(BASE, json={"title": "Admissions"}, headers=superadmin_headers)
    page_id = res.json()["id"]
    renamed = await client.patch(
        f"{BASE}/{page_id}", json={"title": "Admissions 2026"}, headers=superadmin_headers
    )
    assert renamed.json()["slug"] == "admissions"
    changed = await client.patch(
        f"{BASE}/{page_id}", json={"slug": "join-us"}, headers=superadmin_headers
    )
    assert changed.json()["slug"] == "join-us"
    assert "update" in await audit_actions(client, superadmin_headers, "cms_page", page_id)


async def test_scheduled_state_and_filter(
    client: httpx.AsyncClient, superadmin_headers: dict[str, str]
) -> None:
    res = await client.post(
        BASE,
        json={
            "title": "Later",
            "status": "published",
            "publish_at": future(3).isoformat(),
        },
        headers=superadmin_headers,
    )
    assert res.json()["state"] == "scheduled"
    listing = await client.get(BASE, headers=superadmin_headers, params={"state": "scheduled"})
    assert [i["title"] for i in listing.json()["items"]] == ["Later"]


async def test_page_validation(
    client: httpx.AsyncClient, superadmin_headers: dict[str, str], cms: CmsFactory
) -> None:
    bad_slug = await client.post(
        BASE, json={"title": "X", "slug": "Not A Slug"}, headers=superadmin_headers
    )
    assert bad_slug.status_code == 422
    assert error_code(bad_slug) == "validation_error"
    naive = await client.post(
        BASE, json={"title": "X", "publish_at": "2025-01-01T10:00:00"}, headers=superadmin_headers
    )
    assert naive.status_code == 422
    document = await cms.media(kind=CmsMediaKind.DOCUMENT)
    not_image = await client.post(
        BASE,
        json={"title": "X", "featured_media_id": document.id},
        headers=superadmin_headers,
    )
    assert not_image.status_code == 422
    assert error_code(not_image) == "invalid_media"
    unknown = await client.get(f"{BASE}/999999", headers=superadmin_headers)
    assert unknown.status_code == 404


async def test_page_linked_from_a_menu_cannot_be_deleted(
    client: httpx.AsyncClient, superadmin_headers: dict[str, str], cms: CmsFactory
) -> None:
    page = await cms.page()
    item = await client.post(
        f"{API}/cms/menus/header/items",
        json={"label": "About", "link_type": "page", "page_id": page.id},
        headers=superadmin_headers,
    )
    assert item.status_code == 201, item.text
    blocked = await client.delete(f"{BASE}/{page.id}", headers=superadmin_headers)
    assert blocked.status_code == 409
    assert error_code(blocked) == "in_use"
    assert blocked.json()["error"]["details"]["menu_items"] == ["About"]

    item_id = item.json()["items"][0]["id"]
    await client.delete(f"{API}/cms/menu-items/{item_id}", headers=superadmin_headers)
    ok = await client.delete(f"{BASE}/{page.id}", headers=superadmin_headers)
    assert ok.status_code == 204
    gone = await client.get(f"{BASE}/{page.id}", headers=superadmin_headers)
    assert gone.status_code == 404
    assert "delete" in await audit_actions(client, superadmin_headers, "cms_page", page.id)


async def test_page_permissions(client: httpx.AsyncClient, headers_for, cms: CmsFactory) -> None:
    page = await cms.page()
    none = await headers_for()
    assert (await client.get(BASE, headers=none)).status_code == 403
    viewer = await headers_for("cms_page:view")
    assert (await client.get(BASE, headers=viewer)).status_code == 200
    denied = await client.post(BASE, json={"title": "X"}, headers=viewer)
    assert denied.status_code == 403
    assert error_code(denied) == "permission_denied"
    assert (
        await client.patch(f"{BASE}/{page.id}", json={"title": "Y"}, headers=viewer)
    ).status_code == 403
    assert (await client.delete(f"{BASE}/{page.id}", headers=viewer)).status_code == 403
    editor = await headers_for("cms_page:edit")
    assert (
        await client.patch(f"{BASE}/{page.id}", json={"title": "Y"}, headers=editor)
    ).status_code == 200
