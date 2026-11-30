from __future__ import annotations

from decimal import Decimal

import httpx
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.attendance.models import StudentAttendance
from app.modules.users.models import UserType
from tests.factories import Factory, auth_headers
from tests.modules.attendance.conftest import SHEET, Roster, type_ids, working_day

REPORTS = "/api/v1/attendance/reports"


async def _seed(client, headers, roster: Roster) -> dict[str, int]:
    """Ann: present + half day (75 %), Ben: absent + present (50 %), Cy: late only."""
    types = await type_ids(client, headers)
    d1, d2 = working_day(1), working_day()
    if d1 == d2:  # pragma: no cover - only if yesterday was Sunday and today Monday
        d1 = working_day(2)
    plan = {
        d1: [types["present"], types["absent"], types["late"]],
        d2: [types["half_day"], types["present"], None],
    }
    for day, marks in plan.items():
        records = [
            {"enrollment_id": e.id, "attendance_type_id": t}
            for e, t in zip(roster.enrollments, marks, strict=True)
            if t is not None
        ]
        response = await client.put(
            SHEET,
            headers=headers,
            json={"class_section_id": roster.cs.id, "date": day.isoformat(), "records": records},
        )
        assert response.status_code == 200, response.text
    return types


async def test_monthly_register(
    client: httpx.AsyncClient, superadmin_headers, roster: Roster, headers_for
):
    await _seed(client, superadmin_headers, roster)
    day = working_day()
    params = {"class_section_id": roster.cs.id, "year": day.year, "month": day.month}
    response = await client.get(
        f"{REPORTS}/monthly-register", headers=superadmin_headers, params=params
    )
    assert response.status_code == 200, response.text
    report = response.json()
    rows = {r["full_name"]: r for r in report["rows"]}
    ann = rows[roster.students[0].full_name]
    if working_day(1).month == day.month:
        assert ann["working_days"] == 2
        assert Decimal(ann["present_days"]) == Decimal("1.50")
        assert Decimal(ann["percentage"]) == Decimal("75.00")
    assert ann["marks"][day.day - 1] == "F"
    assert len(ann["marks"]) == len(report["days"])

    csv = await client.get(
        f"{REPORTS}/monthly-register",
        headers=superadmin_headers,
        params={**params, "format": "csv"},
    )
    assert csv.status_code == 200
    assert csv.headers["content-type"].startswith("text/csv")
    assert "admission_no" in csv.text.splitlines()[0]

    denied = await client.get(
        f"{REPORTS}/monthly-register",
        headers=await headers_for("student_attendance:view"),
        params=params,
    )
    assert denied.status_code == 403
    invalid = await client.get(
        f"{REPORTS}/monthly-register", headers=superadmin_headers, params={**params, "month": 13}
    )
    assert invalid.status_code == 422


async def test_student_summary_and_type_filter(
    client: httpx.AsyncClient, superadmin_headers, roster: Roster, headers_for
):
    types = await _seed(client, superadmin_headers, roster)
    viewer = await headers_for("student_attendance_type_report:view")
    params = {
        "class_section_id": roster.cs.id,
        "date_from": working_day(2).isoformat(),
        "date_to": working_day().isoformat(),
    }
    response = await client.get(f"{REPORTS}/student-summary", headers=viewer, params=params)
    assert response.status_code == 200
    rows = {r["full_name"]: r for r in response.json()["rows"]}
    ben = rows[roster.students[1].full_name]
    assert ben["counts"]["absent"] == 1
    assert Decimal(ben["percentage"]) == Decimal("50.00")
    cy = rows[roster.students[2].full_name]
    assert Decimal(cy["percentage"]) == Decimal("100.00")

    only_absent = await client.get(
        f"{REPORTS}/student-summary",
        headers=viewer,
        params={**params, "attendance_type_id": types["absent"]},
    )
    assert [r["full_name"] for r in only_absent.json()["rows"]] == [roster.students[1].full_name]

    backwards = await client.get(
        f"{REPORTS}/student-summary",
        headers=viewer,
        params={**params, "date_from": params["date_to"], "date_to": "2000-01-01"},
    )
    assert backwards.status_code == 422
    csv = await client.get(
        f"{REPORTS}/student-summary", headers=viewer, params={**params, "format": "csv"}
    )
    assert csv.text.splitlines()[0].startswith("﻿admission_no") or "admission_no" in csv.text
    assert (
        await client.get(f"{REPORTS}/student-summary", headers=await headers_for(), params=params)
    ).status_code == 403


async def test_daily_summary(
    client: httpx.AsyncClient, superadmin_headers, roster: Roster, headers_for
):
    await _seed(client, superadmin_headers, roster)
    viewer = await headers_for("daily_attendance_report:view")
    response = await client.get(
        f"{REPORTS}/daily-summary", headers=viewer, params={"date": working_day().isoformat()}
    )
    assert response.status_code == 200
    row = next(r for r in response.json()["rows"] if r["class_section_id"] == roster.cs.id)
    assert (row["enrolled"], row["marked"], row["not_marked"]) == (3, 2, 1)
    assert (row["present"], row["absent"]) == (2, 0)
    assert Decimal(row["percentage"]) == Decimal("75.00")  # (0.5 + 1) / 2
    csv = await client.get(
        f"{REPORTS}/daily-summary",
        headers=viewer,
        params={"date": working_day().isoformat(), "format": "csv"},
    )
    assert roster.cs.label in csv.text
    assert (
        await client.get(
            f"{REPORTS}/daily-summary", headers=await headers_for(), params={"date": "2025-01-01"}
        )
    ).status_code == 403


async def test_period_summary(
    client: httpx.AsyncClient, superadmin_headers, roster: Roster, db: AsyncSession, headers_for
):
    types = await type_ids(client, superadmin_headers)
    for period, type_code in ((1, "present"), (2, "absent")):
        db.add(
            StudentAttendance(
                enrollment_id=roster.enrollments[0].id,
                class_section_id=roster.cs.id,
                date=working_day(),
                period_id=period,
                attendance_type_id=types[type_code],
            )
        )
    await db.flush()
    viewer = await headers_for("student_period_attendance_report:view")
    response = await client.get(
        f"{REPORTS}/period-summary",
        headers=viewer,
        params={
            "class_section_id": roster.cs.id,
            "date_from": working_day().isoformat(),
            "date_to": working_day().isoformat(),
        },
    )
    assert response.status_code == 200
    [row] = response.json()["rows"]
    assert row["working_periods"] == 2
    assert Decimal(row["percentage"]) == Decimal("50.00")


async def test_portal_attendance_month(
    client: httpx.AsyncClient, superadmin_headers, roster: Roster, factory: Factory
):
    await _seed(client, superadmin_headers, roster)
    kid = roster.students[0]
    pupil = auth_headers(await factory.user(user_type=UserType.STUDENT, student=kid))
    day = working_day()
    url = f"/api/v1/portal/students/{kid.id}/attendance"
    response = await client.get(url, headers=pupil, params={"year": day.year, "month": day.month})
    assert response.status_code == 200
    assert response.json()["marks"][day.day - 1] == "F"
    other = f"/api/v1/portal/students/{roster.students[1].id}/attendance"
    assert (
        await client.get(other, headers=pupil, params={"year": day.year, "month": day.month})
    ).status_code == 404


async def test_types_crud(client: httpx.AsyncClient, superadmin_headers, headers_for):
    types = await type_ids(client, superadmin_headers)
    assert {"present", "absent", "late", "half_day", "leave", "holiday"} <= set(types)
    editor = await headers_for("student_attendance:edit")
    created = await client.post(
        "/api/v1/attendance/types",
        headers=editor,
        json={
            "code": "late_excused",
            "name": "Late (excused)",
            "short_code": "LE",
            "counts_as_present": True,
        },
    )
    assert created.status_code == 201, created.text
    dup = await client.post(
        "/api/v1/attendance/types",
        headers=editor,
        json={"code": "late_excused", "name": "x", "short_code": "X"},
    )
    assert dup.status_code == 409
    bad = await client.post(
        "/api/v1/attendance/types",
        headers=editor,
        json={"code": "Bad Code", "name": "x", "short_code": "X"},
    )
    assert bad.status_code == 422
    weight = await client.patch(
        f"/api/v1/attendance/types/{created.json()['id']}",
        headers=editor,
        json={"present_weight": "0.75"},
    )
    assert weight.json()["present_weight"] == "0.75"
    system = await client.delete(f"/api/v1/attendance/types/{types['absent']}", headers=editor)
    assert system.status_code == 409
    deactivate = await client.patch(
        f"/api/v1/attendance/types/{types['present']}", headers=editor, json={"is_active": False}
    )
    assert deactivate.status_code == 409
    assert (
        await client.delete(f"/api/v1/attendance/types/{created.json()['id']}", headers=editor)
    ).status_code == 204
    viewer = await headers_for("student_attendance:view")
    assert (
        await client.post(
            "/api/v1/attendance/types",
            headers=viewer,
            json={"code": "zz", "name": "z", "short_code": "Z"},
        )
    ).status_code == 403


async def test_holidays_settings_and_section_settings(
    client: httpx.AsyncClient, superadmin_headers, roster: Roster, headers_for
):
    editor = await headers_for("student_attendance:view", "student_attendance:edit")
    created = await client.post(
        "/api/v1/attendance/holidays",
        headers=editor,
        json={"date": "2030-01-26", "name": "Republic Day"},
    )
    assert created.status_code == 201
    dup = await client.post(
        "/api/v1/attendance/holidays", headers=editor, json={"date": "2030-01-26", "name": "x"}
    )
    assert dup.status_code == 409
    listed = await client.get("/api/v1/attendance/holidays", headers=editor)
    assert listed.json()["total"] >= 1
    assert (
        await client.delete(f"/api/v1/attendance/holidays/{created.json()['id']}", headers=editor)
    ).status_code == 204

    settings = await client.patch(
        "/api/v1/attendance/settings",
        headers=editor,
        json={"edit_window_days": 3, "weekly_off_days": [5, 6, 6]},
    )
    assert settings.json()["weekly_off_days"] == [5, 6]
    assert settings.json()["edit_window_days"] == 3
    bad = await client.patch(
        "/api/v1/attendance/settings", headers=editor, json={"weekly_off_days": [7]}
    )
    assert bad.status_code == 422

    section = await client.put(
        f"/api/v1/attendance/class-section-settings/{roster.cs.id}",
        headers=editor,
        json={"cutoff_time": "10:30:00", "late_after": "08:15:00"},
    )
    assert section.json()["cutoff_time"] == "10:30:00"
    all_settings = await client.get("/api/v1/attendance/class-section-settings", headers=editor)
    assert any(s["class_section_id"] == roster.cs.id for s in all_settings.json())
    students = await client.get(
        f"/api/v1/attendance/class-sections/{roster.cs.id}/students", headers=editor
    )
    assert [o["id"] for o in students.json()] == [e.id for e in roster.enrollments]
    subjects = await client.get("/api/v1/attendance/subjects", headers=editor)
    assert subjects.status_code == 200
    options = await client.get("/api/v1/attendance/class-sections", headers=editor)
    assert any(o["id"] == roster.cs.id for o in options.json())
    viewer = await headers_for("student_attendance:view")
    assert (
        await client.patch("/api/v1/attendance/settings", headers=viewer, json={})
    ).status_code == 403
