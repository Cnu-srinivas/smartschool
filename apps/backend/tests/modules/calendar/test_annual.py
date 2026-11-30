"""Holiday types and annual calendar entries, including the attendance holiday sync."""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from datetime import timedelta

import httpx
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.attendance.models import AttendanceHoliday
from tests.factories import Factory
from tests.modules.calendar.conftest import (
    API,
    code,
    create_entry,
    holiday_type_id,
    holidays,
    in_year,
)

Headers = Callable[..., Awaitable[dict[str, str]]]


async def test_holiday_types_defaults_crud_and_delete_guard(
    client: httpx.AsyncClient, superadmin_headers: dict[str, str], factory: Factory
) -> None:
    res = await client.get(f"{API}/holiday-types", headers=superadmin_headers)
    assert res.status_code == 200
    names = {t["name"]: t for t in res.json()["items"]}
    assert {"Holiday", "Vacation", "Activity"} <= names.keys()
    assert names["Holiday"]["counts_as_holiday"] is True
    assert names["Activity"]["counts_as_holiday"] is False

    res = await client.post(
        f"{API}/holiday-types",
        json={"name": "Exam break", "color": "#AA00ff", "counts_as_holiday": True},
        headers=superadmin_headers,
    )
    assert res.status_code == 201, res.text
    type_id = res.json()["id"]
    dup = await client.post(
        f"{API}/holiday-types", json={"name": "exam BREAK"}, headers=superadmin_headers
    )
    assert dup.status_code == 409
    bad_colour = await client.post(
        f"{API}/holiday-types", json={"name": "Y", "color": "red"}, headers=superadmin_headers
    )
    assert bad_colour.status_code == 422

    year = await factory.current_academic_year()
    await create_entry(
        client,
        superadmin_headers,
        holiday_type_id=type_id,
        title="Break",
        start_date=in_year(year.start_date, 10).isoformat(),
    )
    blocked = await client.delete(f"{API}/holiday-types/{type_id}", headers=superadmin_headers)
    assert blocked.status_code == 409
    assert code(blocked) == "in_use"

    unused = await client.post(
        f"{API}/holiday-types", json={"name": "Unused"}, headers=superadmin_headers
    )
    res = await client.delete(
        f"{API}/holiday-types/{unused.json()['id']}", headers=superadmin_headers
    )
    assert res.status_code == 204


async def test_holiday_type_permissions(client: httpx.AsyncClient, headers_for: Headers) -> None:
    reader = await headers_for("annual_calendar:view")
    assert (await client.get(f"{API}/holiday-types", headers=reader)).status_code == 200
    denied = await client.post(f"{API}/holiday-types", json={"name": "Z"}, headers=reader)
    assert denied.status_code == 403
    nobody = await headers_for("calendar_todo:view")
    assert (await client.get(f"{API}/holiday-types", headers=nobody)).status_code == 403


async def test_holiday_entry_creates_moves_and_removes_attendance_holidays(
    client: httpx.AsyncClient,
    superadmin_headers: dict[str, str],
    factory: Factory,
    db: AsyncSession,
) -> None:
    year = await factory.current_academic_year()
    holiday = await holiday_type_id(client, superadmin_headers, "Holiday")
    d1, d3 = in_year(year.start_date, 20), in_year(year.start_date, 22)
    entry = await create_entry(
        client,
        superadmin_headers,
        holiday_type_id=holiday,
        title="Festival",
        start_date=d1.isoformat(),
        end_date=d3.isoformat(),
        is_public=True,
    )
    assert entry["days"] == 3
    assert entry["holiday_days"] == 3
    assert entry["holiday_type"]["color"]
    rows = await holidays(db)
    assert all((d1 + timedelta(days=i), None) in rows for i in range(3))
    assert rows[(d1, None)].name == "Festival"

    # Visible through the attendance module's own API (single source of truth).
    res = await client.get(
        "/api/v1/attendance/holidays",
        params={"date_from": d1.isoformat(), "date_to": d3.isoformat()},
        headers=superadmin_headers,
    )
    assert res.json()["total"] == 3

    # Shrink + rename: the dropped day disappears, the others are renamed.
    res = await client.patch(
        f"{API}/annual-entries/{entry['id']}",
        json={"end_date": (d1 + timedelta(days=1)).isoformat(), "title": "Festival (2 days)"},
        headers=superadmin_headers,
    )
    assert res.status_code == 200, res.text
    assert res.json()["holiday_days"] == 2
    rows = await holidays(db)
    assert (d3, None) not in rows
    assert rows[(d1, None)].name == "Festival (2 days)"

    res = await client.delete(f"{API}/annual-entries/{entry['id']}", headers=superadmin_headers)
    assert res.status_code == 204
    rows = await holidays(db)
    assert (d1, None) not in rows
    assert (
        await client.get(f"{API}/annual-entries/{entry['id']}", headers=superadmin_headers)
    ).status_code == 404


async def test_existing_and_overlapping_holidays_are_respected(
    client: httpx.AsyncClient,
    superadmin_headers: dict[str, str],
    factory: Factory,
    db: AsyncSession,
) -> None:
    year = await factory.current_academic_year()
    vacation = await holiday_type_id(client, superadmin_headers, "Vacation")
    manual_day = in_year(year.start_date, 40)
    db.add(AttendanceHoliday(date=manual_day, name="Added by hand"))
    await db.flush()

    long = await create_entry(
        client,
        superadmin_headers,
        holiday_type_id=vacation,
        title="Long break",
        start_date=in_year(year.start_date, 39).isoformat(),
        end_date=in_year(year.start_date, 42).isoformat(),
    )
    # The hand-made day is not taken over.
    assert long["holiday_days"] == 3
    overlapping = await create_entry(
        client,
        superadmin_headers,
        holiday_type_id=vacation,
        title="Overlap",
        start_date=in_year(year.start_date, 42).isoformat(),
        end_date=in_year(year.start_date, 43).isoformat(),
    )
    assert overlapping["holiday_days"] == 1  # day 42 already belongs to "Long break"

    res = await client.delete(f"{API}/annual-entries/{long['id']}", headers=superadmin_headers)
    assert res.status_code == 204
    rows = await holidays(db)
    assert rows[(manual_day, None)].name == "Added by hand"  # never removed
    assert (in_year(year.start_date, 39), None) not in rows
    # Day 42 is still off: the overlapping entry took it over.
    assert rows[(in_year(year.start_date, 42), None)].name == "Overlap"
    res = await client.get(f"{API}/annual-entries/{overlapping['id']}", headers=superadmin_headers)
    assert res.json()["holiday_days"] == 2


async def test_class_section_audience_and_type_flag_resync(
    client: httpx.AsyncClient,
    superadmin_headers: dict[str, str],
    factory: Factory,
    db: AsyncSession,
) -> None:
    year = await factory.current_academic_year()
    cs1 = await factory.class_section("Grade 10", "A")
    cs2 = await factory.class_section("Grade 11", "B")
    activity = await holiday_type_id(client, superadmin_headers, "Activity")
    day = in_year(year.start_date, 60)

    trip = await create_entry(
        client,
        superadmin_headers,
        holiday_type_id=activity,
        title="Field trip",
        start_date=day.isoformat(),
        audience="class_sections",
        class_section_ids=[cs2.id, cs1.id, cs1.id],
    )
    assert [c["id"] for c in trip["class_sections"]] == sorted([cs1.id, cs2.id])
    assert trip["holiday_days"] == 0  # activities are not days off

    filtered = await client.get(
        f"{API}/annual-entries", params={"class_section_id": cs1.id}, headers=superadmin_headers
    )
    assert trip["id"] in [e["id"] for e in filtered.json()["items"]]

    # Turning "counts as holiday" on creates per-section attendance holidays...
    res = await client.patch(
        f"{API}/holiday-types/{activity}",
        json={"counts_as_holiday": True},
        headers=superadmin_headers,
    )
    assert res.status_code == 200, res.text
    rows = await holidays(db)
    assert (day, cs1.id) in rows
    assert (day, cs2.id) in rows
    assert (day, None) not in rows

    # ...narrowing the audience removes the dropped section's day...
    res = await client.patch(
        f"{API}/annual-entries/{trip['id']}",
        json={"class_section_ids": [cs1.id]},
        headers=superadmin_headers,
    )
    assert res.json()["holiday_days"] == 1
    assert (day, cs2.id) not in await holidays(db)

    # ...and turning it off removes them all.
    await client.patch(
        f"{API}/holiday-types/{activity}",
        json={"counts_as_holiday": False},
        headers=superadmin_headers,
    )
    assert (day, cs1.id) not in await holidays(db)


async def test_entry_validation_and_permissions(
    client: httpx.AsyncClient, headers_for: Headers, factory: Factory
) -> None:
    year = await factory.current_academic_year()
    viewer = await headers_for("annual_calendar:view")
    editor = await headers_for(
        "annual_calendar:view", "annual_calendar:add", "annual_calendar:edit"
    )
    holiday = await holiday_type_id(client, viewer, "Holiday")
    body = {
        "holiday_type_id": holiday,
        "title": "Day off",
        "start_date": in_year(year.start_date, 5).isoformat(),
    }
    denied = await client.post(f"{API}/annual-entries", json=body, headers=viewer)
    assert denied.status_code == 403

    reversed_dates = await client.post(
        f"{API}/annual-entries",
        json={**body, "end_date": in_year(year.start_date, 1).isoformat()},
        headers=editor,
    )
    assert reversed_dates.status_code == 422
    no_sections = await client.post(
        f"{API}/annual-entries", json={**body, "audience": "class_sections"}, headers=editor
    )
    assert no_sections.status_code == 422
    outside = await client.post(
        f"{API}/annual-entries",
        json={**body, "start_date": (year.end_date + timedelta(days=1)).isoformat()},
        headers=editor,
    )
    assert outside.status_code == 422
    assert outside.json()["error"]["details"][0]["loc"] == ["body", "start_date"]
    unknown_cs = await client.post(
        f"{API}/annual-entries",
        json={**body, "audience": "class_sections", "class_section_ids": [999999]},
        headers=editor,
    )
    assert unknown_cs.status_code == 422

    entry = await create_entry(client, editor, **body)
    no_delete = await client.delete(f"{API}/annual-entries/{entry['id']}", headers=editor)
    assert no_delete.status_code == 403
    listing = await client.get(f"{API}/annual-entries", headers=viewer)
    assert entry["id"] in [e["id"] for e in listing.json()["items"]]
    assert listing.json()["items"][0]["academic_year"]["id"] == year.id
