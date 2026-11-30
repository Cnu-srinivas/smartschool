"""Staff attendance: types, daily grid, upsert, monthly register."""

from __future__ import annotations

from datetime import date, timedelta
from typing import Any

import httpx

from tests.factories import Factory
from tests.modules.hr.conftest import API, HrFactory, error_code


def last_weekday() -> date:
    day = date.today() - timedelta(days=1)
    while day.weekday() >= 5:
        day -= timedelta(days=1)
    return day


async def types_by_code(client: httpx.AsyncClient, headers: dict[str, str]) -> dict[str, int]:
    res = await client.get(f"{API}/staff-attendance-types", headers=headers)
    assert res.status_code == 200
    return {t["code"]: t["id"] for t in res.json()}


async def test_default_types_and_type_crud(
    client: httpx.AsyncClient, superadmin_headers: dict[str, str], headers_for: Any
) -> None:
    codes = await types_by_code(client, superadmin_headers)
    assert {"P", "L", "A", "F", "H", "LV"} <= set(codes)
    res = await client.post(
        f"{API}/staff-attendance-types",
        json={"name": "Remote", "code": "rw", "category": "present"},
        headers=superadmin_headers,
    )
    assert res.status_code == 201
    assert res.json()["code"] == "RW"
    dup = await client.post(
        f"{API}/staff-attendance-types",
        json={"name": "Other", "code": "RW", "category": "present"},
        headers=superadmin_headers,
    )
    assert dup.status_code == 409
    upd = await client.patch(
        f"{API}/staff-attendance-types/{res.json()['id']}",
        json={"is_active": False},
        headers=superadmin_headers,
    )
    assert upd.json()["is_active"] is False
    bad = await client.post(
        f"{API}/staff-attendance-types",
        json={"name": "X", "code": "X", "category": "nope"},
        headers=superadmin_headers,
    )
    assert bad.status_code == 422
    viewer = await headers_for("staff_attendance:view")
    denied = await client.post(
        f"{API}/staff-attendance-types",
        json={"name": "Y", "code": "Y", "category": "present"},
        headers=viewer,
    )
    assert denied.status_code == 403


async def test_grid_and_upsert(
    client: httpx.AsyncClient, superadmin_headers: dict[str, str], hr: HrFactory, factory: Factory
) -> None:
    dep = await hr.department()
    a = await hr.staff(first_name="Aa", department_id=dep.id)
    b = await hr.staff(first_name="Bb", department_id=dep.id)
    lt = await hr.leave_type()
    day = last_weekday()
    await hr.leave(b, lt, day, day, 1)
    codes = await types_by_code(client, superadmin_headers)

    grid = await client.get(
        f"{API}/staff-attendance",
        headers=superadmin_headers,
        params={"date": day.isoformat(), "department_id": dep.id},
    )
    assert grid.status_code == 200
    rows = {r["staff_id"]: r for r in grid.json()["rows"]}
    assert set(rows) == {a.id, b.id}
    assert rows[b.id]["on_leave"] is True
    assert grid.json()["already_marked"] is False

    body = {
        "date": day.isoformat(),
        "entries": [
            {
                "staff_id": a.id,
                "attendance_type_id": codes["P"],
                "in_time": "08:00",
                "out_time": "16:00",
            },
            {"staff_id": b.id, "attendance_type_id": codes["LV"], "remark": "approved leave"},
        ],
    }
    res = await client.put(f"{API}/staff-attendance", json=body, headers=superadmin_headers)
    assert res.status_code == 200, res.text
    assert res.json() == {"created": 2, "updated": 0}
    body["entries"][0]["attendance_type_id"] = codes["L"]
    res = await client.put(f"{API}/staff-attendance", json=body, headers=superadmin_headers)
    assert res.json() == {"created": 0, "updated": 2}
    grid = await client.get(
        f"{API}/staff-attendance",
        headers=superadmin_headers,
        params={"date": day.isoformat(), "department_id": dep.id},
    )
    rows = {r["staff_id"]: r for r in grid.json()["rows"]}
    assert rows[a.id]["attendance_type_id"] == codes["L"]
    assert rows[a.id]["in_time"] == "08:00:00"
    assert grid.json()["already_marked"] is True


async def test_save_validation_and_permissions(
    client: httpx.AsyncClient, superadmin_headers: dict[str, str], hr: HrFactory, headers_for: Any
) -> None:
    staff = await hr.staff()
    codes = await types_by_code(client, superadmin_headers)
    future = (date.today() + timedelta(days=3)).isoformat()
    res = await client.put(
        f"{API}/staff-attendance",
        json={
            "date": future,
            "entries": [{"staff_id": staff.id, "attendance_type_id": codes["P"]}],
        },
        headers=superadmin_headers,
    )
    assert res.status_code == 422
    day = last_weekday().isoformat()
    res = await client.put(
        f"{API}/staff-attendance",
        json={
            "date": day,
            "entries": [
                {
                    "staff_id": staff.id,
                    "attendance_type_id": codes["P"],
                    "in_time": "10:00",
                    "out_time": "09:00",
                }
            ],
        },
        headers=superadmin_headers,
    )
    assert res.status_code == 422
    res = await client.put(
        f"{API}/staff-attendance",
        json={"date": day, "entries": [{"staff_id": staff.id, "attendance_type_id": 999999}]},
        headers=superadmin_headers,
    )
    assert res.status_code == 422
    disabled = await hr.staff(is_active=False)
    res = await client.put(
        f"{API}/staff-attendance",
        json={
            "date": day,
            "entries": [{"staff_id": disabled.id, "attendance_type_id": codes["P"]}],
        },
        headers=superadmin_headers,
    )
    assert res.status_code == 422

    viewer = await headers_for("staff_attendance:view")
    res = await client.put(
        f"{API}/staff-attendance",
        json={"date": day, "entries": [{"staff_id": staff.id, "attendance_type_id": codes["P"]}]},
        headers=viewer,
    )
    assert res.status_code == 403
    adder = await headers_for("staff_attendance:add")
    res = await client.put(
        f"{API}/staff-attendance",
        json={"date": day, "entries": [{"staff_id": staff.id, "attendance_type_id": codes["P"]}]},
        headers=adder,
    )
    assert res.status_code == 200
    again = await client.put(
        f"{API}/staff-attendance",
        json={"date": day, "entries": [{"staff_id": staff.id, "attendance_type_id": codes["A"]}]},
        headers=adder,
    )
    assert again.status_code == 403
    assert error_code(again) == "permission_denied"
    assert (
        await client.get(
            f"{API}/staff-attendance", headers=await headers_for(), params={"date": day}
        )
    ).status_code == 403


async def test_monthly_report_json_and_csv(
    client: httpx.AsyncClient, superadmin_headers: dict[str, str], hr: HrFactory, headers_for: Any
) -> None:
    dep = await hr.department()
    staff = await hr.staff(first_name="=cmd", department_id=dep.id)
    codes = await types_by_code(client, superadmin_headers)
    day = last_weekday()
    await client.put(
        f"{API}/staff-attendance",
        json={
            "date": day.isoformat(),
            "entries": [{"staff_id": staff.id, "attendance_type_id": codes["A"]}],
        },
        headers=superadmin_headers,
    )
    headers = await headers_for("staff_attendance_report:view")
    params = {"year": day.year, "month": day.month, "department_id": dep.id}
    res = await client.get(f"{API}/staff-attendance/report", headers=headers, params=params)
    assert res.status_code == 200
    row = res.json()["rows"][0]
    assert row["days"][str(day.day)] == "A"
    assert row["counts"]["A"] == 1
    csv_res = await client.get(
        f"{API}/staff-attendance/report", headers=headers, params={**params, "format": "csv"}
    )
    assert csv_res.headers["content-type"].startswith("text/csv")
    assert "'=cmd" in csv_res.text  # formula injection neutralised
    bad = await client.get(
        f"{API}/staff-attendance/report", headers=headers, params={"year": day.year, "month": 13}
    )
    assert bad.status_code == 422
    assert (
        await client.get(
            f"{API}/staff-attendance/report",
            headers=await headers_for("staff_attendance:view"),
            params=params,
        )
    ).status_code == 403
