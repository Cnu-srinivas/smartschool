"""Custom-field definitions, the students/hr save hooks and System Fields."""

from __future__ import annotations

from typing import Any

import httpx

from app.modules.core_academics.models import ClassSection
from tests.factories import Factory, auth_headers

API = "/api/v1"


def student_body(cs: ClassSection, **overrides: Any) -> dict[str, Any]:
    body: dict[str, Any] = {
        "admission_no": f"CF-{cs.id}",
        "first_name": "Asha",
        "gender": "female",
        "date_of_birth": "2015-06-01",
        "class_section_id": cs.id,
        "guardian": {"guardian_name": "Ravi"},
        "create_student_login": False,
        "create_parent_login": False,
    }
    body.update(overrides)
    return body


async def define(client: httpx.AsyncClient, headers: dict[str, str], **body: Any) -> dict[str, Any]:
    response = await client.post(f"{API}/custom-fields", headers=headers, json=body)
    assert response.status_code == 201, response.text
    return response.json()


async def test_definition_crud_and_permissions(
    client: httpx.AsyncClient, superadmin_headers: dict[str, str], headers_for: Any
) -> None:
    created = await define(
        client,
        superadmin_headers,
        entity="student",
        label="Bus Route",
        field_type="select",
        options=["North", "South"],
        visible_on_table=True,
    )
    assert created["key"] == "bus_route"
    assert created["options"] == ["North", "South"]

    dup = await client.post(
        f"{API}/custom-fields",
        headers=superadmin_headers,
        json={"entity": "student", "label": "Bus route", "field_type": "text"},
    )
    assert dup.status_code == 409
    assert dup.json()["error"]["code"] == "key_taken"
    # the same key is fine for another entity
    await define(client, superadmin_headers, entity="staff", label="Bus Route", field_type="text")

    listed = await client.get(
        f"{API}/custom-fields", headers=superadmin_headers, params={"entity": "student"}
    )
    assert listed.status_code == 200
    assert [i["key"] for i in listed.json()["items"]] == ["bus_route"]

    patched = await client.patch(
        f"{API}/custom-fields/{created['id']}",
        headers=superadmin_headers,
        json={"label": "Bus", "options": ["North", "South", "East"], "is_required": True},
    )
    assert patched.status_code == 200, patched.text
    assert patched.json()["label"] == "Bus"
    assert patched.json()["is_required"] is True
    # entity / key / type are immutable
    immutable = await client.patch(
        f"{API}/custom-fields/{created['id']}", headers=superadmin_headers, json={"key": "x"}
    )
    assert immutable.status_code == 422

    viewer = await headers_for("custom_field:view")
    assert (await client.get(f"{API}/custom-fields", headers=viewer)).status_code == 200
    denied = await client.post(
        f"{API}/custom-fields",
        headers=viewer,
        json={"entity": "student", "label": "X", "field_type": "text"},
    )
    assert denied.status_code == 403
    assert denied.json()["error"]["code"] == "permission_denied"
    assert (
        await client.get(f"{API}/custom-fields", headers=await headers_for())
    ).status_code == 403
    no_delete = await client.delete(f"{API}/custom-fields/{created['id']}", headers=viewer)
    assert no_delete.status_code == 403

    logs = await client.get(
        f"{API}/audit-logs",
        headers=superadmin_headers,
        params={"entity_type": "custom_field", "entity_id": str(created["id"])},
    )
    assert {e["action"] for e in logs.json()["items"]} >= {"create", "update"}


async def test_definition_validation(
    client: httpx.AsyncClient, superadmin_headers: dict[str, str]
) -> None:
    cases = [
        {"entity": "student", "label": "S", "field_type": "select", "options": []},
        {"entity": "student", "label": "T", "field_type": "text", "options": ["a"]},
        {
            "entity": "student",
            "label": "P",
            "field_type": "text",
            "validation": {"pattern": "(a+)+"},
        },
        {
            "entity": "student",
            "label": "N",
            "field_type": "number",
            "validation": {"max_length": 2},
        },
        {"entity": "student", "label": "K", "key": "Bad Key", "field_type": "text"},
        {"entity": "parent", "label": "E", "field_type": "text"},
        {"entity": "student", "label": "Y", "field_type": "colour"},
    ]
    for body in cases:
        response = await client.post(f"{API}/custom-fields", headers=superadmin_headers, json=body)
        assert response.status_code == 422, (body, response.text)
        assert response.json()["error"]["code"] == "validation_error"


async def test_student_values_validated_and_delete_refused_while_used(
    client: httpx.AsyncClient, factory: Factory, superadmin_headers: dict[str, str]
) -> None:
    bus = await define(
        client, superadmin_headers, entity="student", label="Bus", field_type="select",
        options=["North", "South"], is_required=True,
    )  # fmt: skip
    await define(
        client, superadmin_headers, entity="student", label="Shoe size", field_type="number",
        validation={"min_value": 20, "max_value": 50},
    )  # fmt: skip
    cs = await factory.class_section("Grade 3")

    missing = await client.post(
        f"{API}/students", headers=superadmin_headers, json=student_body(cs)
    )
    assert missing.status_code == 422
    assert missing.json()["error"]["details"][0]["loc"] == ["body", "custom_fields", "bus"]

    bad = await client.post(
        f"{API}/students",
        headers=superadmin_headers,
        json=student_body(cs, custom_fields={"bus": "East", "shoe_size": 99}),
    )
    assert bad.status_code == 422
    locs = {tuple(d["loc"]) for d in bad.json()["error"]["details"]}
    assert locs == {("body", "custom_fields", "bus"), ("body", "custom_fields", "shoe_size")}

    ok = await client.post(
        f"{API}/students",
        headers=superadmin_headers,
        json=student_body(cs, custom_fields={"bus": "North", "shoe_size": "32", "legacy": "x"}),
    )
    assert ok.status_code == 201, ok.text
    student = ok.json()["student"]
    # normalised number, undeclared keys kept as they are
    assert student["custom_fields"] == {"bus": "North", "shoe_size": 32, "legacy": "x"}

    # removing a used option or deleting a used definition is refused
    used_option = await client.patch(
        f"{API}/custom-fields/{bus['id']}", headers=superadmin_headers, json={"options": ["South"]}
    )
    assert used_option.status_code == 409
    assert used_option.json()["error"]["code"] == "option_in_use"
    used = await client.delete(f"{API}/custom-fields/{bus['id']}", headers=superadmin_headers)
    assert used.status_code == 409
    assert used.json()["error"]["code"] == "in_use"
    detail = await client.get(f"{API}/custom-fields/{bus['id']}", headers=superadmin_headers)
    assert detail.json()["usage_count"] == 1

    # deactivating keeps the data, and the client cannot change an inactive field
    off = await client.patch(
        f"{API}/custom-fields/{bus['id']}", headers=superadmin_headers, json={"is_active": False}
    )
    assert off.status_code == 200
    edited = await client.patch(
        f"{API}/students/{student['id']}",
        headers=superadmin_headers,
        json={"custom_fields": {"shoe_size": 30, "bus": "South"}},
    )
    assert edited.status_code == 200, edited.text
    assert edited.json()["custom_fields"] == {"shoe_size": 30, "bus": "North"}

    # clearing a required field on update is refused; untouched legacy gaps are tolerated
    await client.patch(
        f"{API}/custom-fields/{bus['id']}", headers=superadmin_headers, json={"is_active": True}
    )
    cleared = await client.patch(
        f"{API}/students/{student['id']}",
        headers=superadmin_headers,
        json={"custom_fields": {"bus": "", "shoe_size": 30}},
    )
    assert cleared.status_code == 422

    unused = await define(
        client, superadmin_headers, entity="student", label="Unused", field_type="text"
    )
    gone = await client.delete(f"{API}/custom-fields/{unused['id']}", headers=superadmin_headers)
    assert gone.status_code == 204
    active = await client.get(
        f"{API}/custom-fields/active", headers=superadmin_headers, params={"entity": "student"}
    )
    assert [d["key"] for d in active.json()] == ["bus", "shoe_size"]


async def test_staff_values_and_form_access(
    client: httpx.AsyncClient, superadmin_headers: dict[str, str], headers_for: Any
) -> None:
    await define(
        client, superadmin_headers, entity="staff", label="Skills", field_type="multiselect",
        options=["Music", "Sport"],
    )  # fmt: skip
    created = await client.post(
        f"{API}/staff",
        headers=superadmin_headers,
        json={"first_name": "Maria", "custom_fields": {"skills": ["Sport", "Music"]}},
    )
    assert created.status_code == 201, created.text
    assert created.json()["custom_fields"] == {"skills": ["Sport", "Music"]}
    bad = await client.post(
        f"{API}/staff",
        headers=superadmin_headers,
        json={"first_name": "Bo", "custom_fields": {"skills": ["Chess"]}},
    )
    assert bad.status_code == 422

    # the staff form can read the staff definitions with staff:add, but not the student ones
    hr_clerk = await headers_for("staff:add")
    staff_defs = await client.get(
        f"{API}/custom-fields/active", headers=hr_clerk, params={"entity": "staff"}
    )
    assert staff_defs.status_code == 200
    assert staff_defs.json()[0]["key"] == "skills"
    student_defs = await client.get(
        f"{API}/custom-fields/active", headers=hr_clerk, params={"entity": "student"}
    )
    assert student_defs.status_code == 403


async def test_system_fields(
    client: httpx.AsyncClient,
    factory: Factory,
    superadmin_headers: dict[str, str],
    headers_for: Any,
) -> None:
    read = await client.get(f"{API}/system-fields/student", headers=superadmin_headers)
    assert read.status_code == 200
    fields = {f["key"]: f for f in read.json()["fields"]}
    assert fields["religion"] == {
        "entity": "student", "key": "religion", "group": "basic", "is_enabled": True,
        "is_required": False, "can_require": True,
    }  # fmt: skip
    assert fields["photo"]["can_require"] is False

    bad = await client.put(
        f"{API}/system-fields/student",
        headers=superadmin_headers,
        json={"fields": [
            {"key": "nope", "is_enabled": True},
            {"key": "photo", "is_enabled": True, "is_required": True},
            {"key": "caste", "is_enabled": False, "is_required": True},
        ]},
    )  # fmt: skip
    assert bad.status_code == 422
    assert len(bad.json()["error"]["details"]) == 3

    updated = await client.put(
        f"{API}/system-fields/student",
        headers=superadmin_headers,
        json={"fields": [
            {"key": "religion", "is_enabled": True, "is_required": True},
            {"key": "caste", "is_enabled": False},
        ]},
    )  # fmt: skip
    assert updated.status_code == 200, updated.text
    fields = {f["key"]: f for f in updated.json()["fields"]}
    assert fields["religion"]["is_required"]
    assert not fields["caste"]["is_enabled"]

    cs = await factory.class_section("Grade 4")
    missing = await client.post(
        f"{API}/students", headers=superadmin_headers, json=student_body(cs)
    )
    assert missing.status_code == 422
    assert missing.json()["error"]["details"] == [
        {"loc": ["body", "religion"], "msg": "This field is required", "type": "missing"}
    ]
    ok = await client.post(
        f"{API}/students", headers=superadmin_headers, json=student_body(cs, religion="Hindu")
    )
    assert ok.status_code == 201
    sid = ok.json()["student"]["id"]
    cleared = await client.patch(
        f"{API}/students/{sid}", headers=superadmin_headers, json={"religion": None}
    )
    assert cleared.status_code == 422
    other = await client.patch(
        f"{API}/students/{sid}", headers=superadmin_headers, json={"caste": "X"}
    )
    assert other.status_code == 200

    # the student form may read the toggles; editing needs system_field:edit
    clerk = await headers_for("student:add")
    assert (await client.get(f"{API}/system-fields/student", headers=clerk)).status_code == 200
    assert (await client.get(f"{API}/system-fields/staff", headers=clerk)).status_code == 403
    viewer = await headers_for("system_field:view")
    denied = await client.put(
        f"{API}/system-fields/student",
        headers=viewer,
        json={"fields": [{"key": "religion", "is_enabled": True}]},
    )
    assert denied.status_code == 403


async def test_portal_users_cannot_use_admin_endpoints(
    client: httpx.AsyncClient, factory: Factory
) -> None:
    from app.modules.users.models import UserType

    pupil = auth_headers(await factory.user(user_type=UserType.STUDENT))
    response = await client.get(
        f"{API}/custom-fields/active", headers=pupil, params={"entity": "student"}
    )
    assert response.status_code == 403
