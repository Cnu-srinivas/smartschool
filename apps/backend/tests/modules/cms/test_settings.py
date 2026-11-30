"""Front CMS settings (System Settings > Front CMS)."""

from __future__ import annotations

import httpx

from app.modules.cms.models import CmsMediaKind
from tests.modules.cms.conftest import API, CmsFactory, error_code

SETTINGS = f"{API}/cms/settings"


async def test_read_defaults_and_update(
    client: httpx.AsyncClient, superadmin_headers: dict[str, str], cms: CmsFactory
) -> None:
    res = await client.get(SETTINGS, headers=superadmin_headers)
    assert res.status_code == 200, res.text
    data = res.json()
    assert data["is_enabled"] is False
    assert data["module_enabled"] is True
    assert data["site_live"] is False
    assert data["home_sections"] == {
        "banners": True,
        "intro": True,
        "news": True,
        "events": True,
        "gallery": True,
    }

    favicon = await cms.media()
    body = {
        "is_enabled": True,
        "primary_color": "#0F766E",
        "favicon_media_id": favicon.id,
        "contact_email": "office@greenvalley.example.com",
        "footer_text": "© Green Valley",
        "map_embed_url": '<iframe src="https://www.google.com/maps/embed?pb=!1m18" '
        'width="600"></iframe>',
        "social_links": {"facebook": "https://facebook.com/school", "youtube": ""},
        "home_sections": {
            "banners": True,
            "intro": True,
            "news": False,
            "events": True,
            "gallery": True,
        },
    }
    updated = await client.put(SETTINGS, json=body, headers=superadmin_headers)
    assert updated.status_code == 200, updated.text
    data = updated.json()
    assert data["site_live"] is True
    assert data["primary_color"] == "#0f766e"
    assert data["favicon"]["id"] == favicon.id
    assert data["map_embed_url"] == "https://www.google.com/maps/embed?pb=!1m18"
    assert data["social_links"] == {"facebook": "https://facebook.com/school"}
    assert data["home_sections"]["news"] is False

    cleared = await client.put(
        SETTINGS, json={"footer_text": "", "favicon_media_id": None}, headers=superadmin_headers
    )
    assert cleared.json()["footer_text"] is None
    assert cleared.json()["favicon"] is None
    logs = await client.get(
        f"{API}/audit-logs", headers=superadmin_headers, params={"entity_type": "cms_settings"}
    )
    assert "update" in [row["action"] for row in logs.json()["items"]]


async def test_settings_validation(
    client: httpx.AsyncClient, superadmin_headers: dict[str, str], cms: CmsFactory
) -> None:
    for body in (
        {"primary_color": "blue"},
        {"map_embed_url": "https://evil.example.com/maps/embed?x"},
        {"map_embed_url": "http://www.google.com/maps/embed?pb=1"},
        {"map_embed_url": "<iframe src='javascript:alert(1)'></iframe>"},
        {"social_links": {"myspace": "https://myspace.com/x"}},
        {"social_links": {"facebook": "javascript:alert(1)"}},
        {"contact_email": "not-an-email"},
        {"home_sections": {"banners": True, "sidebar": True}},
        {"google_analytics": "<script></script>"},
    ):
        res = await client.put(SETTINGS, json=body, headers=superadmin_headers)
        assert res.status_code == 422, body
    document = await cms.media(kind=CmsMediaKind.DOCUMENT)
    res = await client.put(
        SETTINGS, json={"favicon_media_id": document.id}, headers=superadmin_headers
    )
    assert res.status_code == 422
    assert error_code(res) == "invalid_media"


async def test_settings_permissions(client: httpx.AsyncClient, headers_for) -> None:
    viewer = await headers_for("front_cms_setting:view")
    assert (await client.get(SETTINGS, headers=viewer)).status_code == 200
    denied = await client.put(SETTINGS, json={"is_enabled": True}, headers=viewer)
    assert denied.status_code == 403
    assert error_code(denied) == "permission_denied"
    assert (
        await client.get(SETTINGS, headers=await headers_for("cms_page:view"))
    ).status_code == 403
    editor = await headers_for("front_cms_setting:edit")
    assert (
        await client.put(SETTINGS, json={"is_enabled": True}, headers=editor)
    ).status_code == 200
