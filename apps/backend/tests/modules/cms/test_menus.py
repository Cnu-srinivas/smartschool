"""Header / footer menus."""

from __future__ import annotations

import httpx

from app.modules.cms.models import CmsPublishStatus
from tests.modules.cms.conftest import API, CmsFactory, audit_actions, error_code

MENUS = f"{API}/cms/menus"
ITEMS = f"{API}/cms/menu-items"


async def _add(client: httpx.AsyncClient, headers: dict[str, str], location: str, **body):
    res = await client.post(f"{MENUS}/{location}/items", json=body, headers=headers)
    assert res.status_code == 201, res.text
    return res.json()


async def test_build_a_two_level_menu(
    client: httpx.AsyncClient, superadmin_headers: dict[str, str], cms: CmsFactory
) -> None:
    about = await cms.page(title="About", slug="about")
    draft = await cms.page(title="Draft", slug="draft", status=CmsPublishStatus.DRAFT)
    menu = await _add(client, superadmin_headers, "header", label="About", link_type="page",
                      page_id=about.id)  # fmt: skip
    parent_id = menu["items"][0]["id"]
    assert menu["items"][0]["href"] == "/p/about"
    menu = await _add(client, superadmin_headers, "header", label="News", link_type="news",
                      parent_id=parent_id)  # fmt: skip
    menu = await _add(client, superadmin_headers, "header", label="Blog", link_type="url",
                      url="https://blog.example.com", open_in_new_tab=True)  # fmt: skip
    menu = await _add(client, superadmin_headers, "header", label="Draft", link_type="page",
                      page_id=draft.id)  # fmt: skip
    top = menu["items"]
    assert [i["label"] for i in top] == ["About", "Blog", "Draft"]
    assert top[0]["children"][0]["href"] == "/news"
    assert top[1]["href"] == "https://blog.example.com"
    assert top[2]["href"] is None  # the page is not published: hidden on the site

    news_id = top[0]["children"][0]["id"]
    too_deep = await client.post(
        f"{MENUS}/header/items",
        json={"label": "X", "link_type": "events", "parent_id": news_id},
        headers=superadmin_headers,
    )
    assert too_deep.status_code == 422
    assert error_code(too_deep) == "menu_too_deep"

    other_menu = await client.post(
        f"{MENUS}/footer/items",
        json={"label": "X", "link_type": "events", "parent_id": parent_id},
        headers=superadmin_headers,
    )
    assert other_menu.status_code == 422
    assert error_code(other_menu) == "invalid_parent"

    blocked = await client.delete(f"{ITEMS}/{parent_id}", headers=superadmin_headers)
    assert blocked.status_code == 409
    assert error_code(blocked) == "has_children"

    # Reorder: Blog first, News moves to the top level, About last.
    order = [
        {"id": top[1]["id"], "parent_id": None},
        {"id": news_id, "parent_id": None},
        {"id": top[2]["id"], "parent_id": top[1]["id"]},
        {"id": parent_id, "parent_id": None},
    ]
    res = await client.put(
        f"{MENUS}/header/order", json={"items": order}, headers=superadmin_headers
    )
    assert res.status_code == 200, res.text
    assert [i["label"] for i in res.json()["items"]] == ["Blog", "News", "About"]
    assert [c["label"] for c in res.json()["items"][0]["children"]] == ["Draft"]

    nested = [
        {"id": top[1]["id"], "parent_id": None},
        {"id": news_id, "parent_id": top[2]["id"]},
        {"id": top[2]["id"], "parent_id": top[1]["id"]},
        {"id": parent_id, "parent_id": None},
    ]
    deep = await client.put(
        f"{MENUS}/header/order", json={"items": nested}, headers=superadmin_headers
    )
    assert deep.status_code == 422
    missing = await client.put(
        f"{MENUS}/header/order", json={"items": order[:2]}, headers=superadmin_headers
    )
    assert missing.status_code == 422
    assert error_code(missing) == "invalid_order"
    actions = await audit_actions(client, superadmin_headers, "cms_menu", "header")
    assert "reorder" in actions


async def test_menu_links_are_validated(
    client: httpx.AsyncClient, superadmin_headers: dict[str, str], cms: CmsFactory
) -> None:
    for url in ("javascript:alert(1)", "ftp://files.example.com", "//evil.example.com", "/apply"):
        res = await client.post(
            f"{MENUS}/header/items",
            json={"label": "X", "link_type": "url", "url": url},
            headers=superadmin_headers,
        )
        assert res.status_code == 422, url
    no_page = await client.post(
        f"{MENUS}/header/items",
        json={"label": "X", "link_type": "page"},
        headers=superadmin_headers,
    )
    assert no_page.status_code == 422
    assert error_code(no_page) == "page_required"
    no_url = await client.post(
        f"{MENUS}/header/items", json={"label": "X", "link_type": "url"}, headers=superadmin_headers
    )
    assert error_code(no_url) == "url_required"
    bad_location = await client.get(f"{MENUS}/sidebar", headers=superadmin_headers)
    assert bad_location.status_code == 422

    page = await cms.page()
    menu = await _add(client, superadmin_headers, "footer", label="P", link_type="page",
                      page_id=page.id)  # fmt: skip
    item_id = menu["items"][0]["id"]
    # Switching the type clears the page link; a URL item needs a URL.
    switched = await client.patch(
        f"{ITEMS}/{item_id}",
        json={"link_type": "url", "url": "https://example.com"},
        headers=superadmin_headers,
    )
    assert switched.status_code == 200, switched.text
    item = switched.json()["items"][0]
    assert item["page_id"] is None
    assert item["url"] == "https://example.com"
    assert "update" in await audit_actions(client, superadmin_headers, "cms_menu_item", item_id)

    options = await client.get(f"{MENUS}/link-options", headers=superadmin_headers)
    assert page.id in [p["id"] for p in options.json()["pages"]]


async def test_menu_permissions(client: httpx.AsyncClient, headers_for) -> None:
    viewer = await headers_for("cms_menu:view")
    assert (await client.get(f"{MENUS}/header", headers=viewer)).status_code == 200
    denied = await client.post(
        f"{MENUS}/header/items", json={"label": "X", "link_type": "news"}, headers=viewer
    )
    assert denied.status_code == 403
    adder = await headers_for("cms_menu:add")
    created = await client.post(
        f"{MENUS}/header/items", json={"label": "X", "link_type": "news"}, headers=adder
    )
    assert created.status_code == 201
    item_id = created.json()["items"][0]["id"]
    assert (
        await client.patch(f"{ITEMS}/{item_id}", json={"label": "Y"}, headers=adder)
    ).status_code == 403
    assert (await client.delete(f"{ITEMS}/{item_id}", headers=adder)).status_code == 403
    deleter = await headers_for("cms_menu:delete")
    assert (await client.delete(f"{ITEMS}/{item_id}", headers=deleter)).status_code == 200
    assert (await client.get(f"{MENUS}/header", headers=await headers_for())).status_code == 403
