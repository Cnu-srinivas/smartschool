"""Vehicles (+ documents), routes, pickup points, route stops, vehicles per route, fee master."""

from __future__ import annotations

from typing import Any

import httpx
import pytest

from tests.factories import Factory
from tests.modules.transport.helpers import (
    API,
    T,
    assign,
    build,
    err,
    future_year,
    ok,
    year_headers,
)

pytestmark = pytest.mark.asyncio


def local_path(url: str) -> str:
    parsed = httpx.URL(url)
    return f"{parsed.path}?{parsed.query.decode()}"


# --- Vehicles ----------------------------------------------------------------------------------


async def test_vehicle_crud_and_audit(
    client: httpx.AsyncClient, superadmin_headers: dict[str, str]
) -> None:
    body = {
        "vehicle_no": "KA-01-1234",
        "model": "Tata Starbus",
        "capacity": 40,
        "driver_name": "Ravi",
        "driver_licence": "DL-99",
        "driver_phone": "+15550101",
        "registration_no": "",
    }
    created = ok(await client.post(f"{T}/vehicles", json=body, headers=superadmin_headers), 201)
    assert created["registration_no"] is None
    assert created["is_active"] is True
    dup = await client.post(
        f"{T}/vehicles", json={**body, "vehicle_no": "ka-01-1234"}, headers=superadmin_headers
    )
    assert err(dup, 409) == "duplicate_vehicle_no"
    bad = await client.post(
        f"{T}/vehicles", json={"vehicle_no": "X", "capacity": 0}, headers=superadmin_headers
    )
    assert err(bad, 422) == "validation_error"
    url = f"{T}/vehicles/{created['id']}"
    updated = ok(await client.patch(url, json={"capacity": 45}, headers=superadmin_headers))
    assert updated["capacity"] == 45
    null = await client.patch(url, json={"capacity": None}, headers=superadmin_headers)
    assert err(null, 422) == "validation_error"
    listing = ok(
        await client.get(f"{T}/vehicles", params={"q": "starbus"}, headers=superadmin_headers)
    )
    assert [v["id"] for v in listing["items"]] == [created["id"]]
    logs = ok(
        await client.get(
            f"{API}/audit-logs",
            params={"entity_type": "transport_vehicle", "entity_id": created["id"]},
            headers=superadmin_headers,
        )
    )
    assert {log["action"] for log in logs["items"]} == {"create", "update"}
    ok(await client.delete(url, headers=superadmin_headers), 204)
    assert err(await client.get(url, headers=superadmin_headers), 404) == "not_found"


async def test_vehicle_in_use_cannot_be_deleted(
    client: httpx.AsyncClient, factory: Factory, superadmin_headers: dict[str, str]
) -> None:
    world = await build(client, factory, superadmin_headers, students=0)
    url = f"{T}/vehicles/{world.vehicle['id']}"
    assert err(await client.delete(url, headers=world.h), 409) == "in_use"


async def test_vehicle_permissions(
    client: httpx.AsyncClient, superadmin_headers: dict[str, str], headers_for: Any
) -> None:
    viewer = await headers_for("vehicle:view")
    ok(await client.get(f"{T}/vehicles", headers=viewer))
    body = {"vehicle_no": "P-1", "capacity": 10}
    assert err(await client.post(f"{T}/vehicles", json=body, headers=viewer), 403) == (
        "permission_denied"
    )
    created = ok(await client.post(f"{T}/vehicles", json=body, headers=superadmin_headers), 201)
    url = f"{T}/vehicles/{created['id']}"
    assert err(await client.patch(url, json={"capacity": 5}, headers=viewer), 403) == (
        "permission_denied"
    )
    assert err(await client.delete(url, headers=viewer), 403) == "permission_denied"
    # Pickers: a clerk with only student_transport_fees:view may list vehicles but not open one.
    clerk = await headers_for("student_transport_fees:view")
    ok(await client.get(f"{T}/vehicles", headers=clerk))
    assert err(await client.get(url, headers=clerk), 403) == "permission_denied"
    assert err(await client.get(f"{T}/vehicles", headers=await headers_for()), 403) == (
        "permission_denied"
    )


async def test_vehicle_documents(
    client: httpx.AsyncClient, superadmin_headers: dict[str, str], headers_for: Any
) -> None:
    vehicle = ok(
        await client.post(
            f"{T}/vehicles",
            json={"vehicle_no": "DOC-1", "capacity": 10},
            headers=superadmin_headers,
        ),
        201,
    )
    base = f"{T}/vehicles/{vehicle['id']}/documents"
    doc = ok(
        await client.post(
            base,
            data={"title": "Insurance"},
            files={"file": ("insurance.txt", b"policy 42", "text/plain")},
            headers=superadmin_headers,
        ),
        201,
    )
    assert doc["original_name"] == "insurance.txt"
    spoofed = await client.post(
        base,
        data={"title": "Fake"},
        files={"file": ("fake.pdf", b"<html>nope</html>", "application/pdf")},
        headers=superadmin_headers,
    )
    assert spoofed.status_code == 422
    listing = ok(await client.get(base, headers=superadmin_headers))
    assert [d["id"] for d in listing] == [doc["id"]]
    link = ok(await client.get(f"{base}/{doc['id']}/url", headers=superadmin_headers))
    signed = await client.get(local_path(link["url"]))
    assert signed.status_code == 200
    assert signed.content == b"policy 42"
    viewer = await headers_for("vehicle:view")
    assert err(await client.delete(f"{base}/{doc['id']}", headers=viewer), 403) == (
        "permission_denied"
    )
    ok(await client.delete(f"{base}/{doc['id']}", headers=superadmin_headers), 204)
    assert ok(await client.get(base, headers=superadmin_headers)) == []
    assert err(await client.get(f"{base}/{doc['id']}/url", headers=superadmin_headers), 404) == (
        "not_found"
    )


# --- Routes / pickup points / stops ------------------------------------------------------------


async def test_routes_and_points_crud(
    client: httpx.AsyncClient, superadmin_headers: dict[str, str], headers_for: Any
) -> None:
    h = superadmin_headers
    route = ok(await client.post(f"{T}/routes", json={"title": "East Loop"}, headers=h), 201)
    assert err(await client.post(f"{T}/routes", json={"title": "east loop"}, headers=h), 409) == (
        "duplicate_title"
    )
    assert err(await client.post(f"{T}/routes", json={"title": ""}, headers=h), 422) == (
        "validation_error"
    )
    edited = ok(
        await client.patch(f"{T}/routes/{route['id']}", json={"is_active": False}, headers=h)
    )
    assert edited["is_active"] is False
    point = ok(
        await client.post(
            f"{T}/pickup-points",
            json={"name": "Clock Tower", "latitude": "12.971599", "longitude": "77.594566"},
            headers=h,
        ),
        201,
    )
    assert point["latitude"] == "12.971599"
    half = await client.post(
        f"{T}/pickup-points", json={"name": "Half", "latitude": "1.0"}, headers=h
    )
    assert err(half, 422) == "validation_error"
    out_of_range = await client.post(
        f"{T}/pickup-points", json={"name": "Far", "latitude": "95", "longitude": "1"}, headers=h
    )
    assert err(out_of_range, 422) == "validation_error"
    viewer = await headers_for("pickup_point:view")
    assert err(
        await client.post(f"{T}/pickup-points", json={"name": "No"}, headers=viewer), 403
    ) == ("permission_denied")
    ok(await client.delete(f"{T}/pickup-points/{point['id']}", headers=h), 204)
    ok(await client.delete(f"{T}/routes/{route['id']}", headers=h), 204)


async def test_route_stops_order_and_in_use_rules(
    client: httpx.AsyncClient, factory: Factory, superadmin_headers: dict[str, str]
) -> None:
    world = await build(client, factory, superadmin_headers, students=1)
    h = world.h
    route_id = world.route["id"]
    stops = ok(await client.get(f"{T}/route-stops", params={"route_id": route_id}, headers=h))
    assert [s["stop_order"] for s in stops["items"]] == [1, 2]
    first, second = stops["items"]
    assert first["pickup_time"] == "07:10:00"
    assert first["distance_km"] == "3.50"

    third_point = ok(
        await client.post(f"{T}/pickup-points", json={"name": "Market"}, headers=h), 201
    )
    third = ok(
        await client.post(
            f"{T}/routes/{route_id}/stops",
            json={"pickup_point_id": third_point["id"], "stop_order": 1},
            headers=h,
        ),
        201,
    )
    assert third["stop_order"] == 1
    dup = await client.post(
        f"{T}/routes/{route_id}/stops", json={"pickup_point_id": third_point["id"]}, headers=h
    )
    assert err(dup, 409) == "duplicate_stop"
    reordered = ok(
        await client.put(
            f"{T}/routes/{route_id}/stops/order",
            json={"stop_ids": [second["id"], first["id"], third["id"]]},
            headers=h,
        )
    )
    assert [s["id"] for s in reordered] == [second["id"], first["id"], third["id"]]
    partial = await client.put(
        f"{T}/routes/{route_id}/stops/order", json={"stop_ids": [first["id"]]}, headers=h
    )
    assert err(partial, 422) == "invalid_order"
    edited = ok(
        await client.patch(
            f"{T}/route-stops/{third['id']}", json={"pickup_time": "06:55:00"}, headers=h
        )
    )
    assert edited["pickup_time"] == "06:55:00"

    # A stop a student uses cannot be removed, nor its pickup point / route deleted.
    await assign(client, world, world.students[0], point=0)
    assert err(await client.delete(f"{T}/route-stops/{first['id']}", headers=h), 409) == "in_use"
    point_url = f"{T}/pickup-points/{world.points[0]['id']}"
    assert err(await client.delete(point_url, headers=h), 409) == "in_use"
    assert err(await client.delete(f"{T}/routes/{route_id}", headers=h), 409) == "in_use"
    ok(await client.delete(f"{T}/route-stops/{third['id']}", headers=h), 204)
    stops = ok(await client.get(f"{T}/route-stops", params={"route_id": route_id}, headers=h))
    assert [s["stop_order"] for s in stops["items"]] == [1, 2]
    assert stops["items"][1]["assigned_students"] == 1


async def test_route_vehicles(
    client: httpx.AsyncClient,
    factory: Factory,
    superadmin_headers: dict[str, str],
    headers_for: Any,
) -> None:
    world = await build(client, factory, superadmin_headers, students=1)
    h = world.h
    listing = ok(await client.get(f"{T}/route-vehicles", headers=h))
    assert listing["total"] == 1
    link = listing["items"][0]
    assert link["vehicle_no"] == world.vehicle["vehicle_no"]
    assert link["capacity"] == 30
    body = {"route_id": world.route["id"], "vehicle_id": world.vehicle["id"]}
    assert err(await client.post(f"{T}/route-vehicles", json=body, headers=h), 409) == "duplicate"
    # Another year has its own vehicle list.
    other = await future_year(factory)
    other_h = year_headers(world.headers, other)
    assert ok(await client.get(f"{T}/route-vehicles", headers=other_h))["total"] == 0
    await assign(client, world, world.students[0])
    gone = await client.delete(f"{T}/route-vehicles/{link['id']}", headers=h)
    assert err(gone, 409) == "in_use"
    viewer = {**(await headers_for("assign_vehicle:view")), "X-Academic-Year": str(world.year.id)}
    ok(await client.get(f"{T}/route-vehicles", headers=viewer))
    assert err(await client.post(f"{T}/route-vehicles", json=body, headers=viewer), 403) == (
        "permission_denied"
    )
    assert err(await client.delete(f"{T}/route-vehicles/{link['id']}", headers=viewer), 403) == (
        "permission_denied"
    )


# --- Fee master --------------------------------------------------------------------------------


async def test_fee_master(
    client: httpx.AsyncClient,
    factory: Factory,
    superadmin_headers: dict[str, str],
    headers_for: Any,
) -> None:
    world = await build(client, factory, superadmin_headers, students=0, months=2)
    h = world.h
    master = ok(await client.get(f"{T}/fee-master", headers=h))
    assert len(master["available_months"]) == 12
    assert [m["month"] for m in master["months"]] == ["2030-04-01", "2030-05-01"]
    fees = {f["pickup_point_id"]: f["amount"] for f in master["pickup_point_fees"]}
    assert fees[world.points[0]["id"]] == "500.00"
    point = next(
        f for f in master["pickup_point_fees"] if f["pickup_point_id"] == world.points[0]["id"]
    )
    assert point["route_titles"] == [world.route["title"]]

    fine = {"kind": "per_day", "amount": "5.00", "cap": "50.00", "grace_days": 3}
    master = ok(
        await client.put(
            f"{T}/fee-master/schedule",
            json={"months": [{"month": "2031-01-17", "due_date": "2031-01-10", "fine_rule": fine}]},
            headers=h,
        )
    )
    assert [m["month"] for m in master["months"]] == ["2031-01-01"]
    assert master["months"][0]["fine_rule"]["cap"] == "50.00"
    outside = await client.put(
        f"{T}/fee-master/schedule",
        json={"months": [{"month": "2031-04-01", "due_date": "2031-04-10"}]},
        headers=h,
    )
    assert err(outside, 422) == "month_outside_year"
    twice = await client.put(
        f"{T}/fee-master/schedule",
        json={
            "months": [
                {"month": "2030-06-01", "due_date": "2030-06-10"},
                {"month": "2030-06-20", "due_date": "2030-06-10"},
            ]
        },
        headers=h,
    )
    assert err(twice, 422) == "duplicate_month"
    bad_fine = await client.put(
        f"{T}/fee-master/schedule",
        json={
            "months": [
                {"month": "2030-06-01", "due_date": "2030-06-10", "fine_rule": {"kind": "x"}}
            ]
        },
        headers=h,
    )
    assert err(bad_fine, 422) == "validation_error"

    master = ok(
        await client.put(
            f"{T}/fee-master/pickup-point-fees",
            json={"fees": [{"pickup_point_id": world.points[0]["id"], "amount": None}]},
            headers=h,
        )
    )
    fees = {f["pickup_point_id"]: f["amount"] for f in master["pickup_point_fees"]}
    assert fees[world.points[0]["id"]] is None
    negative = await client.put(
        f"{T}/fee-master/pickup-point-fees",
        json={"fees": [{"pickup_point_id": world.points[0]["id"], "amount": "-1"}]},
        headers=h,
    )
    assert err(negative, 422) == "validation_error"
    logs = ok(
        await client.get(
            f"{API}/audit-logs",
            params={"entity_type": "transport_fee_master", "entity_id": world.year.id},
            headers=superadmin_headers,
        )
    )
    assert {"update_schedule", "update_fees"} <= {log["action"] for log in logs["items"]}

    viewer = {
        **(await headers_for("transport_fees_master:view")),
        "X-Academic-Year": str(world.year.id),
    }
    ok(await client.get(f"{T}/fee-master", headers=viewer))
    denied = await client.put(f"{T}/fee-master/schedule", json={"months": []}, headers=viewer)
    assert err(denied, 403) == "permission_denied"
