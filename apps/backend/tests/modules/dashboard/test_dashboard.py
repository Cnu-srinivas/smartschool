from __future__ import annotations

import httpx
import pytest
from sqlalchemy import select

from app.modules.dashboard import registry
from app.modules.settings.models import SchoolSettings
from app.modules.users.models import UserType
from tests.factories import Factory, auth_headers

URL = "/api/v1/dashboard/widgets"


async def _widgets(client, headers, **params):
    response = await client.get(URL, headers=headers, params=params)
    assert response.status_code == 200, response.text
    return {w["key"]: w for w in response.json()["widgets"]}


async def test_widgets_filtered_by_permission(client: httpx.AsyncClient, headers_for):
    assert await _widgets(client, await headers_for()) == {}
    widgets = await _widgets(client, await headers_for("student_count_widget:view"))
    assert set(widgets) == {"student_count_widget"}
    assert widgets["student_count_widget"]["kind"] == "stat"


async def test_superadmin_sees_all_builtins(client: httpx.AsyncClient, superadmin_headers):
    widgets = await _widgets(client, superadmin_headers)
    assert {"student_count_widget", "student_head_count_widget", "staff_role_count_widget"} <= set(
        widgets
    )


async def test_counts(client: httpx.AsyncClient, headers_for, factory: Factory):
    cs = await factory.class_section("Grade 9")
    for _ in range(3):
        await factory.enrollment(await factory.student(), class_section=cs)
    inactive = await factory.student(is_active=False)
    await factory.enrollment(inactive, class_section=cs)
    role = await factory.role(name="Librarians Z")
    await factory.user(role=role)
    await factory.user(role=role)
    headers = await headers_for(
        "student_count_widget:view",
        "student_head_count_widget:view",
        "staff_role_count_widget:view",
    )
    widgets = await _widgets(client, headers)
    assert widgets["student_count_widget"]["data"]["value"] == 3
    by_class = {
        s["label"]: s["value"] for s in widgets["student_head_count_widget"]["data"]["series"]
    }
    assert by_class["Grade 9"] == 3
    by_role = {s["label"]: s["value"] for s in widgets["staff_role_count_widget"]["data"]["series"]}
    assert by_role["Librarians Z"] == 2
    only = await _widgets(client, headers, keys=["student_count_widget"])
    assert set(only) == {"student_count_widget"}


async def test_portal_users_denied(client: httpx.AsyncClient, factory: Factory):
    student = await factory.user(user_type=UserType.STUDENT)
    response = await client.get(URL, headers=auth_headers(student))
    assert response.status_code == 403


async def test_registry_plugins_module_toggle_and_errors(
    client: httpx.AsyncClient, superadmin_headers, db, monkeypatch: pytest.MonkeyPatch
):
    # Work on a copy of the registry so the real providers for these keys (front office,
    # library) are shadowed here and restored afterwards for the rest of the suite.
    registry.load_widget_modules()
    patched = dict(registry._REGISTRY)
    for key in ("enquiry_overview_widget", "library_overview_widget", "converted_leads_widget"):
        patched.pop(key, None)
    monkeypatch.setattr(registry, "_REGISTRY", patched)

    @registry.register_widget("enquiry_overview_widget", title="Expense", module="expense")
    async def expense(db, ctx):
        return {"value": "10.00", "format": "money"}

    @registry.register_widget("library_overview_widget", title="Library")
    async def broken(db, ctx):
        raise RuntimeError("boom")

    @registry.register_widget("converted_leads_widget", title="Leads")
    async def hidden(db, ctx):
        return None

    widgets = await _widgets(client, superadmin_headers)
    assert widgets["enquiry_overview_widget"]["data"] == {"value": "10.00", "format": "money"}
    assert widgets["library_overview_widget"]["error"] == "RuntimeError"
    assert "converted_leads_widget" not in widgets
    settings = (await db.execute(select(SchoolSettings))).scalar_one()
    settings.modules = {**(settings.modules or {}), "expense": False}
    await db.flush()
    assert "enquiry_overview_widget" not in await _widgets(client, superadmin_headers)


def test_register_rejects_non_widget_keys():
    with pytest.raises(RuntimeError):
        registry.register_widget("student", title="x")
    with pytest.raises(RuntimeError):
        registry.register_widget("nope_widget", title="x")
