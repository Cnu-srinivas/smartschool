"""Transport reports (JSON + CSV) and the student / parent portal view."""

from __future__ import annotations

from typing import Any

import httpx
import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.settings.models import SchoolSettings
from app.modules.users.models import UserType
from tests.factories import Factory, auth_headers
from tests.modules.transport.helpers import API, T, assign, build, err, ok

pytestmark = pytest.mark.asyncio


async def set_flags(db: AsyncSession, column: str, **flags: bool) -> None:
    row = (await db.execute(select(SchoolSettings))).scalar_one()
    setattr(row, column, {**(getattr(row, column) or {}), **flags})
    await db.flush()


async def test_students_report_and_csv(
    client: httpx.AsyncClient,
    factory: Factory,
    superadmin_headers: dict[str, str],
    headers_for: Any,
) -> None:
    world = await build(client, factory, superadmin_headers, students=3)
    a, b, c = world.students
    family = await factory.guardian(children=[a], guardian_phone="+15559999", guardian_name="Pat")
    assert family.id
    await assign(client, world, a, point=0)
    await assign(client, world, b, point=1, vehicle=False)
    report = ok(await client.get(f"{T}/reports/students", headers=world.h))
    assert report["total"] == 2
    rows = {r["student_id"]: r for r in report["items"]}
    assert rows[a.id]["guardian_phone"] == "+15559999"
    assert rows[a.id]["vehicle_no"] == world.vehicle["vehicle_no"]
    assert rows[a.id]["pickup_time"] == "07:10:00"
    assert rows[a.id]["monthly_fee"] == "500.00"
    # Students without a vehicle are listed too (legacy dropped them).
    assert rows[b.id]["vehicle_no"] is None
    assert rows[b.id]["stop_order"] == 2
    filtered = ok(
        await client.get(
            f"{T}/reports/students",
            params={"pickup_point_id": world.points[1]["id"]},
            headers=world.h,
        )
    )
    assert [r["student_id"] for r in filtered["items"]] == [b.id]
    outside = await client.get(
        f"{T}/reports/students", params={"as_of": "2020-01-01"}, headers=world.h
    )
    assert err(outside, 422) == "date_outside_year"

    csv = await client.get(f"{T}/reports/students", params={"format": "csv"}, headers=world.h)
    assert csv.status_code == 200
    assert csv.headers["content-type"].startswith("text/csv")
    assert "attachment" in csv.headers["content-disposition"]
    lines = csv.text.strip().splitlines()
    assert lines[0].startswith("admission_no,student_name")
    assert len(lines) == 3
    assert c.admission_no not in csv.text

    viewer = await headers_for("route:view")
    assert err(await client.get(f"{T}/reports/students", headers=viewer), 403) == (
        "permission_denied"
    )


async def test_summary_report(
    client: httpx.AsyncClient, factory: Factory, superadmin_headers: dict[str, str]
) -> None:
    world = await build(client, factory, superadmin_headers, students=2)
    await assign(client, world, world.students[0])
    await assign(client, world, world.students[1], point=1, vehicle=False)
    by_route = ok(await client.get(f"{T}/reports/summary", headers=world.h))
    row = next(r for r in by_route["rows"] if r["id"] == world.route["id"])
    assert row["students"] == 2
    assert row["vehicles"] == 1
    assert row["capacity"] == 30
    by_vehicle = ok(
        await client.get(f"{T}/reports/summary", params={"group_by": "vehicle"}, headers=world.h)
    )
    counts = {r["id"]: r["students"] for r in by_vehicle["rows"]}
    assert counts[world.vehicle["id"]] == 1
    assert counts[None] == 1
    by_point = ok(
        await client.get(
            f"{T}/reports/summary", params={"group_by": "pickup_point"}, headers=world.h
        )
    )
    fee = {r["id"]: r["monthly_fee"] for r in by_point["rows"]}
    assert fee[world.points[1]["id"]] == "700.00"
    csv = await client.get(
        f"{T}/reports/summary", params={"group_by": "vehicle", "format": "csv"}, headers=world.h
    )
    assert csv.status_code == 200
    assert csv.text.startswith("vehicle,students")
    bad = await client.get(f"{T}/reports/summary", params={"group_by": "x"}, headers=world.h)
    assert err(bad, 422) == "validation_error"


async def test_portal_shows_only_own_transport(
    client: httpx.AsyncClient,
    db: AsyncSession,
    factory: Factory,
    superadmin_headers: dict[str, str],
) -> None:
    year = await factory.current_academic_year()
    world = await build(client, factory, superadmin_headers, students=2, year=year)
    mine, other = world.students
    await assign(client, world, mine, point=1, start=year.start_date)
    await assign(client, world, other, point=0, start=year.start_date)
    pupil = auth_headers(await factory.user(user_type=UserType.STUDENT, student=mine))
    family = await factory.guardian(children=[mine])
    parent = auth_headers(await factory.user(user_type=UserType.PARENT, guardian=family))

    view = ok(await client.get(f"{API}/portal/students/{mine.id}/transport", headers=pupil))
    assert view["assignment"]["pickup_point_name"] == world.points[1]["name"]
    assert view["assignment"]["pickup_time"] == "07:20:00"
    assert view["assignment"]["monthly_fee"] == "700.00"
    assert [s["is_mine"] for s in view["stops"]] == [False, True]
    assert view["vehicles"] == [
        {
            "vehicle_no": world.vehicle["vehicle_no"],
            "model": None,
            "driver_name": "Sam Driver",
            "driver_phone": "+15550001",
        }
    ]
    # No other student's personal data in the view.
    assert other.first_name not in str(view)
    assert ok(await client.get(f"{API}/portal/students/{mine.id}/transport", headers=parent))
    for headers in (pupil, parent):
        response = await client.get(f"{API}/portal/students/{other.id}/transport", headers=headers)
        assert err(response, 404) == "not_found"
    staff = await client.get(
        f"{API}/portal/students/{mine.id}/transport", headers=superadmin_headers
    )
    assert err(staff, 403) == "permission_denied"

    await set_flags(db, "parent_portal", transport_routes=False)
    off = await client.get(f"{API}/portal/students/{mine.id}/transport", headers=parent)
    assert err(off, 403) == "feature_disabled"
    assert ok(await client.get(f"{API}/portal/students/{mine.id}/transport", headers=pupil))
    await set_flags(db, "modules", transport=False)
    off = await client.get(f"{API}/portal/students/{mine.id}/transport", headers=pupil)
    assert err(off, 403) == "feature_disabled"


async def test_portal_without_transport(
    client: httpx.AsyncClient, factory: Factory, superadmin_headers: dict[str, str]
) -> None:
    kid = await factory.student()
    pupil = auth_headers(await factory.user(user_type=UserType.STUDENT, student=kid))
    view = ok(await client.get(f"{API}/portal/students/{kid.id}/transport", headers=pupil))
    assert view["assignment"] is None
    assert view["stops"] == []
    assert view["vehicles"] == []
    assert err(await client.get(f"{API}/portal/students/{kid.id}/transport"), 401) in (
        "unauthorized",
        "invalid_token",
    )
