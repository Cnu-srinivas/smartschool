"""Bed allocations, hostel fees through the fees module, reports and the portal view."""

from __future__ import annotations

from datetime import date
from typing import Any

import httpx
import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.core_staff.models import Gender
from app.modules.settings.models import SchoolSettings
from app.modules.users.models import UserType
from tests.factories import Factory, auth_headers
from tests.modules.hostel.helpers import API, H, allocate, build, detail, err, ok, pay

pytestmark = pytest.mark.asyncio


async def test_allocate_checks_beds_gender_and_bills_terms(
    client: httpx.AsyncClient, factory: Factory, superadmin_headers: dict[str, str]
) -> None:
    world = await build(client, factory, superadmin_headers, students=3, beds=(2, 3))
    a, b, c = world.students
    first = await allocate(client, world, a)
    assert first["allocation"]["room_no"] == "101"
    assert first["sync"]["created"] == 2
    await allocate(client, world, b)
    full = await allocate(client, world, c, expect=409)
    assert full["error"]["code"] == "room_full"
    assert full["error"]["details"] == {"beds": 2, "allocated": 2}
    again = await allocate(client, world, a, room=1, expect=409)
    assert again["error"]["code"] == "already_allocated"
    girl = await factory.student(gender=Gender.FEMALE)
    await factory.enrollment(girl, year=world.year, class_section=world.cs)
    wrong = await allocate(client, world, girl, room=1, expect=422)
    assert wrong["error"]["code"] == "hostel_gender_mismatch"
    stranger = await factory.student()
    lost = await allocate(client, world, stranger, room=1, expect=422)
    assert lost["error"]["code"] == "not_enrolled"

    info = await detail(client, world, a)
    assert [(x["label"], x["amount"]) for x in info["fee_lines"]] == [
        ("Term 1", "1000.00"),
        ("Term 2", "1000.00"),
    ]
    assert info["fee_lines"][0]["due_date"] == "2030-04-15"
    account = ok(await client.get(f"{API}/fee-collection/students/{a.id}", headers=world.h))
    assert [inv["title"] for inv in account["invoices"]] == ["Hostel fees"]
    # Fewer beds than students in the room is refused.
    room_url = f"{H}/rooms/{world.rooms[0]['id']}"
    shrink = await client.patch(room_url, json={"beds": 1}, headers=world.h)
    assert err(shrink, 409) == "beds_below_allocated"


async def test_transfer_reprices_unpaid_terms_and_keeps_paid_ones(
    client: httpx.AsyncClient, factory: Factory, superadmin_headers: dict[str, str]
) -> None:
    world = await build(client, factory, superadmin_headers, students=1)
    [student] = world.students
    first = await allocate(client, world, student)
    term1 = (await detail(client, world, student))["fee_lines"][0]
    await pay(client, world.h, student, term1["fee_invoice_line_id"], "1000.00")
    url = f"{H}/allocations/{first['allocation']['id']}/transfer"
    body = {"room_id": world.rooms[1]["id"], "effective_date": "2030-06-01"}
    moved = ok(await client.post(url, json=body, headers=world.h))
    assert moved["allocation"]["room_no"] == "102"
    info = await detail(client, world, student)
    assert [(x["label"], x["amount"], x["status"]) for x in info["fee_lines"]] == [
        ("Term 1", "1000.00", "paid"),
        ("Term 2", "800.00", "unpaid"),
    ]
    assert [a["status"] for a in info["allocations"]] == ["transferred", "active"]
    assert info["allocations"][0]["end_date"] == "2030-05-31"


async def test_vacate_refuses_when_a_paid_later_term_would_go(
    client: httpx.AsyncClient, factory: Factory, superadmin_headers: dict[str, str]
) -> None:
    world = await build(client, factory, superadmin_headers, students=1)
    [student] = world.students
    first = await allocate(client, world, student)
    term2 = (await detail(client, world, student))["fee_lines"][1]
    await pay(client, world.h, student, term2["fee_invoice_line_id"], "100.00")
    url = f"{H}/allocations/{first['allocation']['id']}/vacate"
    response = await client.post(url, json={"vacate_date": "2030-06-30"}, headers=world.h)
    assert err(response, 409) == "paid_lines_affected"
    assert response.json()["error"]["details"]["periods"] == ["2030-10-01"]
    # Leaving during term 2 keeps that (paid) term: allowed.
    vacated = ok(await client.post(url, json={"vacate_date": "2030-11-15"}, headers=world.h))
    assert vacated["allocation"]["status"] == "vacated"
    assert vacated["allocation"]["end_date"] == "2030-11-15"
    again = await client.post(url, json={"vacate_date": "2030-11-20"}, headers=world.h)
    assert err(again, 409) == "allocation_closed"


async def test_vacate_removes_unpaid_later_terms(
    client: httpx.AsyncClient, factory: Factory, superadmin_headers: dict[str, str]
) -> None:
    world = await build(client, factory, superadmin_headers, students=1)
    [student] = world.students
    first = await allocate(client, world, student)
    url = f"{H}/allocations/{first['allocation']['id']}/vacate"
    early = await client.post(url, json={"vacate_date": "2029-01-01"}, headers=world.h)
    assert err(early, 422) == "date_outside_year"
    result = ok(await client.post(url, json={"vacate_date": "2030-08-31"}, headers=world.h))
    assert result["sync"]["removed"] == 1
    info = await detail(client, world, student)
    assert [x["label"] for x in info["fee_lines"]] == ["Term 1"]
    # The bed is free again from the next day.
    room = ok(
        await client.get(
            f"{H}/rooms/{world.rooms[0]['id']}",
            params={"academic_year_id": world.year.id},
            headers=world.headers,
        )
    )
    assert room["beds"] == 2


async def test_generate_and_unpriced_rooms(
    client: httpx.AsyncClient, factory: Factory, superadmin_headers: dict[str, str]
) -> None:
    world = await build(client, factory, superadmin_headers, students=2, costs=("1000.00", "0.00"))
    a, b = world.students
    await allocate(client, world, a)
    free = await allocate(client, world, b, room=1)
    assert free["sync"]["created"] == 0
    assert free["sync"]["unpriced_rooms"] == [f"{world.hostel['name']} 102"]
    ok(
        await client.patch(
            f"{H}/rooms/{world.rooms[0]['id']}", json={"cost_per_bed": "1200.00"}, headers=world.h
        )
    )
    result = ok(await client.post(f"{H}/fees/generate", json={}, headers=world.h))
    assert result["students"] == 2
    assert result["updated"] == 2
    assert {x["amount"] for x in (await detail(client, world, a))["fee_lines"]} == {"1200.00"}


async def test_allocation_permissions_and_lists(
    client: httpx.AsyncClient,
    factory: Factory,
    superadmin_headers: dict[str, str],
    headers_for: Any,
) -> None:
    world = await build(client, factory, superadmin_headers, students=2)
    viewer = {**(await headers_for("hostel_room:view")), "X-Academic-Year": str(world.year.id)}
    body = {"student_id": world.students[0].id, "room_id": world.rooms[0]["id"]}
    assert err(await client.post(f"{H}/allocations", json=body, headers=viewer), 403) == (
        "permission_denied"
    )
    created = ok(await client.post(f"{H}/allocations", json=body, headers=world.h), 201)
    assert created["allocation"]["start_date"] == world.year.start_date.isoformat()
    url = f"{H}/allocations/{created['allocation']['id']}/vacate"
    assert err(await client.post(url, json={"vacate_date": "2030-05-01"}, headers=viewer), 403) == (
        "permission_denied"
    )
    rows = ok(
        await client.get(f"{H}/students", params={"class_section_id": world.cs.id}, headers=viewer)
    )
    assert rows["total"] == 2
    assert sum(1 for r in rows["items"] if r["allocation"]) == 1
    listed = ok(
        await client.get(
            f"{H}/allocations", params={"hostel_id": world.hostel["id"]}, headers=viewer
        )
    )
    assert listed["total"] == 1
    gen = await client.post(f"{H}/fees/generate", json={}, headers=viewer)
    assert err(gen, 403) == "permission_denied"


async def test_reports(
    client: httpx.AsyncClient,
    factory: Factory,
    superadmin_headers: dict[str, str],
    headers_for: Any,
) -> None:
    world = await build(client, factory, superadmin_headers, students=2)
    await allocate(client, world, world.students[0])
    await allocate(client, world, world.students[1], room=1)
    by_hostel = ok(await client.get(f"{H}/reports/occupancy", headers=world.h))
    row = next(r for r in by_hostel["rows"] if r["id"] == world.hostel["id"])
    assert (row["beds"], row["occupied"], row["available"]) == (5, 2, 3)
    assert row["occupancy_percent"] == "40.00"
    by_room = ok(
        await client.get(f"{H}/reports/occupancy", params={"group_by": "room"}, headers=world.h)
    )
    assert {
        r["label"]: r["occupied"]
        for r in by_room["rows"]
        if r["hostel_name"] == world.hostel["name"]
    } == {
        "101": 1,
        "102": 1,
    }
    students = ok(await client.get(f"{H}/reports/students", headers=world.h))
    assert students["total"] == 2
    csv = await client.get(f"{H}/reports/students", params={"format": "csv"}, headers=world.h)
    assert csv.status_code == 200
    assert csv.text.startswith("admission_no,student_name")
    assert "attachment" in csv.headers["content-disposition"]
    occ_csv = await client.get(f"{H}/reports/occupancy", params={"format": "csv"}, headers=world.h)
    assert occ_csv.text.startswith("hostel,room")
    viewer = await headers_for("hostel:view")
    assert err(await client.get(f"{H}/reports/students", headers=viewer), 403) == (
        "permission_denied"
    )


async def test_portal_hostel_view(
    client: httpx.AsyncClient,
    db: AsyncSession,
    factory: Factory,
    superadmin_headers: dict[str, str],
) -> None:
    year = await factory.current_academic_year()
    world = await build(client, factory, superadmin_headers, students=3, beds=(3, 2), year=year)
    mine, mate, other = world.students
    await allocate(client, world, mine, start=year.start_date)
    await allocate(client, world, mate, start=year.start_date)
    pupil = auth_headers(await factory.user(user_type=UserType.STUDENT, student=mine))
    family = await factory.guardian(children=[mine])
    parent = auth_headers(await factory.user(user_type=UserType.PARENT, guardian=family))
    view = ok(await client.get(f"{API}/portal/students/{mine.id}/hostel", headers=pupil))
    assert view["allocation"]["room_no"] == "101"
    assert view["allocation"]["roommates"] == 1
    assert mate.first_name not in str(view)
    ok(await client.get(f"{API}/portal/students/{mine.id}/hostel", headers=parent))
    none = ok(
        await client.get(
            f"{API}/portal/students/{other.id}/hostel",
            headers=auth_headers(await factory.user(user_type=UserType.STUDENT, student=other)),
        )
    )
    assert none["allocation"] is None
    for headers in (pupil, parent):
        response = await client.get(f"{API}/portal/students/{mate.id}/hostel", headers=headers)
        assert err(response, 404) == "not_found"
    staff = await client.get(f"{API}/portal/students/{mine.id}/hostel", headers=superadmin_headers)
    assert err(staff, 403) == "permission_denied"
    row = (await db.execute(select(SchoolSettings))).scalar_one()
    row.student_portal = {**(row.student_portal or {}), "hostel_rooms": False}
    await db.flush()
    off = await client.get(f"{API}/portal/students/{mine.id}/hostel", headers=pupil)
    assert err(off, 403) == "feature_disabled"


async def test_allocation_notifies_once_the_event_exists(
    client: httpx.AsyncClient,
    factory: Factory,
    superadmin_headers: dict[str, str],
    monkeypatch: pytest.MonkeyPatch,
    email_outbox: list[Any],
) -> None:
    from app.modules.communications import events

    world = await build(client, factory, superadmin_headers, students=1)
    [student] = world.students
    await factory.guardian(children=[student], guardian_email="family@example.test")
    event = events.EventDef(
        key="hostel_allocated",
        label="Hostel allocated",
        description="test",
        variables={"student_name": "Ann", "hostel": "H", "room_no": "1"},
        default_subject="Room for {{ student_name }}",
        default_email_body="<p>{{ hostel }} room {{ room_no }}</p>",
        default_sms_body="{{ room_no }}",
    )
    monkeypatch.setitem(events.EVENTS_BY_KEY, "hostel_allocated", event)
    await allocate(client, world, student, start=date(2030, 4, 2))
    assert [m.to for m in email_outbox] == [["family@example.test"]]
    assert "room 101" in (email_outbox[0].html_body or "")
