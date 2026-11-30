from __future__ import annotations

import httpx

from tests.factories import Factory

URL = "/api/v1/audit-logs"


async def test_mutations_are_audited(client: httpx.AsyncClient, factory: Factory, superadmin):
    from tests.factories import auth_headers

    headers = auth_headers(superadmin)
    created = await client.post(
        "/api/v1/roles", headers=headers, json={"name": "Audited", "permissions": ["exam:view"]}
    )
    role_id = created.json()["id"]
    await client.patch(f"/api/v1/roles/{role_id}", headers=headers, json={"description": "d"})

    response = await client.get(
        URL, headers=headers, params={"entity_type": "role", "entity_id": str(role_id)}
    )

    assert response.status_code == 200
    items = response.json()["items"]
    assert [i["action"] for i in items] == ["update", "create"]
    assert items[0]["actor_user_id"] == superadmin.id
    assert items[0]["actor_label"] == superadmin.username
    assert items[0]["changes"] == {"description": {"from": None, "to": "d"}}
    assert items[0]["ip_address"] == "203.0.113.10"
    assert items[0]["request_id"]


async def test_failed_login_is_audited_without_password(
    client: httpx.AsyncClient, superadmin_headers
):
    await client.post("/api/v1/auth/login", json={"username": "mallory", "password": "Secret-1"})
    response = await client.get(URL, headers=superadmin_headers, params={"action": "login_failed"})
    entry = response.json()["items"][0]
    assert entry["changes"] == {"username": "mallory"}
    assert "Secret-1" not in response.text


async def test_audit_requires_permission_and_has_no_delete(
    client: httpx.AsyncClient, headers_for, superadmin_headers
):
    assert (await client.get(URL, headers=await headers_for("student:view"))).status_code == 403
    assert (await client.get(URL, headers=await headers_for("audit_log:view"))).status_code == 200
    listing = (await client.get(URL, headers=superadmin_headers)).json()
    if listing["items"]:
        log_id = listing["items"][0]["id"]
        response = await client.delete(f"{URL}/{log_id}", headers=superadmin_headers)
        assert response.status_code == 405


async def test_sensitive_values_are_redacted():
    from app.core.audit import redact

    assert redact({"password": "x", "api_token": "y", "name": "n"}) == {
        "password": "***",
        "api_token": "***",
        "name": "n",
    }
