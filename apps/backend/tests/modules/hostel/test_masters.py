"""Hostels, room types, rooms, the warden picker and the fee schedule."""

from __future__ import annotations

from typing import Any

import httpx
import pytest

from tests.factories import Factory
from tests.modules.hostel.helpers import API, H, allocate, build, err, ok

pytestmark = pytest.mark.asyncio


async def test_hostel_crud(
    client: httpx.AsyncClient,
    factory: Factory,
    superadmin_headers: dict[str, str],
    headers_for: Any,
) -> None:
    h = superadmin_headers
    warden = await factory.staff(first_name="Wanda")
    body = {"name": "Boys Block", "kind": "boys", "warden_staff_id": warden.id, "intake": 120}
    created = ok(await client.post(f"{H}/hostels", json=body, headers=h), 201)
    assert created["warden_name"].startswith("Wanda")
    assert created["room_count"] == 0
    assert err(await client.post(f"{H}/hostels", json=body, headers=h), 409) == "duplicate_name"
    bad = await client.post(f"{H}/hostels", json={"name": "X", "kind": "aliens"}, headers=h)
    assert err(bad, 422) == "validation_error"
    unknown = await client.post(
        f"{H}/hostels", json={"name": "Y", "kind": "mixed", "warden_staff_id": 999999}, headers=h
    )
    assert err(unknown, 422) == "validation_error"
    url = f"{H}/hostels/{created['id']}"
    edited = ok(await client.patch(url, json={"kind": "mixed", "phone": ""}, headers=h))
    assert edited["kind"] == "mixed"
    assert edited["phone"] is None
    wardens = ok(await client.get(f"{H}/warden-options", params={"q": "wanda"}, headers=h))
    assert [w["id"] for w in wardens["items"]] == [warden.id]
    logs = ok(
        await client.get(
            f"{API}/audit-logs",
            params={"entity_type": "hostel", "entity_id": created["id"]},
            headers=h,
        )
    )
    assert {log["action"] for log in logs["items"]} == {"create", "update"}

    viewer = await headers_for("hostel:view")
    ok(await client.get(f"{H}/hostels", headers=viewer))
    assert err(await client.post(f"{H}/hostels", json=body, headers=viewer), 403) == (
        "permission_denied"
    )
    assert err(await client.get(f"{H}/warden-options", headers=viewer), 403) == (
        "permission_denied"
    )
    assert err(await client.delete(url, headers=viewer), 403) == "permission_denied"
    ok(await client.delete(url, headers=h), 204)
    assert err(await client.get(url, headers=h), 404) == "not_found"


async def test_rooms_and_types(
    client: httpx.AsyncClient,
    factory: Factory,
    superadmin_headers: dict[str, str],
    headers_for: Any,
) -> None:
    world = await build(client, factory, superadmin_headers, students=1)
    h = world.h
    hostel_url = f"{H}/hostels/{world.hostel['id']}"
    hostel = ok(await client.get(hostel_url, headers=h))
    assert hostel["room_count"] == 2
    assert hostel["beds"] == 5
    assert err(await client.delete(hostel_url, headers=h), 409) == "in_use"
    type_url = f"{H}/room-types/{world.room_type['id']}"
    assert err(await client.delete(type_url, headers=h), 409) == "in_use"
    assert ok(await client.get(type_url, headers=h))["room_count"] == 2

    dup = await client.post(
        f"{H}/rooms",
        json={
            "hostel_id": world.hostel["id"],
            "room_type_id": world.room_type["id"],
            "room_no": "101",
            "beds": 2,
        },
        headers=h,
    )
    assert err(dup, 409) == "duplicate_room_no"
    zero = await client.post(
        f"{H}/rooms",
        json={
            "hostel_id": world.hostel["id"],
            "room_type_id": world.room_type["id"],
            "room_no": "999",
            "beds": 0,
        },
        headers=h,
    )
    assert err(zero, 422) == "validation_error"
    rooms = ok(await client.get(f"{H}/rooms", params={"hostel_id": world.hostel["id"]}, headers=h))
    assert [r["room_no"] for r in rooms["items"]] == ["101", "102"]
    assert rooms["items"][0]["available"] == 2

    await allocate(client, world, world.students[0])
    room_url = f"{H}/rooms/{world.rooms[0]['id']}"
    room = ok(await client.get(room_url, headers=h))
    assert room["occupied"] == 1
    assert room["available"] == 1
    # A room keeps its allocation history: it cannot be deleted, only deactivated.
    assert err(await client.delete(room_url, headers=h), 409) == "in_use"
    other = ok(
        await client.post(f"{H}/hostels", json={"name": "Annex", "kind": "boys"}, headers=h), 201
    )
    moved = await client.patch(room_url, json={"hostel_id": other["id"]}, headers=h)
    assert err(moved, 409) == "room_in_use"
    ok(await client.patch(room_url, json={"is_active": False}, headers=h))
    free = ok(await client.get(f"{H}/rooms", params={"available": "true"}, headers=h))
    assert world.rooms[0]["id"] not in [r["id"] for r in free["items"]]

    viewer = await headers_for("room_type:view")
    assert err(
        await client.post(f"{H}/room-types", json={"name": "Suite"}, headers=viewer), 403
    ) == ("permission_denied")
    assert err(await client.get(f"{H}/rooms", headers=viewer), 403) == "permission_denied"


async def test_fee_schedule(
    client: httpx.AsyncClient,
    factory: Factory,
    superadmin_headers: dict[str, str],
    headers_for: Any,
) -> None:
    world = await build(client, factory, superadmin_headers, students=0)
    h = world.h
    schedule = ok(await client.get(f"{H}/fee-schedule", headers=h))
    assert [(p["label"], p["start_date"], p["end_date"]) for p in schedule["periods"]] == [
        ("Term 1", "2030-04-01", "2030-09-30"),
        ("Term 2", "2030-10-01", "2031-03-31"),
    ]
    outside = await client.put(
        f"{H}/fee-schedule",
        json={"periods": [{"label": "X", "start_date": "2032-01-01", "due_date": "2032-01-10"}]},
        headers=h,
    )
    assert err(outside, 422) == "period_outside_year"
    twice = await client.put(
        f"{H}/fee-schedule",
        json={
            "periods": [
                {"label": "A", "start_date": "2030-05-01", "due_date": "2030-05-10"},
                {"label": "B", "start_date": "2030-05-01", "due_date": "2030-05-10"},
            ]
        },
        headers=h,
    )
    assert err(twice, 422) == "duplicate_period"
    viewer = {**(await headers_for("hostel:view")), "X-Academic-Year": str(world.year.id)}
    ok(await client.get(f"{H}/fee-schedule", headers=viewer))
    denied = await client.put(f"{H}/fee-schedule", json={"periods": []}, headers=viewer)
    assert err(denied, 403) == "permission_denied"
    cleared = ok(await client.put(f"{H}/fee-schedule", json={"periods": []}, headers=h))
    assert cleared["periods"] == []
