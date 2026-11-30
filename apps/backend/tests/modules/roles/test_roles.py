from __future__ import annotations

import httpx

from app.core.permissions import all_permission_keys
from tests.factories import Factory, auth_headers

ROLES = "/api/v1/roles"


async def test_list_roles_requires_permission(client: httpx.AsyncClient, headers_for):
    denied = await client.get(ROLES, headers=await headers_for("student:view"))
    assert denied.status_code == 403
    assert denied.json()["error"] == {
        "code": "permission_denied",
        "message": "You do not have permission to perform this action",
        "details": {"required": "role:view"},
    }
    allowed = await client.get(ROLES, headers=await headers_for("role:view"))
    assert allowed.status_code == 200
    body = allowed.json()
    assert {"items", "total", "page", "size", "pages"} <= set(body)
    names = {r["name"] for r in body["items"]}
    assert {"Super Admin", "Admin", "Teacher"} <= names


async def test_permission_catalog(client: httpx.AsyncClient, headers_for):
    response = await client.get("/api/v1/permissions", headers=await headers_for("role:view"))
    assert response.status_code == 200
    keys = {k for m in response.json() for r in m["resources"] for k in r["permissions"]}
    assert keys == set(all_permission_keys())


async def test_superadmin_can_create_role_with_any_permission(
    client: httpx.AsyncClient, superadmin_headers
):
    response = await client.post(
        ROLES,
        headers=superadmin_headers,
        json={"name": "Exam Cell", "permissions": ["exam:view", "exam:add", "staff:view"]},
    )
    assert response.status_code == 201
    body = response.json()
    assert body["permissions"] == ["exam:add", "exam:view", "staff:view"]
    assert body["is_system"] is False


async def test_create_role_rejects_unknown_permissions(
    client: httpx.AsyncClient, superadmin_headers
):
    response = await client.post(
        ROLES, headers=superadmin_headers, json={"name": "Bad", "permissions": ["nope:view"]}
    )
    assert response.status_code == 422
    assert response.json()["error"]["details"] == {"unknown": ["nope:view"]}


async def test_cannot_grant_permissions_you_do_not_hold(client: httpx.AsyncClient, headers_for):
    headers = await headers_for("role:add", "role:edit", "role:view", "student:view")
    response = await client.post(
        ROLES,
        headers=headers,
        json={"name": "Sneaky", "permissions": ["student:view", "staff_payroll:view"]},
    )
    assert response.status_code == 403
    assert response.json()["error"]["code"] == "privilege_escalation"
    assert response.json()["error"]["details"] == {"permissions": ["staff_payroll:view"]}

    ok = await client.post(
        ROLES, headers=headers, json={"name": "Fine", "permissions": ["student:view"]}
    )
    assert ok.status_code == 201


async def test_cannot_escalate_own_role(client: httpx.AsyncClient, factory: Factory):
    role = await factory.role(["role:edit", "role:view"])
    user = await factory.user(role=role)
    response = await client.put(
        f"{ROLES}/{role.id}/permissions",
        headers=auth_headers(user),
        json={"permissions": ["role:edit", "role:view", "user_account:edit"]},
    )
    assert response.status_code == 403


async def test_cannot_revoke_permissions_you_do_not_hold(
    client: httpx.AsyncClient, factory: Factory, headers_for
):
    target = await factory.role(["staff:view", "student:view"])
    headers = await headers_for("role:edit", "student:view")
    response = await client.put(
        f"{ROLES}/{target.id}/permissions",
        headers=headers,
        json={"permissions": ["staff:view"]},  # removes student:view (held) -> ok
    )
    assert response.status_code == 200
    response = await client.put(
        f"{ROLES}/{target.id}/permissions",
        headers=headers,
        json={"permissions": []},  # removes staff:view (not held) -> denied
    )
    assert response.status_code == 403


async def test_superadmin_role_is_immutable(
    client: httpx.AsyncClient, factory: Factory, superadmin_headers
):
    role = await factory.superadmin_role()
    for method, url, body in [
        ("PATCH", f"{ROLES}/{role.id}", {"description": "x"}),
        ("PUT", f"{ROLES}/{role.id}/permissions", {"permissions": []}),
        ("DELETE", f"{ROLES}/{role.id}", None),
    ]:
        response = await client.request(method, url, headers=superadmin_headers, json=body)
        assert response.status_code == 403, (method, response.text)
        assert response.json()["error"]["code"] == "role_protected"


async def test_delete_role_in_use_is_refused(
    client: httpx.AsyncClient, factory: Factory, superadmin_headers
):
    role = await factory.role(["student:view"])
    await factory.user(role=role)
    response = await client.delete(f"{ROLES}/{role.id}", headers=superadmin_headers)
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "in_use"

    unused = await factory.role()
    assert (
        await client.delete(f"{ROLES}/{unused.id}", headers=superadmin_headers)
    ).status_code == 204
    assert (await client.get(f"{ROLES}/{unused.id}", headers=superadmin_headers)).status_code == 404


async def test_duplicate_role_name_conflicts(client: httpx.AsyncClient, superadmin_headers):
    response = await client.post(ROLES, headers=superadmin_headers, json={"name": "teacher"})
    assert response.status_code == 409


async def test_role_changes_apply_immediately(client: httpx.AsyncClient, factory: Factory):
    role = await factory.role(["role:view"])
    user = await factory.user(role=role)
    headers = auth_headers(user)
    assert (await client.get("/api/v1/audit-logs", headers=headers)).status_code == 403
    superadmin = await factory.user(superadmin=True)
    await client.put(
        f"{ROLES}/{role.id}/permissions",
        headers=auth_headers(superadmin),
        json={"permissions": ["role:view", "audit_log:view"]},
    )
    assert (await client.get("/api/v1/audit-logs", headers=headers)).status_code == 200


async def test_portal_users_never_pass_staff_permissions(
    client: httpx.AsyncClient, factory: Factory
):
    from app.modules.users.models import UserType

    student = await factory.user(user_type=UserType.STUDENT)
    assert (await client.get(ROLES, headers=auth_headers(student))).status_code == 403
