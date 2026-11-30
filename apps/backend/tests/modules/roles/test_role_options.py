"""F3: light role list for pickers/filters (role:view or user_account:view)."""

from __future__ import annotations

import httpx

from tests.factories import Factory

URL = "/api/v1/roles/options"


async def test_role_options_for_user_account_viewers(
    client: httpx.AsyncClient, headers_for, factory: Factory
):
    await factory.role(name="Zeta role", is_active=False)
    headers = await headers_for("user_account:view")
    response = await client.get(URL, params={"q": "zeta"}, headers=headers)
    assert response.status_code == 200, response.text
    (item,) = response.json()["items"]
    assert set(item) == {"id", "name", "is_superadmin"}
    active = await client.get(URL, params={"q": "zeta", "active_only": True}, headers=headers)
    assert active.json()["items"] == []
    # the full list (with permissions) still needs role:view
    assert (await client.get("/api/v1/roles", headers=headers)).status_code == 403
    assert (await client.get(URL, headers=await headers_for("role:view"))).status_code == 200
    assert (await client.get(URL, headers=await headers_for())).status_code == 403


async def test_create_staff_account_and_change_role(
    client: httpx.AsyncClient, headers_for, factory: Factory
):
    """The backend flows the Users page now wires (create account, change role)."""
    role = await factory.role(["student:view"], name="Clerk X")
    new_role = await factory.role(["student:view"], name="Clerk Y")
    staff = await factory.staff()
    headers = await headers_for(
        "user_account:view", "user_account:add", "user_account:edit", "student:view"
    )
    created = await client.post(
        "/api/v1/users",
        json={"username": "clerk.x", "password": "Clerk-Pass-123", "role_id": role.id,
              "staff_id": staff.id},
        headers=headers,
    )  # fmt: skip
    assert created.status_code == 201, created.text
    uid = created.json()["id"]
    changed = await client.patch(f"/api/v1/users/{uid}", json={"role_id": new_role.id},
                                 headers=headers)  # fmt: skip
    assert changed.json()["role"]["name"] == "Clerk Y"
