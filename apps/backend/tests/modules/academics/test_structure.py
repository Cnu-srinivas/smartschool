"""Classes, sections, class-sections and subjects."""

from __future__ import annotations

import httpx

from tests.factories import Factory

API = "/api/v1"


async def _section(client: httpx.AsyncClient, headers: dict[str, str], name: str) -> int:
    response = await client.post(f"{API}/sections", headers=headers, json={"name": name})
    assert response.status_code == 201, response.text
    return response.json()["id"]


async def test_section_crud_and_uniqueness(client: httpx.AsyncClient, superadmin_headers):
    sid = await _section(client, superadmin_headers, "Zeta")
    dup = await client.post(f"{API}/sections", headers=superadmin_headers, json={"name": "zeta"})
    assert dup.status_code == 409
    assert dup.json()["error"]["code"] == "conflict"

    patched = await client.patch(
        f"{API}/sections/{sid}", headers=superadmin_headers, json={"name": "Zeta 2"}
    )
    assert patched.json()["name"] == "Zeta 2"
    listed = await client.get(f"{API}/sections", headers=superadmin_headers, params={"q": "zeta"})
    assert [s["id"] for s in listed.json()["items"]] == [sid]

    assert (
        await client.delete(f"{API}/sections/{sid}", headers=superadmin_headers)
    ).status_code == 204
    assert (
        await client.get(f"{API}/sections/{sid}", headers=superadmin_headers)
    ).status_code == 404
    # name is free again after a soft delete
    await _section(client, superadmin_headers, "Zeta 2")


async def test_section_validation(client: httpx.AsyncClient, superadmin_headers):
    response = await client.post(f"{API}/sections", headers=superadmin_headers, json={"name": ""})
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "validation_error"
    extra = await client.post(
        f"{API}/sections", headers=superadmin_headers, json={"name": "X", "bogus": 1}
    )
    assert extra.status_code == 422


async def test_class_with_sections_and_audit(client: httpx.AsyncClient, superadmin_headers):
    a = await _section(client, superadmin_headers, "Alpha")
    b = await _section(client, superadmin_headers, "Beta")
    created = await client.post(
        f"{API}/classes",
        headers=superadmin_headers,
        json={"name": "Grade 9", "sort_order": 9, "section_ids": [a, b]},
    )
    assert created.status_code == 201, created.text
    klass = created.json()
    assert sorted(s["name"] for s in klass["sections"]) == ["Alpha", "Beta"]

    updated = await client.patch(
        f"{API}/classes/{klass['id']}", headers=superadmin_headers, json={"section_ids": [a]}
    )
    assert [s["section_id"] for s in updated.json()["sections"]] == [a]

    options = await client.get(
        f"{API}/class-sections", headers=superadmin_headers, params={"class_id": klass["id"]}
    )
    assert [o["label"] for o in options.json()["items"]] == ["Grade 9 - Alpha"]

    logs = await client.get(
        f"{API}/audit-logs",
        headers=superadmin_headers,
        params={"entity_type": "class", "entity_id": str(klass["id"])},
    )
    assert {row["action"] for row in logs.json()["items"]} == {"create", "update"}


async def test_class_validation(client: httpx.AsyncClient, superadmin_headers):
    missing = await client.post(
        f"{API}/classes",
        headers=superadmin_headers,
        json={"name": "Grade X", "section_ids": [999999]},
    )
    assert missing.status_code == 422
    await client.post(f"{API}/classes", headers=superadmin_headers, json={"name": "Dup"})
    dup = await client.post(f"{API}/classes", headers=superadmin_headers, json={"name": "DUP"})
    assert dup.status_code == 409


async def test_class_delete_refused_when_enrolled(
    client: httpx.AsyncClient, factory: Factory, superadmin_headers
):
    cs = await factory.class_section("Grade 3")
    await factory.enrollment(await factory.student(), class_section=cs)
    refused = await client.delete(f"{API}/classes/{cs.class_id}", headers=superadmin_headers)
    assert refused.status_code == 409
    assert refused.json()["error"]["code"] == "in_use"
    section_refused = await client.delete(
        f"{API}/sections/{cs.section_id}", headers=superadmin_headers
    )
    assert section_refused.status_code == 409
    removing = await client.patch(
        f"{API}/classes/{cs.class_id}", headers=superadmin_headers, json={"section_ids": []}
    )
    assert removing.status_code == 409
    # still there
    assert (await client.get(f"{API}/classes/{cs.class_id}", headers=superadmin_headers)).json()[
        "sections"
    ]


async def test_class_delete_unused(client: httpx.AsyncClient, factory: Factory, superadmin_headers):
    cs = await factory.class_section("Grade 4")
    response = await client.delete(f"{API}/classes/{cs.class_id}", headers=superadmin_headers)
    assert response.status_code == 204
    assert (
        await client.get(f"{API}/classes/{cs.class_id}", headers=superadmin_headers)
    ).status_code == 404


async def test_class_permissions(client: httpx.AsyncClient, headers_for):
    nobody = await headers_for()
    assert (await client.get(f"{API}/classes", headers=nobody)).status_code == 403
    assert (await client.get(f"{API}/sections", headers=nobody)).status_code == 403
    viewer = await headers_for("class:view")
    assert (await client.get(f"{API}/classes", headers=viewer)).status_code == 200
    denied = await client.post(f"{API}/classes", headers=viewer, json={"name": "Nope"})
    assert denied.status_code == 403
    assert denied.json()["error"]["code"] == "permission_denied"
    # class-section lookup is open to any staff user, but not anonymous
    assert (await client.get(f"{API}/class-sections", headers=nobody)).status_code == 200
    assert (await client.get(f"{API}/class-sections")).status_code == 401


async def test_class_sections_lookup_denied_for_portal_users(
    client: httpx.AsyncClient, factory: Factory
):
    from app.modules.users.models import UserType
    from tests.factories import auth_headers

    student_user = await factory.user(user_type=UserType.STUDENT)
    response = await client.get(f"{API}/class-sections", headers=auth_headers(student_user))
    assert response.status_code == 403


async def test_subject_crud(client: httpx.AsyncClient, superadmin_headers):
    created = await client.post(
        f"{API}/subjects",
        headers=superadmin_headers,
        json={"name": "Physics", "code": "PHY", "type": "practical"},
    )
    assert created.status_code == 201
    subject = created.json()
    assert subject["type"] == "practical"
    dup_code = await client.post(
        f"{API}/subjects", headers=superadmin_headers, json={"name": "Physics II", "code": "phy"}
    )
    assert dup_code.status_code == 409
    assert dup_code.json()["error"]["details"]["field"] == "code"
    bad_type = await client.post(
        f"{API}/subjects", headers=superadmin_headers, json={"name": "Art", "type": "lab"}
    )
    assert bad_type.status_code == 422
    filtered = await client.get(
        f"{API}/subjects", headers=superadmin_headers, params={"type": "practical", "q": "phy"}
    )
    assert [s["id"] for s in filtered.json()["items"]] == [subject["id"]]
    patched = await client.patch(
        f"{API}/subjects/{subject['id']}", headers=superadmin_headers, json={"code": None}
    )
    assert patched.json()["code"] is None
    deleted = await client.delete(f"{API}/subjects/{subject['id']}", headers=superadmin_headers)
    assert deleted.status_code == 204


async def test_subject_permissions(client: httpx.AsyncClient, headers_for):
    viewer = await headers_for("subject:view")
    assert (await client.get(f"{API}/subjects", headers=viewer)).status_code == 200
    denied = await client.post(f"{API}/subjects", headers=viewer, json={"name": "Nope"})
    assert denied.status_code == 403
