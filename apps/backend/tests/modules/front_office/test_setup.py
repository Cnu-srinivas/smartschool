"""Front office setup lookups and picker options."""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from datetime import date

import httpx
import pytest

from tests.factories import Factory
from tests.modules.front_office.conftest import API, FrontOfficeFactory, audit_actions, code

Headers = Callable[..., Awaitable[dict[str, str]]]


@pytest.mark.parametrize("kind", ["visitor-purposes", "complaint-types", "sources", "references"])
async def test_lookup_crud(
    client: httpx.AsyncClient, superadmin_headers: dict[str, str], kind: str
) -> None:
    res = await client.post(
        f"{API}/setup/{kind}",
        json={"name": "Walk-in", "description": "At the desk"},
        headers=superadmin_headers,
    )
    assert res.status_code == 201, res.text
    item = res.json()
    assert item["is_active"] is True
    assert item["usage_count"] == 0

    dup = await client.post(
        f"{API}/setup/{kind}", json={"name": "walk-in"}, headers=superadmin_headers
    )
    assert dup.status_code == 409
    assert code(dup) == "duplicate_name"

    res = await client.patch(
        f"{API}/setup/{kind}/{item['id']}",
        json={"name": "Walk in", "is_active": False},
        headers=superadmin_headers,
    )
    assert res.status_code == 200, res.text
    assert res.json()["name"] == "Walk in"

    listing = await client.get(
        f"{API}/setup/{kind}", params={"is_active": "false"}, headers=superadmin_headers
    )
    assert [i["id"] for i in listing.json()["items"]] == [item["id"]]

    res = await client.delete(f"{API}/setup/{kind}/{item['id']}", headers=superadmin_headers)
    assert res.status_code == 204
    gone = await client.patch(
        f"{API}/setup/{kind}/{item['id']}", json={"name": "X"}, headers=superadmin_headers
    )
    assert gone.status_code == 404
    entity = {
        "visitor-purposes": "front_office_visitor_purpose",
        "complaint-types": "front_office_complaint_type",
        "sources": "front_office_source",
        "references": "front_office_reference",
    }[kind]
    actions = await audit_actions(client, superadmin_headers, entity, item["id"])
    assert {"create", "update", "delete"} <= set(actions)


async def test_lookup_delete_refused_while_used(
    client: httpx.AsyncClient, superadmin_headers: dict[str, str], fo: FrontOfficeFactory
) -> None:
    source = await fo.source("Newspaper")
    res = await client.post(
        f"{API}/enquiries",
        json={
            "name": "Parent",
            "phone": "+1 555 0100",
            "enquiry_date": date.today().isoformat(),
            "source_id": source.id,
        },
        headers=superadmin_headers,
    )
    assert res.status_code == 201, res.text
    res = await client.post(
        f"{API}/complaints",
        json={
            "complainant_name": "Someone",
            "complaint_date": date.today().isoformat(),
            "source_id": source.id,
        },
        headers=superadmin_headers,
    )
    assert res.status_code == 201, res.text

    listing = await client.get(f"{API}/setup/sources", headers=superadmin_headers)
    row = next(i for i in listing.json()["items"] if i["id"] == source.id)
    assert row["usage_count"] == 2

    blocked = await client.delete(f"{API}/setup/sources/{source.id}", headers=superadmin_headers)
    assert blocked.status_code == 409
    assert code(blocked) == "in_use"
    assert blocked.json()["error"]["details"]["usage_count"] == 2


async def test_lookup_permissions_and_validation(
    client: httpx.AsyncClient, headers_for: Headers, fo: FrontOfficeFactory
) -> None:
    await fo.purpose("Meeting")
    nobody = await headers_for()
    assert (await client.get(f"{API}/setup/visitor-purposes", headers=nobody)).status_code == 403

    # Reading the lookups is allowed to any front office user (the forms need them).
    receptionist = await headers_for("visitor_book:view")
    res = await client.get(f"{API}/setup/visitor-purposes", headers=receptionist)
    assert res.status_code == 200
    denied = await client.post(
        f"{API}/setup/visitor-purposes", json={"name": "X"}, headers=receptionist
    )
    assert denied.status_code == 403
    assert code(denied) == "permission_denied"

    editor = await headers_for("front_office_setup:add", "front_office_setup:view")
    invalid = await client.post(f"{API}/setup/visitor-purposes", json={"name": ""}, headers=editor)
    assert invalid.status_code == 422
    assert code(invalid) == "validation_error"
    unknown_kind = await client.get(f"{API}/setup/colours", headers=editor)
    assert unknown_kind.status_code == 422


async def test_picker_options(
    client: httpx.AsyncClient, headers_for: Headers, factory: Factory
) -> None:
    staff = await factory.staff(first_name="Grace", last_name="Hopper")
    cs = await factory.class_section("Grade 9", "B")
    kid = await factory.student(first_name="Lin")
    await factory.enrollment(kid, class_section=cs)
    headers = await headers_for("admission_enquiry:view")

    res = await client.get(f"{API}/options/staff", params={"q": "Grace"}, headers=headers)
    assert res.status_code == 200
    assert [s["id"] for s in res.json()["items"]] == [staff.id]

    res = await client.get(f"{API}/options/classes", params={"q": "Grade 9"}, headers=headers)
    assert [c["id"] for c in res.json()["items"]] == [cs.class_id]

    res = await client.get(
        f"{API}/options/class-sections", params={"class_id": cs.class_id}, headers=headers
    )
    assert [c["id"] for c in res.json()["items"]] == [cs.id]

    res = await client.get(
        f"{API}/options/students", params={"class_section_id": cs.id}, headers=headers
    )
    items = res.json()["items"]
    assert [s["id"] for s in items] == [kid.id]
    assert items[0]["class_section_label"] == cs.label

    nobody = await headers_for("student:view")
    assert (await client.get(f"{API}/options/staff", headers=nobody)).status_code == 403
