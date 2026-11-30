"""F1 (public feature flags) and F2 (GET /settings/modules for module_setting:view)."""

from __future__ import annotations

import httpx

SETTINGS = "/api/v1/settings"


async def test_public_settings_expose_feature_flags(client: httpx.AsyncClient):
    body = (await client.get(f"{SETTINGS}/public")).json()
    assert body["attendance_mode"] in ("daily", "period")
    assert body["week_start_day"] in range(7)
    assert body["modules"]["student_information"] is True
    assert "notice_board" in body["student_portal"]
    assert "fees" in body["parent_portal"]
    assert {"currency_code", "currency_symbol", "currency_position", "date_format"} <= set(body)
    assert not {"extra", "email", "phone", "address", "current_academic_year"} & set(body)


async def test_module_settings_readable_with_module_setting_view(
    client: httpx.AsyncClient, headers_for
):
    headers = await headers_for("module_setting:view")
    response = await client.get(f"{SETTINGS}/modules", headers=headers)
    assert response.status_code == 200, response.text
    body = response.json()
    assert set(body) == {"modules", "student_portal", "parent_portal", "updated_at"}
    assert body["modules"]["system_settings"] is True
    # the full settings stay behind general_setting:view
    assert (await client.get(SETTINGS, headers=headers)).status_code == 403
    denied = await client.get(f"{SETTINGS}/modules", headers=await headers_for())
    assert denied.status_code == 403


async def test_week_start_day_is_monday_based(client: httpx.AsyncClient, headers_for):
    """0 = Monday ... 6 = Sunday (Python weekday numbering), same as the frontend."""
    headers = await headers_for("general_setting:view", "general_setting:edit")
    ok = await client.put(SETTINGS, json={"week_start_day": 6}, headers=headers)
    assert ok.json()["week_start_day"] == 6
    bad = await client.put(SETTINGS, json={"week_start_day": 7}, headers=headers)
    assert bad.status_code == 422
