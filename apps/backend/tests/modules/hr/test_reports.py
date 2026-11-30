"""Staff report."""

from __future__ import annotations

from datetime import date
from typing import Any

import httpx

from tests.factories import Factory
from tests.modules.hr.conftest import API, HrFactory


async def test_staff_report_filters_allocations_and_csv(
    client: httpx.AsyncClient, headers_for: Any, hr: HrFactory, factory: Factory
) -> None:
    dep = await hr.department("Rep Dept")
    active = await hr.staff(
        first_name="Active", department_id=dep.id, date_of_joining=date(2024, 5, 1)
    )
    disabled = await hr.staff(first_name="Gone", department_id=dep.id, is_active=False)
    role = await factory.role([], name="Report Role")
    await factory.user(role=role, staff=active)
    lt = await hr.leave_type("Casual RR")
    await hr.allocate(lt, 8, role_id=role.id)

    headers = await headers_for("staff_report:view")
    res = await client.get(
        f"{API}/hr/reports/staff", headers=headers, params={"department_id": dep.id}
    )
    assert res.status_code == 200
    rows = res.json()["rows"]
    assert [r["staff_id"] for r in rows] == [active.id]
    assert rows[0]["role"] == "Report Role"
    assert rows[0]["leave_allocations"] == {"Casual RR": "8.0"}

    both = await client.get(
        f"{API}/hr/reports/staff",
        headers=headers,
        params={"department_id": dep.id, "status": "all"},
    )
    assert {r["staff_id"] for r in both.json()["rows"]} == {active.id, disabled.id}
    joined = await client.get(
        f"{API}/hr/reports/staff",
        headers=headers,
        params={
            "department_id": dep.id,
            "status": "all",
            "joined_from": "2024-01-01",
            "joined_to": "2024-12-31",
        },
    )
    assert [r["staff_id"] for r in joined.json()["rows"]] == [active.id]
    csv_res = await client.get(
        f"{API}/hr/reports/staff",
        headers=headers,
        params={"department_id": dep.id, "format": "csv"},
    )
    assert csv_res.headers["content-type"].startswith("text/csv")
    assert "Casual RR" in csv_res.text
    bad = await client.get(f"{API}/hr/reports/staff", headers=headers, params={"status": "both"})
    assert bad.status_code == 422
    assert (
        await client.get(f"{API}/hr/reports/staff", headers=await headers_for("staff:view"))
    ).status_code == 403
