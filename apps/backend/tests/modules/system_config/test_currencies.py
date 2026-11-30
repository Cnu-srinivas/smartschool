"""Currencies: seeding, base-currency rules, edits, the switcher list and conversion."""

from __future__ import annotations

from collections.abc import Callable
from decimal import Decimal
from typing import Any

import pytest
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import NotFound
from app.modules.system_config.currencies import convert_amount, convert_from_base
from app.modules.users.models import UserType
from tests.factories import Factory, auth_headers
from tests.modules.system_config.conftest import API


@pytest.mark.parametrize(
    ("amount", "rate", "places", "expected"),
    [
        ("100.00", "83.123456", 2, "8312.35"),
        ("1.005", "1", 2, "1.01"),  # half-up, not banker's rounding
        ("2500.00", "0.0125", 3, "31.250"),
        ("999.99", "151.5", 0, "151498"),
    ],
)
def test_convert_from_base(amount: str, rate: str, places: int, expected: str) -> None:
    assert convert_from_base(Decimal(amount), Decimal(rate), places) == Decimal(expected)


async def _base(client: AsyncClient, headers: dict[str, str]) -> dict[str, Any]:
    response = await client.get(
        f"{API}/currencies", headers=headers, params={"is_active": "true", "size": 200}
    )
    assert response.status_code == 200, response.text
    return next(c for c in response.json()["items"] if c["is_base"])


async def test_list_is_seeded_with_the_base_currency_active(
    client: AsyncClient, superadmin_headers: dict[str, str]
) -> None:
    response = await client.get(
        f"{API}/currencies", headers=superadmin_headers, params={"size": 100}
    )
    assert response.status_code == 200
    body = response.json()
    assert body["total"] >= 40
    codes = {c["code"] for c in body["items"]}
    assert {"USD", "EUR", "INR", "KWD", "JPY"} <= codes
    base = await _base(client, superadmin_headers)
    assert base["exchange_rate"] == "1.000000"
    assert base["is_active"] is True
    kwd = next(c for c in body["items"] if c["code"] == "KWD")
    assert kwd["decimal_places"] == 3
    search = await client.get(
        f"{API}/currencies", headers=superadmin_headers, params={"q": "rupee"}
    )
    assert {c["code"] for c in search.json()["items"]} >= {"INR", "PKR"}
    bad_sort = await client.get(
        f"{API}/currencies", headers=superadmin_headers, params={"sort": "x"}
    )
    assert bad_sort.status_code == 422


async def test_permissions(client: AsyncClient, headers_for: Callable[..., Any]) -> None:
    nobody = await headers_for()
    assert (await client.get(f"{API}/currencies", headers=nobody)).status_code == 403
    viewer = await headers_for("currency:view")
    listing = await client.get(f"{API}/currencies", headers=viewer)
    currency_id = listing.json()["items"][0]["id"]
    response = await client.patch(
        f"{API}/currencies/{currency_id}", headers=viewer, json={"is_active": True}
    )
    assert response.status_code == 403
    assert (await client.get(f"{API}/currencies/active", headers=nobody)).status_code == 403


async def test_edit_rate_and_activate(
    client: AsyncClient, headers_for: Callable[..., Any], superadmin_headers: dict[str, str]
) -> None:
    editor = await headers_for("currency:view", "currency:edit")
    listing = await client.get(f"{API}/currencies", headers=editor, params={"q": "EUR"})
    eur = next(c for c in listing.json()["items"] if c["code"] == "EUR")
    response = await client.patch(
        f"{API}/currencies/{eur['id']}",
        headers=editor,
        json={"exchange_rate": "0.912345", "is_active": True, "symbol_position": "after"},
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["exchange_rate"] == "0.912345"
    assert body["is_active"] is True
    assert body["symbol_position"] == "after"
    logs = await client.get(
        f"{API}/audit-logs",
        headers=superadmin_headers,
        params={"entity_type": "currency", "entity_id": str(eur["id"])},
    )
    assert logs.json()["total"] == 1


@pytest.mark.parametrize(
    "patch",
    [{"exchange_rate": "0"}, {"exchange_rate": "-1"}, {"decimal_places": 5}, {"symbol": ""}],
)
async def test_edit_validation(
    client: AsyncClient, superadmin_headers: dict[str, str], patch: dict[str, Any]
) -> None:
    listing = await client.get(f"{API}/currencies", headers=superadmin_headers, params={"q": "GBP"})
    gbp = listing.json()["items"][0]
    response = await client.patch(
        f"{API}/currencies/{gbp['id']}", headers=superadmin_headers, json=patch
    )
    assert response.status_code == 422


async def test_base_currency_is_fixed(
    client: AsyncClient, superadmin_headers: dict[str, str]
) -> None:
    base = await _base(client, superadmin_headers)
    rate = await client.patch(
        f"{API}/currencies/{base['id']}", headers=superadmin_headers, json={"exchange_rate": "2"}
    )
    assert rate.status_code == 422
    assert rate.json()["error"]["code"] == "base_currency_rate"
    inactive = await client.patch(
        f"{API}/currencies/{base['id']}", headers=superadmin_headers, json={"is_active": False}
    )
    assert inactive.json()["error"]["code"] == "base_currency_inactive"
    symbol = await client.patch(
        f"{API}/currencies/{base['id']}", headers=superadmin_headers, json={"symbol": "US$"}
    )
    assert symbol.status_code == 200
    assert (
        await client.get(f"{API}/currencies/999999", headers=superadmin_headers)
    ).status_code == 404


async def test_active_list_for_switcher_and_conversion(
    client: AsyncClient,
    headers_for: Callable[..., Any],
    superadmin_headers: dict[str, str],
    factory: Factory,
    db: AsyncSession,
) -> None:
    listing = await client.get(f"{API}/currencies", headers=superadmin_headers, params={"q": "INR"})
    inr = next(c for c in listing.json()["items"] if c["code"] == "INR")
    await client.patch(
        f"{API}/currencies/{inr['id']}",
        headers=superadmin_headers,
        json={"exchange_rate": "83.5", "is_active": True},
    )
    switcher = await headers_for("currency_switcher:view")
    response = await client.get(f"{API}/currencies/active", headers=switcher)
    assert response.status_code == 200
    body = response.json()
    assert body["base"]["is_base"] is True
    assert "INR" in {c["code"] for c in body["items"]}
    student = await factory.user(user_type=UserType.STUDENT, student=await factory.student())
    portal = await client.get(f"{API}/currencies/active", headers=auth_headers(student))
    assert portal.status_code == 200

    assert await convert_amount(db, Decimal("10.00"), "INR") == Decimal("835.00")
    base_code = body["base"]["code"]
    assert await convert_amount(db, Decimal("10.00"), base_code) == Decimal("10.00")
    with pytest.raises(NotFound):
        await convert_amount(db, Decimal("1"), "XAF")
