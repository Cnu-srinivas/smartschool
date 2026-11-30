"""Student assignments and the transport fee lines billed through the fees module."""

from __future__ import annotations

from datetime import date
from typing import Any

import httpx
import pytest

from tests.factories import Factory
from tests.modules.transport.helpers import (
    API,
    YEAR_START,
    T,
    assign,
    build,
    detail,
    err,
    ok,
    pay,
)

pytestmark = pytest.mark.asyncio


def months(lines: list[dict[str, Any]]) -> list[str]:
    return [line["month"] for line in lines if line["status"] != "void"]


async def test_assign_bills_each_scheduled_month_on_a_transport_invoice(
    client: httpx.AsyncClient, factory: Factory, superadmin_headers: dict[str, str]
) -> None:
    world = await build(client, factory, superadmin_headers)
    student = world.students[0]
    result = await assign(client, world, student)
    assert result["assignment"]["status"] == "active"
    assert result["assignment"]["monthly_fee"] == "500.00"
    assert result["sync"]["created"] == 4

    info = await detail(client, world, student)
    assert months(info["fee_lines"]) == ["2030-04-01", "2030-05-01", "2030-06-01", "2030-07-01"]
    assert info["billed_total"] == "2000.00"
    assert info["balance"] == "2000.00"
    first = info["fee_lines"][0]
    assert first["due_date"] == "2030-04-10"
    assert first["status"] == "unpaid"
    assert "Transport fee April 2030" in first["description"]

    # The lines live on an ordinary fees invoice tagged with the transport fee type.
    account = ok(await client.get(f"{API}/fee-collection/students/{student.id}", headers=world.h))
    [invoice] = account["invoices"]
    assert invoice["title"] == "Transport fees"
    assert invoice["fee_structure_id"] is None
    types = ok(await client.get(f"{API}/fee-types", params={"q": "transport"}, headers=world.h))
    transport_type = next(t for t in types["items"] if t["code"] == "transport")
    assert {line["fee_type_id"] for line in invoice["lines"]} == {transport_type["id"]}

    logs = ok(
        await client.get(
            f"{API}/audit-logs",
            params={"entity_type": "transport_assignment", "entity_id": result["assignment"]["id"]},
            headers=superadmin_headers,
        )
    )
    assert logs["items"][0]["action"] == "assign"


async def test_assign_validations(
    client: httpx.AsyncClient, factory: Factory, superadmin_headers: dict[str, str]
) -> None:
    world = await build(client, factory, superadmin_headers)
    student = world.students[0]
    stranger = await factory.student()
    body = {
        "student_id": stranger.id,
        "route_id": world.route["id"],
        "pickup_point_id": world.points[0]["id"],
    }
    assert err(await client.post(f"{T}/assignments", json=body, headers=world.h), 422) == (
        "not_enrolled"
    )
    other_point = ok(
        await client.post(f"{T}/pickup-points", json={"name": "Nowhere"}, headers=world.h), 201
    )
    body = {
        "student_id": student.id,
        "route_id": world.route["id"],
        "pickup_point_id": other_point["id"],
    }
    assert err(await client.post(f"{T}/assignments", json=body, headers=world.h), 422) == (
        "not_on_route"
    )
    loose_bus = ok(
        await client.post(
            f"{T}/vehicles", json={"vehicle_no": "LOOSE-1", "capacity": 10}, headers=world.h
        ),
        201,
    )
    body = {
        "student_id": student.id,
        "route_id": world.route["id"],
        "pickup_point_id": world.points[0]["id"],
        "vehicle_id": loose_bus["id"],
    }
    assert err(await client.post(f"{T}/assignments", json=body, headers=world.h), 422) == (
        "vehicle_not_on_route"
    )
    body = {**body, "vehicle_id": None, "start_date": "2029-01-01"}
    assert err(await client.post(f"{T}/assignments", json=body, headers=world.h), 422) == (
        "date_outside_year"
    )
    assert err(await client.post(f"{T}/assignments", json={"x": 1}, headers=world.h), 422) == (
        "validation_error"
    )
    await assign(client, world, student)
    again = await assign(client, world, student, expect=409)
    assert again["error"]["code"] == "already_assigned"


async def test_vehicle_capacity_is_enforced(
    client: httpx.AsyncClient, factory: Factory, superadmin_headers: dict[str, str]
) -> None:
    world = await build(client, factory, superadmin_headers, students=3, capacity=2)
    await assign(client, world, world.students[0])
    await assign(client, world, world.students[1])
    full = await assign(client, world, world.students[2], expect=409)
    assert full["error"]["code"] == "vehicle_full"
    assert full["error"]["details"] == {"capacity": 2, "assigned": 2}
    # Without a vehicle the student can still be put on the route.
    await assign(client, world, world.students[2], vehicle=False)
    # The capacity cannot drop below the students already on board.
    url = f"{T}/vehicles/{world.vehicle['id']}"
    response = await client.patch(url, json={"capacity": 1}, headers=world.h)
    assert err(response, 409) == "capacity_below_assigned"
    assert ok(await client.get(url, headers=world.h))["assigned_students"] == 2


async def test_change_of_pickup_point_reprices_unpaid_future_months(
    client: httpx.AsyncClient, factory: Factory, superadmin_headers: dict[str, str]
) -> None:
    world = await build(client, factory, superadmin_headers)
    student = world.students[0]
    first = await assign(client, world, student)
    info = await detail(client, world, student)
    april = info["fee_lines"][0]
    await pay(client, world.h, student, april["fee_invoice_line_id"], "500.00")

    changed = ok(
        await client.post(
            f"{T}/assignments/{first['assignment']['id']}/change",
            json={
                "route_id": world.route["id"],
                "pickup_point_id": world.points[1]["id"],
                "vehicle_id": world.vehicle["id"],
                "effective_date": "2030-05-01",
            },
            headers=world.h,
        )
    )
    assert changed["assignment"]["pickup_point_id"] == world.points[1]["id"]
    assert changed["sync"]["updated"] == 3

    info = await detail(client, world, student)
    by_month = {line["month"]: line for line in info["fee_lines"]}
    # April was paid at the old stop's price and is untouched.
    assert by_month["2030-04-01"]["amount"] == "500.00"
    assert by_month["2030-04-01"]["status"] == "paid"
    assert by_month["2030-04-01"]["fee_invoice_line_id"] == april["fee_invoice_line_id"]
    for month in ("2030-05-01", "2030-06-01", "2030-07-01"):
        assert by_month[month]["amount"] == "700.00"
        assert by_month[month]["assignment_id"] == changed["assignment"]["id"]
    history = info["assignments"]
    assert [a["status"] for a in history] == ["changed", "active"]
    assert history[0]["end_date"] == "2030-04-30"


async def test_change_is_refused_when_a_paid_future_month_would_change(
    client: httpx.AsyncClient, factory: Factory, superadmin_headers: dict[str, str]
) -> None:
    world = await build(client, factory, superadmin_headers)
    student = world.students[0]
    first = await assign(client, world, student)
    info = await detail(client, world, student)
    june = next(x for x in info["fee_lines"] if x["month"] == "2030-06-01")
    await pay(client, world.h, student, june["fee_invoice_line_id"], "200.00")

    body = {
        "route_id": world.route["id"],
        "pickup_point_id": world.points[1]["id"],
        "effective_date": "2030-05-01",
    }
    url = f"{T}/assignments/{first['assignment']['id']}/change"
    response = await client.post(url, json=body, headers=world.h)
    assert err(response, 409) == "paid_lines_affected"
    assert response.json()["error"]["details"]["months"] == ["2030-06-01"]
    # Nothing changed: still one open assignment and the same four lines.
    info = await detail(client, world, student)
    assert [a["status"] for a in info["assignments"]] == ["active"]
    assert {x["amount"] for x in info["fee_lines"]} == {"500.00"}

    # From July the paid June line is not affected.
    ok(await client.post(url, json={**body, "effective_date": "2030-07-01"}, headers=world.h))
    info = await detail(client, world, student)
    by_month = {line["month"]: line["amount"] for line in info["fee_lines"]}
    assert by_month == {
        "2030-04-01": "500.00",
        "2030-05-01": "500.00",
        "2030-06-01": "500.00",
        "2030-07-01": "700.00",
    }


async def test_vehicle_change_with_same_fee_keeps_paid_lines(
    client: httpx.AsyncClient, factory: Factory, superadmin_headers: dict[str, str]
) -> None:
    world = await build(client, factory, superadmin_headers)
    student = world.students[0]
    first = await assign(client, world, student)
    info = await detail(client, world, student)
    may = info["fee_lines"][1]
    await pay(client, world.h, student, may["fee_invoice_line_id"], "500.00")
    changed = ok(
        await client.post(
            f"{T}/assignments/{first['assignment']['id']}/change",
            json={
                "route_id": world.route["id"],
                "pickup_point_id": world.points[0]["id"],
                "vehicle_id": None,
                "effective_date": "2030-05-01",
            },
            headers=world.h,
        )
    )
    info = await detail(client, world, student)
    paid = next(x for x in info["fee_lines"] if x["month"] == "2030-05-01")
    assert paid["status"] == "paid"
    assert paid["assignment_id"] == changed["assignment"]["id"]


async def test_cancel_removes_unpaid_later_months_and_keeps_paid_ones(
    client: httpx.AsyncClient, factory: Factory, superadmin_headers: dict[str, str]
) -> None:
    world = await build(client, factory, superadmin_headers)
    student = world.students[0]
    first = await assign(client, world, student)
    info = await detail(client, world, student)
    april, may = info["fee_lines"][0], info["fee_lines"][1]
    await pay(client, world.h, student, april["fee_invoice_line_id"], "500.00")
    url = f"{T}/assignments/{first['assignment']['id']}/cancel"

    # May has a payment too: stopping from May would delete it -> refused.
    await pay(client, world.h, student, may["fee_invoice_line_id"], "100.00")
    response = await client.post(url, json={"effective_date": "2030-05-01"}, headers=world.h)
    assert err(response, 409) == "paid_lines_affected"

    cancelled = ok(await client.post(url, json={"effective_date": "2030-06-01"}, headers=world.h))
    assert cancelled["assignment"]["status"] == "cancelled"
    assert cancelled["assignment"]["end_date"] == "2030-05-31"
    assert cancelled["sync"]["removed"] == 2
    info = await detail(client, world, student)
    assert months(info["fee_lines"]) == ["2030-04-01", "2030-05-01"]
    assert info["paid_total"] == "600.00"

    # A closed assignment cannot be changed or cancelled again.
    again = await client.post(url, json={"effective_date": "2030-06-01"}, headers=world.h)
    assert err(again, 409) == "assignment_closed"
    before = await client.post(
        f"{T}/assignments/{cancelled['assignment']['id']}/cancel",
        json={"effective_date": "2030-03-01"},
        headers=world.h,
    )
    assert before.status_code in (409, 422)


async def test_cancel_on_the_start_date_voids_the_assignment(
    client: httpx.AsyncClient, factory: Factory, superadmin_headers: dict[str, str]
) -> None:
    world = await build(client, factory, superadmin_headers)
    student = world.students[0]
    first = await assign(client, world, student, start=date(2030, 5, 10))
    url = f"{T}/assignments/{first['assignment']['id']}/cancel"
    result = ok(await client.post(url, json={"effective_date": "2030-05-10"}, headers=world.h))
    assert result["assignment"]["end_date"] == "2030-05-09"
    info = await detail(client, world, student)
    assert months(info["fee_lines"]) == []
    # The student can be given transport again (history kept).
    again = await assign(client, world, student, start=date(2030, 6, 1))
    assert again["sync"]["created"] == 2
    info = await detail(client, world, student)
    assert len(info["assignments"]) == 2


async def test_generate_applies_master_changes_to_unpaid_lines_only(
    client: httpx.AsyncClient, factory: Factory, superadmin_headers: dict[str, str]
) -> None:
    world = await build(client, factory, superadmin_headers)
    a, b = world.students
    await assign(client, world, a)
    await assign(client, world, b)
    line = (await detail(client, world, a))["fee_lines"][0]
    await pay(client, world.h, a, line["fee_invoice_line_id"], "500.00")

    ok(
        await client.put(
            f"{T}/fee-master/pickup-point-fees",
            json={"fees": [{"pickup_point_id": world.points[0]["id"], "amount": "550.00"}]},
            headers=world.h,
        )
    )
    # The master is a template: nothing is re-priced until "generate".
    assert {x["amount"] for x in (await detail(client, world, b))["fee_lines"]} == {"500.00"}
    result = ok(await client.post(f"{T}/fees/generate", json={}, headers=world.h))
    assert result["students"] == 2
    assert result["updated"] == 7
    assert result["kept_locked"] == 1
    a_lines = {x["month"]: x["amount"] for x in (await detail(client, world, a))["fee_lines"]}
    assert a_lines["2030-04-01"] == "500.00"
    assert a_lines["2030-05-01"] == "550.00"

    # Dropping July from the schedule removes the unpaid July lines.
    schedule = [
        {"month": f"2030-0{m}-01", "due_date": f"2030-0{m}-15", "fine_rule": {"kind": "none"}}
        for m in (4, 5, 6)
    ]
    ok(await client.put(f"{T}/fee-master/schedule", json={"months": schedule}, headers=world.h))
    result = ok(
        await client.post(f"{T}/fees/generate", json={"student_ids": [b.id]}, headers=world.h)
    )
    assert result["students"] == 1
    assert result["removed"] == 1
    assert result["updated"] == 3
    b_lines = (await detail(client, world, b))["fee_lines"]
    assert months(b_lines) == ["2030-04-01", "2030-05-01", "2030-06-01"]
    assert {x["due_date"][-2:] for x in b_lines} == {"15"}


async def test_lines_of_a_cancelled_invoice_are_billed_again(
    client: httpx.AsyncClient, factory: Factory, superadmin_headers: dict[str, str]
) -> None:
    world = await build(client, factory, superadmin_headers)
    student = world.students[0]
    await assign(client, world, student)
    invoice_id = (await detail(client, world, student))["fee_lines"][0]["invoice_id"]
    ok(await client.delete(f"{API}/fee-invoices/{invoice_id}", headers=world.h), 204)
    info = await detail(client, world, student)
    assert {x["status"] for x in info["fee_lines"]} == {"void"}
    assert info["billed_total"] == "0.00"
    result = ok(await client.post(f"{T}/fees/generate", json={}, headers=world.h))
    assert result["created"] == 4
    info = await detail(client, world, student)
    assert {x["status"] for x in info["fee_lines"]} == {"unpaid"}
    assert {x["invoice_id"] for x in info["fee_lines"]} != {invoice_id}


async def test_missing_pickup_point_fee_is_reported(
    client: httpx.AsyncClient, factory: Factory, superadmin_headers: dict[str, str]
) -> None:
    world = await build(client, factory, superadmin_headers, fees=("500.00",))
    result = await assign(client, world, world.students[0], point=1)
    assert result["sync"]["created"] == 0
    assert result["sync"]["missing_fee_points"] == [world.points[1]["name"]]


async def test_student_list_and_filters(
    client: httpx.AsyncClient, factory: Factory, superadmin_headers: dict[str, str]
) -> None:
    world = await build(client, factory, superadmin_headers, students=3)
    await assign(client, world, world.students[0])
    params = {"class_section_id": world.cs.id}
    rows = ok(await client.get(f"{T}/students", params=params, headers=world.h))
    assert rows["total"] == 3
    assigned = [r for r in rows["items"] if r["assignment"]]
    assert len(assigned) == 1
    assert assigned[0]["billed_total"] == "2000.00"
    only = ok(
        await client.get(f"{T}/students", params={**params, "assigned": "false"}, headers=world.h)
    )
    assert only["total"] == 2
    listed = ok(
        await client.get(
            f"{T}/assignments", params={"route_id": world.route["id"]}, headers=world.h
        )
    )
    assert listed["total"] == 1
    assert listed["items"][0]["vehicle_no"] == world.vehicle["vehicle_no"]
    assert err(await client.get(f"{T}/students/999999", headers=world.h), 404) == "not_found"


async def test_student_transport_permissions(
    client: httpx.AsyncClient,
    factory: Factory,
    superadmin_headers: dict[str, str],
    headers_for: Any,
) -> None:
    world = await build(client, factory, superadmin_headers)
    viewer = await headers_for("student_transport_fees:view")
    viewer = {**viewer, "X-Academic-Year": str(world.year.id)}
    ok(await client.get(f"{T}/students", headers=viewer))
    body = {
        "student_id": world.students[0].id,
        "route_id": world.route["id"],
        "pickup_point_id": world.points[0]["id"],
    }
    assert err(await client.post(f"{T}/assignments", json=body, headers=viewer), 403) == (
        "permission_denied"
    )
    assert err(await client.post(f"{T}/fees/generate", json={}, headers=viewer), 403) == (
        "permission_denied"
    )
    adder = {
        **(await headers_for("student_transport_fees:add")),
        "X-Academic-Year": str(world.year.id),
    }
    created = ok(await client.post(f"{T}/assignments", json=body, headers=adder), 201)
    url = f"{T}/assignments/{created['assignment']['id']}/cancel"
    response = await client.post(url, json={"effective_date": "2030-05-01"}, headers=adder)
    assert err(response, 403) == "permission_denied"
    nobody = await headers_for()
    assert err(await client.get(f"{T}/assignments", headers=nobody), 403) == "permission_denied"


async def test_start_defaults_to_reference_day(
    client: httpx.AsyncClient, factory: Factory, superadmin_headers: dict[str, str]
) -> None:
    world = await build(client, factory, superadmin_headers)
    response = await client.post(
        f"{T}/assignments",
        json={
            "student_id": world.students[0].id,
            "route_id": world.route["id"],
            "pickup_point_id": world.points[0]["id"],
        },
        headers=world.h,
    )
    created = ok(response, 201)
    # The test year starts after today: "today" is moved to the year's first day.
    assert created["assignment"]["start_date"] == YEAR_START.isoformat()


async def test_assignment_notifies_once_the_event_exists(
    client: httpx.AsyncClient,
    factory: Factory,
    superadmin_headers: dict[str, str],
    monkeypatch: pytest.MonkeyPatch,
    email_outbox: list[Any],
) -> None:
    from app.modules.communications import events

    world = await build(client, factory, superadmin_headers)
    a, b = world.students
    await factory.guardian(children=[a], guardian_email="parent-a@example.test")
    await factory.guardian(children=[b], guardian_email="parent-b@example.test")
    # Without the event (e.g. removed in a deployment): assigning works and sends nothing.
    monkeypatch.delitem(events.EVENTS_BY_KEY, "transport_assigned")
    await assign(client, world, a)
    assert email_outbox == []

    event = events.EventDef(
        key="transport_assigned",
        label="Transport assigned",
        description="test",
        variables={"student_name": "Ann", "route": "R", "pickup_point": "P", "pickup_time": "7"},
        default_subject="Transport for {{ student_name }}",
        default_email_body="<p>{{ route }} / {{ pickup_point }} at {{ pickup_time }}</p>",
        default_sms_body="{{ route }}",
    )
    monkeypatch.setitem(events.EVENTS_BY_KEY, "transport_assigned", event)
    await assign(client, world, b)
    assert [m.to for m in email_outbox] == [["parent-b@example.test"]]
    assert world.route["title"] in str(email_outbox[0].html_body or email_outbox[0].text_body)
