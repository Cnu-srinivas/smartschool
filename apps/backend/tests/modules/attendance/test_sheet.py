from __future__ import annotations

from datetime import timedelta

import httpx
import pytest
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.attendance.models import AttendanceHoliday, StudentAttendance
from app.modules.settings.models import AttendanceMode
from tests.modules.attendance.conftest import (
    SHEET,
    Roster,
    set_extra,
    set_mode,
    today,
    type_ids,
    working_day,
)


async def _count(db: AsyncSession) -> int:
    return int((await db.execute(select(func.count()).select_from(StudentAttendance))).scalar_one())


async def test_read_empty_sheet(client: httpx.AsyncClient, superadmin_headers, roster: Roster):
    day = working_day()
    response = await client.get(
        SHEET,
        headers=superadmin_headers,
        params={"class_section_id": roster.cs.id, "date": day.isoformat()},
    )
    assert response.status_code == 200, response.text
    sheet = response.json()
    assert sheet["can_mark"] is True
    assert sheet["class_section_label"] == roster.cs.label
    assert [r["roll_no"] for r in sheet["rows"]] == ["1", "2", "3"]
    assert all(r["attendance_type_id"] is None for r in sheet["rows"])


async def test_save_is_idempotent_upsert(
    client: httpx.AsyncClient, superadmin_headers, roster: Roster, db: AsyncSession
):
    types = await type_ids(client, superadmin_headers)
    day = working_day()
    body = {
        "class_section_id": roster.cs.id,
        "date": day.isoformat(),
        "mark_all_type_id": types["present"],
        "records": [
            {
                "enrollment_id": roster.enrollments[1].id,
                "attendance_type_id": types["absent"],
                "remark": "Sick",
                "in_time": "08:00:00",
            }
        ],
    }
    first = await client.put(SHEET, headers=superadmin_headers, json=body)
    assert first.status_code == 200, first.text
    assert (first.json()["created"], first.json()["updated"]) == (3, 0)
    rows = {r["enrollment_id"]: r for r in first.json()["sheet"]["rows"]}
    absent = rows[roster.enrollments[1].id]
    assert absent["attendance_type_id"] == types["absent"]
    assert absent["remark"] == "Sick"
    assert absent["in_time"] is None  # cleared for non-present types

    again = await client.put(SHEET, headers=superadmin_headers, json=body)
    assert again.json()["created"] == 0
    assert again.json()["unchanged"] == 3
    assert await _count(db) == 3

    body["records"][0]["attendance_type_id"] = types["late"]
    changed = await client.put(SHEET, headers=superadmin_headers, json=body)
    assert (changed.json()["created"], changed.json()["updated"]) == (0, 1)
    assert await _count(db) == 3

    logs = await client.get(
        "/api/v1/audit-logs",
        headers=superadmin_headers,
        params={"entity_type": "attendance_sheet"},
    )
    assert logs.json()["total"] >= 2


async def test_unique_constraint_includes_null_period(
    db: AsyncSession, roster: Roster, client, superadmin_headers
):
    types = await type_ids(client, superadmin_headers)
    day = working_day()
    for _ in range(2):
        db.add(
            StudentAttendance(
                enrollment_id=roster.enrollments[0].id,
                class_section_id=roster.cs.id,
                date=day,
                attendance_type_id=types["present"],
            )
        )
    with pytest.raises(IntegrityError):
        async with db.begin_nested():
            await db.flush()


async def test_add_only_role_cannot_change_saved_attendance(
    client: httpx.AsyncClient, headers_for, roster: Roster, superadmin_headers
):
    types = await type_ids(client, superadmin_headers)
    adder = await headers_for("student_attendance:view", "student_attendance:add")
    day = working_day()
    body = {
        "class_section_id": roster.cs.id,
        "date": day.isoformat(),
        "mark_all_type_id": types["present"],
    }
    assert (await client.put(SHEET, headers=adder, json=body)).status_code == 200
    body["mark_all_type_id"] = types["absent"]
    denied = await client.put(SHEET, headers=adder, json=body)
    assert denied.status_code == 403
    assert denied.json()["error"]["code"] == "permission_denied"

    editor = await headers_for("student_attendance:edit")
    assert (await client.put(SHEET, headers=editor, json=body)).status_code == 200


async def test_permissions(client: httpx.AsyncClient, headers_for, roster: Roster):
    nobody = await headers_for()
    viewer = await headers_for("student_attendance:view")
    params = {"class_section_id": roster.cs.id, "date": working_day().isoformat()}
    assert (await client.get(SHEET, headers=nobody, params=params)).status_code == 403
    assert (await client.get(SHEET, headers=viewer, params=params)).status_code == 200
    body = {**params, "mark_all_type_id": 1}
    response = await client.put(SHEET, headers=viewer, json=body)
    assert response.status_code == 403
    assert response.json()["error"]["code"] == "permission_denied"


async def test_locks_future_holiday_and_edit_window(
    client: httpx.AsyncClient,
    superadmin_headers,
    headers_for,
    roster: Roster,
    db: AsyncSession,
):
    types = await type_ids(client, superadmin_headers)

    def body(day):
        return {
            "class_section_id": roster.cs.id,
            "date": day.isoformat(),
            "mark_all_type_id": types["present"],
        }

    future = await client.put(
        SHEET, headers=superadmin_headers, json=body(today() + timedelta(days=1))
    )
    assert future.status_code == 409
    assert future.json()["error"]["code"] == "future_date"

    holiday_day = working_day()
    db.add(AttendanceHoliday(date=holiday_day, name="Founders day"))
    await db.flush()
    blocked = await client.put(SHEET, headers=superadmin_headers, json=body(holiday_day))
    assert blocked.json()["error"]["code"] == "holiday"
    sheet = await client.get(
        SHEET,
        headers=superadmin_headers,
        params={"class_section_id": roster.cs.id, "date": holiday_day.isoformat()},
    )
    assert sheet.json()["is_holiday"] is True
    assert sheet.json()["holiday_name"] == "Founders day"

    await set_extra(db, edit_window_days=0)
    old = working_day(3)
    teacher = await headers_for("student_attendance:view", "student_attendance:add")
    closed = await client.put(SHEET, headers=teacher, json=body(old))
    assert closed.status_code == 409
    assert closed.json()["error"]["code"] == "edit_window_closed"
    # Superadmins may correct old records.
    assert (await client.put(SHEET, headers=superadmin_headers, json=body(old))).status_code == 200


async def test_validation(client: httpx.AsyncClient, superadmin_headers, roster: Roster, factory):
    types = await type_ids(client, superadmin_headers)
    day = working_day().isoformat()
    other = await factory.enrollment(await factory.student())
    response = await client.put(
        SHEET,
        headers=superadmin_headers,
        json={
            "class_section_id": roster.cs.id,
            "date": day,
            "records": [{"enrollment_id": other.id, "attendance_type_id": types["present"]}],
        },
    )
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "not_enrolled"

    holiday_type = await client.put(
        SHEET,
        headers=superadmin_headers,
        json={"class_section_id": roster.cs.id, "date": day, "mark_all_type_id": types["holiday"]},
    )
    assert holiday_type.json()["error"]["code"] == "invalid_type"

    duplicate = await client.put(
        SHEET,
        headers=superadmin_headers,
        json={
            "class_section_id": roster.cs.id,
            "date": day,
            "records": [
                {"enrollment_id": roster.enrollments[0].id, "attendance_type_id": types["present"]},
                {"enrollment_id": roster.enrollments[0].id, "attendance_type_id": types["absent"]},
            ],
        },
    )
    assert duplicate.status_code == 422
    assert duplicate.json()["error"]["code"] == "validation_error"

    empty = await client.put(
        SHEET, headers=superadmin_headers, json={"class_section_id": roster.cs.id, "date": day}
    )
    assert empty.status_code == 422

    missing = await client.get(
        SHEET, headers=superadmin_headers, params={"class_section_id": 999999, "date": day}
    )
    assert missing.status_code == 404


async def test_period_mode(
    client: httpx.AsyncClient, superadmin_headers, roster: Roster, db: AsyncSession
):
    types = await type_ids(client, superadmin_headers)
    await set_mode(db, AttendanceMode.PERIOD)
    day = working_day().isoformat()
    base = {"class_section_id": roster.cs.id, "date": day, "mark_all_type_id": types["present"]}
    required = await client.put(SHEET, headers=superadmin_headers, json=base)
    assert required.status_code == 422
    assert required.json()["error"]["code"] == "period_required"

    for period in (1, 2):
        ok = await client.put(
            SHEET,
            headers=superadmin_headers,
            json={**base, "period_id": period, "period_label": f"P{period}"},
        )
        assert ok.status_code == 200, ok.text
        assert ok.json()["sheet"]["period_id"] == period
    assert await _count(db) == 6

    await set_mode(db, AttendanceMode.DAILY)
    not_allowed = await client.put(SHEET, headers=superadmin_headers, json={**base, "period_id": 1})
    assert not_allowed.json()["error"]["code"] == "period_not_allowed"


async def test_by_date_and_csv(
    client: httpx.AsyncClient, superadmin_headers, headers_for, roster: Roster
):
    types = await type_ids(client, superadmin_headers)
    day = working_day().isoformat()
    await client.put(
        SHEET,
        headers=superadmin_headers,
        json={"class_section_id": roster.cs.id, "date": day, "mark_all_type_id": types["present"]},
    )
    viewer = await headers_for("attendance_by_date:view")
    params = {"class_section_id": roster.cs.id, "date": day}
    response = await client.get("/api/v1/attendance/by-date", headers=viewer, params=params)
    assert response.status_code == 200
    assert all(r["attendance_type_id"] == types["present"] for r in response.json()["rows"])
    csv = await client.get(
        "/api/v1/attendance/by-date", headers=viewer, params={**params, "format": "csv"}
    )
    assert csv.headers["content-type"].startswith("text/csv")
    assert "Present" in csv.text
    denied = await client.get(
        "/api/v1/attendance/by-date", headers=await headers_for(), params=params
    )
    assert denied.status_code == 403
