from __future__ import annotations

import httpx

from tests.core.test_storage import PNG_BYTES
from tests.factories import Factory

SETTINGS = "/api/v1/settings"


async def test_get_settings_requires_permission(client: httpx.AsyncClient, headers_for):
    assert (await client.get(SETTINGS)).status_code == 401
    assert (
        await client.get(SETTINGS, headers=await headers_for("student:view"))
    ).status_code == 403
    response = await client.get(SETTINGS, headers=await headers_for("general_setting:view"))
    assert response.status_code == 200
    body = response.json()
    assert body["name"]
    assert body["current_academic_year"]["name"]
    assert body["modules"]["student_information"] is True
    assert "fees" in body["student_portal"]


async def test_update_settings(client: httpx.AsyncClient, factory: Factory, headers_for):
    year = await factory.academic_year("2031-32")
    headers = await headers_for("general_setting:edit")
    response = await client.put(
        SETTINGS,
        headers=headers,
        json={
            "name": "Green Valley School",
            "currency_code": "inr",
            "currency_symbol": "₹",
            "timezone": "Asia/Kolkata",
            "date_format": "DD/MM/YYYY",
            "locale": "hi",
            "attendance_mode": "period",
            "current_academic_year_id": year.id,
            "extra": {"fees": {"lock_grace_period": 5}},
        },
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["name"] == "Green Valley School"
    assert body["currency_code"] == "INR"
    assert body["attendance_mode"] == "period"
    assert body["current_academic_year"] == {"id": year.id, "name": "2031-32"}
    assert body["extra"]["fees"] == {"lock_grace_period": 5}


async def test_update_settings_validation(client: httpx.AsyncClient, headers_for):
    headers = await headers_for("general_setting:edit")
    for payload in (
        {"timezone": "Mars/Olympus"},
        {"date_format": "%Y"},
        {"currency_code": "RUPEES"},
        {"unknown_field": 1},
        {"current_academic_year_id": 999999},
        {"name": None},
    ):
        response = await client.put(SETTINGS, headers=headers, json=payload)
        assert response.status_code == 422, payload
        assert response.json()["error"]["code"] == "validation_error"


async def test_view_permission_cannot_edit(client: httpx.AsyncClient, headers_for):
    response = await client.put(
        SETTINGS, headers=await headers_for("general_setting:view"), json={"name": "Hack"}
    )
    assert response.status_code == 403


async def test_module_toggles(client: httpx.AsyncClient, headers_for):
    url = f"{SETTINGS}/modules"
    general_only = await headers_for("general_setting:edit")
    assert (await client.put(url, headers=general_only, json={})).status_code == 403

    headers = await headers_for("module_setting:edit")
    response = await client.put(
        url,
        headers=headers,
        json={"modules": {"library": False}, "parent_portal": {"chat": False}},
    )
    assert response.status_code == 200
    assert response.json()["modules"]["library"] is False
    assert response.json()["parent_portal"]["chat"] is False

    core = await client.put(url, headers=headers, json={"modules": {"academics": False}})
    assert core.status_code == 422
    unknown = await client.put(url, headers=headers, json={"modules": {"bitcoin": True}})
    assert unknown.status_code == 422


async def test_public_settings_needs_no_auth(client: httpx.AsyncClient):
    response = await client.get(f"{SETTINGS}/public")
    assert response.status_code == 200
    body = response.json()
    assert set(body) >= {"name", "logo_url", "locale", "student_panel_login"}
    assert "extra" not in body


async def test_logo_upload_is_public(client: httpx.AsyncClient, headers_for):
    headers = await headers_for("general_setting:edit")
    response = await client.post(
        f"{SETTINGS}/logo", headers=headers, files={"file": ("logo.png", PNG_BYTES, "image/png")}
    )
    assert response.status_code == 200, response.text
    logo_url = response.json()["logo_url"]
    assert logo_url.startswith("http://testserver/api/v1/files/public/")
    image = await client.get(logo_url.removeprefix("http://testserver"))
    assert image.status_code == 200
    assert image.headers["content-type"] == "image/png"

    svg = await client.post(
        f"{SETTINGS}/logo",
        headers=headers,
        files={"file": ("logo.svg", b"<svg onload=alert(1)></svg>", "image/svg+xml")},
    )
    assert svg.status_code == 422
