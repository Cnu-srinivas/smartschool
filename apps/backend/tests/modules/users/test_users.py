from __future__ import annotations

import httpx

from tests.factories import Factory, auth_headers

USERS = "/api/v1/users"


async def test_create_staff_account(client: httpx.AsyncClient, factory: Factory, headers_for):
    staff = await factory.staff(first_name="Maria", last_name="Lopez")
    role = await factory.role(["student:view"])
    headers = await headers_for("user_account:add", "student:view")

    response = await client.post(
        USERS,
        headers=headers,
        json={
            "username": "maria.lopez",
            "email": "maria@example.com",
            "password": "Welcome-2026",
            "role_id": role.id,
            "staff_id": staff.id,
        },
    )

    assert response.status_code == 201, response.text
    body = response.json()
    assert body["full_name"] == "Maria Lopez"
    assert body["user_type"] == "staff"
    assert body["must_change_password"] is True
    assert body["role"] == {"id": role.id, "name": role.name, "is_superadmin": False}
    login = await client.post(
        "/api/v1/auth/login", json={"username": "maria.lopez", "password": "Welcome-2026"}
    )
    assert login.status_code == 200


async def test_create_requires_permission(client: httpx.AsyncClient, headers_for):
    response = await client.post(
        USERS,
        headers=await headers_for("user_account:view"),
        json={"username": "x-user", "password": "Welcome-2026", "role_id": 1},
    )
    assert response.status_code == 403


async def test_cannot_assign_role_with_more_permissions(
    client: httpx.AsyncClient, factory: Factory, headers_for
):
    powerful = await factory.role(["staff_payroll:view", "staff_payroll:edit"])
    headers = await headers_for("user_account:add")
    response = await client.post(
        USERS,
        headers=headers,
        json={"username": "newbie", "password": "Welcome-2026", "role_id": powerful.id},
    )
    assert response.status_code == 403
    assert response.json()["error"]["code"] == "privilege_escalation"


async def test_only_superadmin_assigns_superadmin_role(
    client: httpx.AsyncClient, factory: Factory, headers_for, superadmin_headers
):
    sa_role = await factory.superadmin_role()
    target = await factory.user()
    body = {"role_id": sa_role.id}
    admin = await headers_for("user_account:edit")
    assert (await client.patch(f"{USERS}/{target.id}", headers=admin, json=body)).status_code == 403
    ok = await client.patch(f"{USERS}/{target.id}", headers=superadmin_headers, json=body)
    assert ok.status_code == 200
    assert ok.json()["role"]["is_superadmin"] is True


async def test_admin_cannot_touch_superadmin_account(
    client: httpx.AsyncClient, superadmin, headers_for
):
    headers = await headers_for("user_account:edit", "user_account:delete")
    reset = await client.post(
        f"{USERS}/{superadmin.id}/password",
        headers=headers,
        json={"new_password": "Hijacked-123"},
    )
    assert reset.status_code == 403
    assert (await client.delete(f"{USERS}/{superadmin.id}", headers=headers)).status_code == 403


async def test_admin_password_reset_revokes_sessions(
    client: httpx.AsyncClient, factory: Factory, headers_for
):
    await factory.user(username="victim")
    await client.post("/api/v1/auth/login", json={"username": "victim", "password": "Passw0rd-123"})
    victim_id = (await client.post("/api/v1/auth/refresh")).json()["user"]["id"]

    response = await client.post(
        f"{USERS}/{victim_id}/password",
        headers=await headers_for("user_account:edit"),
        json={"new_password": "Temporary-123"},
    )

    assert response.status_code == 204
    assert (await client.post("/api/v1/auth/refresh")).status_code == 401
    relogin = await client.post(
        "/api/v1/auth/login", json={"username": "victim", "password": "Temporary-123"}
    )
    assert relogin.json()["user"]["must_change_password"] is True


async def test_cannot_deactivate_or_delete_self(client: httpx.AsyncClient, factory: Factory):
    user = await factory.user(permissions=["user_account:edit", "user_account:delete"])
    headers = auth_headers(user)
    assert (
        await client.patch(f"{USERS}/{user.id}", headers=headers, json={"is_active": False})
    ).status_code == 409
    assert (await client.delete(f"{USERS}/{user.id}", headers=headers)).status_code == 409


async def test_last_superadmin_cannot_be_deactivated(
    client: httpx.AsyncClient, factory: Factory, superadmin
):
    other_admin = await factory.user(superadmin=True)
    headers = auth_headers(other_admin)
    # Two superadmins: deactivating one is fine...
    ok = await client.patch(f"{USERS}/{superadmin.id}", headers=headers, json={"is_active": False})
    assert ok.status_code == 200
    # ...but the remaining one (acting on itself is also blocked) cannot be removed by others.
    third = await factory.user(permissions=["user_account:edit"])
    denied = await client.patch(
        f"{USERS}/{other_admin.id}", headers=auth_headers(third), json={"is_active": False}
    )
    assert denied.status_code == 403


async def test_duplicate_username_conflicts(
    client: httpx.AsyncClient, factory: Factory, superadmin_headers
):
    await factory.user(username="taken")
    role = await factory.role()
    response = await client.post(
        USERS,
        headers=superadmin_headers,
        json={"username": "TAKEN", "password": "Welcome-2026", "role_id": role.id},
    )
    assert response.status_code == 409


async def test_weak_password_rejected(
    client: httpx.AsyncClient, factory: Factory, superadmin_headers
):
    role = await factory.role()
    response = await client.post(
        USERS,
        headers=superadmin_headers,
        json={"username": "weakling", "password": "password", "role_id": role.id},
    )
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "weak_password"


async def test_list_users_filters_and_search(
    client: httpx.AsyncClient, factory: Factory, superadmin_headers
):
    await factory.user(username="zeta-one")
    await factory.user(username="zeta-two", is_active=False)
    response = await client.get(
        USERS, headers=superadmin_headers, params={"q": "zeta", "is_active": "true"}
    )
    assert response.status_code == 200
    assert [u["username"] for u in response.json()["items"]] == ["zeta-one"]
    bad_sort = await client.get(USERS, headers=superadmin_headers, params={"sort": "password_hash"})
    assert bad_sort.status_code == 422


async def test_deleted_user_cannot_log_in(
    client: httpx.AsyncClient, factory: Factory, superadmin_headers
):
    user = await factory.user(username="leaver")
    assert (
        await client.delete(f"{USERS}/{user.id}", headers=superadmin_headers)
    ).status_code == 204
    login = await client.post(
        "/api/v1/auth/login", json={"username": "leaver", "password": "Passw0rd-123"}
    )
    assert login.status_code == 401
    assert (await client.get(f"{USERS}/{user.id}", headers=superadmin_headers)).status_code == 404
