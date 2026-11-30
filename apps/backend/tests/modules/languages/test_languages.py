"""Languages: CRUD rules, default language, public endpoints, overrides and preferences."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

import pytest
from httpx import AsyncClient

from app.modules.languages.service import nest_overrides
from app.modules.users.models import UserType
from tests.factories import Factory, auth_headers

API = "/api/v1"


async def _language(client: AsyncClient, headers: dict[str, str], code: str) -> dict[str, Any]:
    response = await client.get(f"{API}/languages", headers=headers, params={"size": 200})
    assert response.status_code == 200, response.text
    return next(item for item in response.json()["items"] if item["code"] == code)


async def _custom(
    client: AsyncClient, headers: dict[str, str], code: str = "fr", **extra: Any
) -> dict[str, Any]:
    response = await client.post(
        f"{API}/languages",
        headers=headers,
        json={"code": code, "name": "French", "native_name": "Français", **extra},
    )
    assert response.status_code == 201, response.text
    return response.json()


def test_nest_overrides() -> None:
    class Row:
        def __init__(self, namespace: str, key: str, value: str) -> None:
            self.namespace, self.key, self.value = namespace, key, value

    rows = [
        Row("nav", "items.users", "Members"),
        Row("nav", "title", "Menu"),
        Row("common", "save", "Keep"),
    ]
    assert nest_overrides(rows) == {  # type: ignore[arg-type]
        "nav": {"items": {"users": "Members"}, "title": "Menu"},
        "common": {"save": "Keep"},
    }


async def test_bundled_languages_are_seeded(
    client: AsyncClient, superadmin_headers: dict[str, str]
) -> None:
    en = await _language(client, superadmin_headers, "en")
    ar = await _language(client, superadmin_headers, "ar")
    assert en["is_builtin"] is True
    assert en["is_default"] is True
    assert ar["is_rtl"] is True
    assert ar["is_enabled"] is True


async def test_permissions(client: AsyncClient, headers_for: Callable[..., Any]) -> None:
    nobody = await headers_for()
    assert (await client.get(f"{API}/languages", headers=nobody)).status_code == 403
    viewer = await headers_for("language:view")
    create = await client.post(
        f"{API}/languages", headers=viewer, json={"code": "fr", "name": "French"}
    )
    assert create.status_code == 403
    en = await _language(client, viewer, "en")
    patch = await client.patch(f"{API}/languages/{en['id']}", headers=viewer, json={"name": "E"})
    assert patch.status_code == 403
    default = await client.put(f"{API}/languages/default", headers=viewer, json={"code": "ar"})
    assert default.status_code == 403
    override = await client.put(
        f"{API}/languages/{en['id']}/overrides",
        headers=viewer,
        json={"namespace": "common", "key": "save", "value": "Keep"},
    )
    assert override.status_code == 403
    adder = await headers_for("language:view", "language:add")
    fr = await _custom(client, adder)
    delete = await client.delete(f"{API}/languages/{fr['id']}", headers=adder)
    assert delete.status_code == 403


async def test_create_validate_and_delete_custom_language(
    client: AsyncClient, superadmin_headers: dict[str, str]
) -> None:
    fr = await _custom(client, superadmin_headers)
    assert fr["is_builtin"] is False
    assert fr["is_default"] is False
    duplicate = await client.post(
        f"{API}/languages", headers=superadmin_headers, json={"code": "FR", "name": "x"}
    )
    assert duplicate.status_code == 422  # code must be lower-case
    again = await client.post(
        f"{API}/languages", headers=superadmin_headers, json={"code": "fr", "name": "x"}
    )
    assert again.status_code == 409
    bad = await client.post(
        f"{API}/languages", headers=superadmin_headers, json={"code": "french!", "name": "x"}
    )
    assert bad.status_code == 422
    deleted = await client.delete(f"{API}/languages/{fr['id']}", headers=superadmin_headers)
    assert deleted.status_code == 204
    logs = await client.get(
        f"{API}/audit-logs", headers=superadmin_headers, params={"entity_type": "language"}
    )
    assert logs.json()["total"] == 2


async def test_delete_rules(client: AsyncClient, superadmin_headers: dict[str, str]) -> None:
    en = await _language(client, superadmin_headers, "en")
    builtin = await client.delete(f"{API}/languages/{en['id']}", headers=superadmin_headers)
    assert builtin.status_code == 409
    fr = await _custom(client, superadmin_headers)
    await client.put(
        f"{API}/languages/{fr['id']}/overrides",
        headers=superadmin_headers,
        json={"namespace": "common", "key": "save", "value": "Enregistrer"},
    )
    referenced = await client.delete(f"{API}/languages/{fr['id']}", headers=superadmin_headers)
    assert referenced.status_code == 409
    cleared = await client.delete(
        f"{API}/languages/{fr['id']}/overrides", headers=superadmin_headers
    )
    assert cleared.status_code == 200
    assert (
        await client.delete(f"{API}/languages/{fr['id']}", headers=superadmin_headers)
    ).status_code == 204


async def test_default_language_rules(
    client: AsyncClient, superadmin_headers: dict[str, str]
) -> None:
    fr = await _custom(client, superadmin_headers, is_rtl=False)
    response = await client.put(
        f"{API}/languages/default", headers=superadmin_headers, json={"code": "ar"}
    )
    assert response.status_code == 200, response.text
    assert response.json()["is_default"] is True
    settings = await client.get(f"{API}/settings", headers=superadmin_headers)
    assert settings.json()["locale"] == "ar"
    assert settings.json()["is_rtl"] is True
    ar = await _language(client, superadmin_headers, "ar")
    disable = await client.patch(
        f"{API}/languages/{ar['id']}", headers=superadmin_headers, json={"is_enabled": False}
    )
    assert disable.status_code == 422
    assert disable.json()["error"]["code"] == "default_language"
    # Turning RTL off on the default language follows into the school settings.
    await client.patch(
        f"{API}/languages/{ar['id']}", headers=superadmin_headers, json={"is_rtl": False}
    )
    assert (await client.get(f"{API}/settings", headers=superadmin_headers)).json()[
        "is_rtl"
    ] is False
    await client.patch(
        f"{API}/languages/{fr['id']}", headers=superadmin_headers, json={"is_enabled": False}
    )
    not_enabled = await client.put(
        f"{API}/languages/default", headers=superadmin_headers, json={"code": "fr"}
    )
    assert not_enabled.status_code == 422
    assert not_enabled.json()["error"]["code"] == "language_not_enabled"


async def test_public_enabled_list(client: AsyncClient, superadmin_headers: dict[str, str]) -> None:
    fr = await _custom(client, superadmin_headers)
    await client.patch(
        f"{API}/languages/{fr['id']}", headers=superadmin_headers, json={"is_enabled": False}
    )
    response = await client.get(f"{API}/languages/enabled")
    assert response.status_code == 200
    assert "max-age" in response.headers["cache-control"]
    body = response.json()
    assert body["default"] == "en"
    codes = [item["code"] for item in body["items"]]
    assert "en" in codes
    assert "ar" in codes
    assert "fr" not in codes


async def test_overrides_and_public_messages(
    client: AsyncClient, superadmin_headers: dict[str, str]
) -> None:
    ar = await _language(client, superadmin_headers, "ar")
    url = f"{API}/languages/{ar['id']}/overrides"
    first = await client.put(
        url,
        headers=superadmin_headers,
        json={"namespace": "nav", "key": "items.users", "value": "الأعضاء"},
    )
    assert first.status_code == 200, first.text
    updated = await client.put(
        url,
        headers=superadmin_headers,
        json={"namespace": "nav", "key": "items.users", "value": "المستخدمون"},
    )
    assert updated.json()["id"] == first.json()["id"]
    await client.put(
        url,
        headers=superadmin_headers,
        json={
            "namespace": "common",
            "key": "items_count",
            "value": "{count, plural, other {# عنصر}}",
        },
    )
    listing = await client.get(url, headers=superadmin_headers, params={"namespace": "nav"})
    assert listing.json()["total"] == 1
    search = await client.get(url, headers=superadmin_headers, params={"q": "items"})
    assert search.json()["total"] == 2

    public = await client.get(f"{API}/languages/ar/messages")
    assert public.status_code == 200
    assert public.json()["messages"]["nav"] == {"items": {"users": "المستخدمون"}}
    etag = public.headers["etag"]
    cached = await client.get(f"{API}/languages/ar/messages", headers={"If-None-Match": etag})
    assert cached.status_code == 304
    assert (await client.get(f"{API}/languages/xx/messages")).status_code == 404

    override_id = first.json()["id"]
    reverted = await client.delete(f"{url}/{override_id}", headers=superadmin_headers)
    assert reverted.status_code == 204
    changed = await client.get(f"{API}/languages/ar/messages", headers={"If-None-Match": etag})
    assert changed.status_code == 200
    assert "nav" not in changed.json()["messages"]


@pytest.mark.parametrize(
    ("body", "status"),
    [
        ({"namespace": "nav", "key": "items", "value": "x"}, 409),  # parent of items.users
        ({"namespace": "nav", "key": "items.users.deep", "value": "x"}, 409),  # child
        ({"namespace": "1nav", "key": "a", "value": "x"}, 422),
        ({"namespace": "nav", "key": "a..b", "value": "x"}, 422),
        ({"namespace": "nav", "key": "a", "value": "Hello {name"}, 422),
        ({"namespace": "nav", "key": "a", "value": ""}, 422),
    ],
)
async def test_override_validation(
    client: AsyncClient, superadmin_headers: dict[str, str], body: dict[str, str], status: int
) -> None:
    ar = await _language(client, superadmin_headers, "ar")
    url = f"{API}/languages/{ar['id']}/overrides"
    await client.put(
        url,
        headers=superadmin_headers,
        json={"namespace": "nav", "key": "items.users", "value": "u"},
    )
    response = await client.put(url, headers=superadmin_headers, json=body)
    assert response.status_code == status, response.text


async def test_user_preference(
    client: AsyncClient, headers_for: Callable[..., Any], factory: Factory
) -> None:
    switcher = await headers_for("language_switcher:view")
    me = await client.get(f"{API}/languages/me", headers=switcher)
    assert me.json() == {"locale": None, "effective": "en", "can_change": True}
    chosen = await client.put(f"{API}/languages/me", headers=switcher, json={"locale": "ar"})
    assert chosen.status_code == 200, chosen.text
    assert chosen.json()["effective"] == "ar"
    not_enabled = await client.put(f"{API}/languages/me", headers=switcher, json={"locale": "zz"})
    assert not_enabled.status_code == 422
    cleared = await client.put(f"{API}/languages/me", headers=switcher, json={"locale": None})
    assert cleared.json()["locale"] is None

    staff = await headers_for()
    assert (await client.get(f"{API}/languages/me", headers=staff)).json()["can_change"] is False
    denied = await client.put(f"{API}/languages/me", headers=staff, json={"locale": "ar"})
    assert denied.status_code == 403

    parent = await factory.user(user_type=UserType.PARENT, guardian=await factory.guardian())
    portal = await client.put(
        f"{API}/languages/me", headers=auth_headers(parent), json={"locale": "ar"}
    )
    assert portal.status_code == 200
    assert (await client.get(f"{API}/languages/me")).status_code == 401
