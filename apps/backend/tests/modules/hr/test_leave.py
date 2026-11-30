"""Leave types, allocations, requests, approval workflow and balances."""

from __future__ import annotations

from datetime import date, timedelta
from typing import Any

import httpx

from app.modules.academic_years.models import AcademicYear
from app.modules.hr.models import LeaveStatus
from tests.factories import Factory, auth_headers
from tests.modules.hr.conftest import API, HrFactory, error_code


def monday_in(year: AcademicYear, weeks: int = 2) -> date:
    day = year.start_date + timedelta(weeks=weeks)
    return day + timedelta(days=(7 - day.weekday()) % 7)


async def test_leave_type_crud_and_delete_conflict(
    client: httpx.AsyncClient, superadmin_headers: dict[str, str], hr: HrFactory, headers_for: Any
) -> None:
    res = await client.post(
        f"{API}/leave-types", json={"name": "Casual"}, headers=superadmin_headers
    )
    assert res.status_code == 201
    assert res.json()["is_paid"] is True
    type_id = res.json()["id"]
    assert (
        await client.post(f"{API}/leave-types", json={"name": "casual"}, headers=superadmin_headers)
    ).status_code == 409
    upd = await client.patch(
        f"{API}/leave-types/{type_id}", json={"is_paid": False}, headers=superadmin_headers
    )
    assert upd.json()["is_paid"] is False
    staff = await hr.staff()
    lt = await hr.leave_type()
    await hr.allocate(lt, 5, staff=staff)
    blocked = await client.delete(f"{API}/leave-types/{lt.id}", headers=superadmin_headers)
    assert blocked.status_code == 409
    assert error_code(blocked) == "in_use"
    assert (
        await client.delete(f"{API}/leave-types/{type_id}", headers=superadmin_headers)
    ).status_code == 204
    listing = await client.get(
        f"{API}/leave-types", headers=await headers_for("staff_leave_request:view")
    )
    assert type_id not in [t["id"] for t in listing.json()]
    assert (
        await client.post(
            f"{API}/leave-types", json={"name": "X"}, headers=await headers_for("leave_type:view")
        )
    ).status_code == 403
    assert (await client.get(f"{API}/leave-types", headers=await headers_for())).status_code == 403


async def test_allocations_staff_override_role_default(
    client: httpx.AsyncClient, superadmin_headers: dict[str, str], hr: HrFactory, factory: Factory
) -> None:
    lt = await hr.leave_type("Sick X")
    role = await factory.role(["staff_leave_request:view"], name="Teachers LA")
    user = await factory.user(role=role)
    res = await client.put(
        f"{API}/leave-allocations",
        json={"role_id": role.id, "items": [{"leave_type_id": lt.id, "days": "10"}]},
        headers=superadmin_headers,
    )
    assert res.status_code == 200, res.text
    bal = await client.get(f"{API}/leave-balances/mine", headers=auth_headers(user))
    item = next(b for b in bal.json()["balances"] if b["leave_type_id"] == lt.id)
    assert item["allocated"] == "10.0"
    assert item["source"] == "role"

    res = await client.put(
        f"{API}/leave-allocations",
        json={"staff_id": user.staff_id, "items": [{"leave_type_id": lt.id, "days": "12.5"}]},
        headers=superadmin_headers,
    )
    assert res.status_code == 200
    bal = await client.get(
        f"{API}/leave-balances", headers=superadmin_headers, params={"staff_id": user.staff_id}
    )
    item = next(b for b in bal.json()["balances"] if b["leave_type_id"] == lt.id)
    assert item["allocated"] == "12.5"
    assert item["source"] == "staff"
    listing = await client.get(
        f"{API}/leave-allocations", headers=superadmin_headers, params={"role_id": role.id}
    )
    assert [a["days"] for a in listing.json()] == ["10.0"]

    both = await client.put(
        f"{API}/leave-allocations",
        json={"role_id": role.id, "staff_id": user.staff_id, "items": []},
        headers=superadmin_headers,
    )
    assert both.status_code == 422
    dup = await client.put(
        f"{API}/leave-allocations",
        json={
            "role_id": role.id,
            "items": [{"leave_type_id": lt.id, "days": 1}, {"leave_type_id": lt.id, "days": 2}],
        },
        headers=superadmin_headers,
    )
    assert dup.status_code == 422


async def test_working_days_endpoint(
    client: httpx.AsyncClient, headers_for: Any, hr: HrFactory
) -> None:
    headers = await headers_for("staff_leave_request:view")
    res = await client.get(
        f"{API}/leave-requests/working-days",
        headers=headers,
        params={"start_date": "2026-06-01", "end_date": "2026-06-14"},
    )
    assert res.json()["days"] == 10
    assert res.json()["holidays_applied"] is True
    assert res.json()["holidays"] == []
    await hr.set_hr_settings(weekend_days=[6])
    res = await client.get(
        f"{API}/leave-requests/working-days",
        headers=headers,
        params={"start_date": "2026-06-01", "end_date": "2026-06-14"},
    )
    assert res.json()["days"] == 12
    bad = await client.get(
        f"{API}/leave-requests/working-days",
        headers=headers,
        params={"start_date": "2026-06-10", "end_date": "2026-06-01"},
    )
    assert bad.status_code == 422


async def test_apply_approve_balance_flow(
    client: httpx.AsyncClient,
    factory: Factory,
    hr: HrFactory,
    headers_for: Any,
    email_outbox: list[Any],
) -> None:
    year = await factory.current_academic_year()
    await hr.set_hr_settings(leave_notification_email="hr@example.com")
    staff = await hr.staff(email="applicant@example.com")
    user = await factory.user(
        permissions=["staff_leave_request:view", "staff_leave_request:add"], staff=staff
    )
    me = auth_headers(user)
    lt = await hr.leave_type("Casual LA")
    await hr.allocate(lt, 6, staff=staff)
    mon = monday_in(year)

    res = await client.post(
        f"{API}/leave-requests/mine",
        json={
            "leave_type_id": lt.id,
            "start_date": mon.isoformat(),
            "end_date": (mon + timedelta(days=6)).isoformat(),
            "reason": "Trip",
        },
        headers=me,
    )
    assert res.status_code == 201, res.text
    first = res.json()
    assert first["days"] == "5.0"
    assert first["status"] == "pending"
    assert any(m.to == ["hr@example.com"] for m in email_outbox)

    # Pending requests do not consume balance.
    bal = await client.get(f"{API}/leave-balances/mine", headers=me)
    item = next(b for b in bal.json()["balances"] if b["leave_type_id"] == lt.id)
    assert item["used"] == "0.0"
    assert item["pending"] == "5.0"
    assert item["available"] == "6.0"

    overlap = await client.post(
        f"{API}/leave-requests/mine",
        json={
            "leave_type_id": lt.id,
            "start_date": (mon + timedelta(days=2)).isoformat(),
            "end_date": (mon + timedelta(days=3)).isoformat(),
        },
        headers=me,
    )
    assert overlap.status_code == 409
    assert error_code(overlap) == "leave_overlap"

    nxt = mon + timedelta(weeks=1)
    second = await client.post(
        f"{API}/leave-requests/mine",
        json={
            "leave_type_id": lt.id,
            "start_date": nxt.isoformat(),
            "end_date": (nxt + timedelta(days=1)).isoformat(),
        },
        headers=me,
    )
    assert second.status_code == 201  # 2 days <= 6 available (pending not counted)

    approver = await headers_for("staff_leave_approval:view", "staff_leave_approval:edit")
    queue = await client.get(
        f"{API}/leave-requests",
        headers=approver,
        params={"status": "pending", "staff_id": staff.id},
    )
    assert queue.json()["total"] == 2
    ok = await client.post(
        f"{API}/leave-requests/{first['id']}/approve", json={"note": "Enjoy"}, headers=approver
    )
    assert ok.status_code == 200
    assert ok.json()["status"] == "approved"
    assert any(m.to == ["applicant@example.com"] and "approved" in m.subject for m in email_outbox)

    # Only 1 day left: approving the 2-day request fails the balance check.
    short = await client.post(
        f"{API}/leave-requests/{second.json()['id']}/approve", json={}, headers=approver
    )
    assert short.status_code == 409
    assert error_code(short) == "insufficient_balance"
    rej = await client.post(
        f"{API}/leave-requests/{second.json()['id']}/reject",
        json={"note": "No balance"},
        headers=approver,
    )
    assert rej.json()["status"] == "rejected"
    again = await client.post(
        f"{API}/leave-requests/{second.json()['id']}/approve", json={}, headers=approver
    )
    assert again.status_code == 409
    assert error_code(again) == "invalid_status"

    bal = await client.get(f"{API}/leave-balances/mine", headers=me)
    item = next(b for b in bal.json()["balances"] if b["leave_type_id"] == lt.id)
    assert item["used"] == "5.0"
    assert item["available"] == "1.0"
    mine = await client.get(f"{API}/leave-requests/mine", headers=me)
    assert mine.json()["total"] == 2


async def test_submit_validation(
    client: httpx.AsyncClient, factory: Factory, hr: HrFactory
) -> None:
    year = await factory.current_academic_year()
    staff = await hr.staff()
    user = await factory.user(permissions=["staff_leave_request:add"], staff=staff)
    me = auth_headers(user)
    lt = await hr.leave_type()
    await hr.allocate(lt, 2, staff=staff)
    mon = monday_in(year)
    body = {
        "leave_type_id": lt.id,
        "start_date": mon.isoformat(),
        "end_date": (mon - timedelta(days=1)).isoformat(),
    }
    assert (
        await client.post(f"{API}/leave-requests/mine", json=body, headers=me)
    ).status_code == 422
    too_many = {
        "leave_type_id": lt.id,
        "start_date": mon.isoformat(),
        "end_date": (mon + timedelta(days=4)).isoformat(),
    }
    res = await client.post(f"{API}/leave-requests/mine", json=too_many, headers=me)
    assert res.status_code == 422
    assert error_code(res) == "insufficient_balance"
    weekend = mon + timedelta(days=5)
    res = await client.post(
        f"{API}/leave-requests/mine",
        json={
            "leave_type_id": lt.id,
            "start_date": weekend.isoformat(),
            "end_date": (weekend + timedelta(days=1)).isoformat(),
        },
        headers=me,
    )
    assert res.status_code == 422
    assert error_code(res) == "no_working_days"
    outside = year.end_date + timedelta(days=10)
    res = await client.post(
        f"{API}/leave-requests/mine",
        json={
            "leave_type_id": lt.id,
            "start_date": outside.isoformat(),
            "end_date": outside.isoformat(),
        },
        headers=me,
    )
    assert res.status_code == 422
    assert error_code(res) == "outside_academic_year"


async def test_unpaid_leave_needs_no_allocation_and_cancel(
    client: httpx.AsyncClient, factory: Factory, hr: HrFactory
) -> None:
    year = await factory.current_academic_year()
    staff = await hr.staff()
    user = await factory.user(
        permissions=["staff_leave_request:add", "staff_leave_request:view"], staff=staff
    )
    me = auth_headers(user)
    lwp = await hr.leave_type("LWP LA", is_paid=False)
    mon = monday_in(year, weeks=5)
    res = await client.post(
        f"{API}/leave-requests/mine",
        json={"leave_type_id": lwp.id, "start_date": mon.isoformat(), "end_date": mon.isoformat()},
        headers=me,
    )
    assert res.status_code == 201
    cancel = await client.post(f"{API}/leave-requests/mine/{res.json()['id']}/cancel", headers=me)
    assert cancel.json()["status"] == "cancelled"
    other = await factory.user(permissions=["staff_leave_request:add"])
    foreign = await client.post(
        f"{API}/leave-requests/mine/{res.json()['id']}/cancel", headers=auth_headers(other)
    )
    assert foreign.status_code == 404


async def test_my_requests_need_staff_record_and_permission(
    client: httpx.AsyncClient, headers_for: Any, superadmin_headers: dict[str, str]
) -> None:
    assert (
        await client.get(f"{API}/leave-requests/mine", headers=await headers_for())
    ).status_code == 403
    assert (
        await client.get(
            f"{API}/leave-requests", headers=await headers_for("staff_leave_request:view")
        )
    ).status_code == 403


async def test_admin_creates_on_behalf_and_delete_rules(
    client: httpx.AsyncClient,
    superadmin_headers: dict[str, str],
    factory: Factory,
    hr: HrFactory,
    headers_for: Any,
) -> None:
    year = await factory.current_academic_year()
    staff = await hr.staff()
    lt = await hr.leave_type()
    await hr.allocate(lt, 10, staff=staff)
    mon = monday_in(year, weeks=8)
    res = await client.post(
        f"{API}/leave-requests",
        json={
            "staff_id": staff.id,
            "leave_type_id": lt.id,
            "start_date": mon.isoformat(),
            "end_date": mon.isoformat(),
        },
        headers=superadmin_headers,
    )
    assert res.status_code == 201
    assert res.json()["status"] == "pending"
    rid = res.json()["id"]
    got = await client.get(f"{API}/leave-requests/{rid}", headers=superadmin_headers)
    assert got.json()["staff_name"] == staff.full_name
    await client.post(f"{API}/leave-requests/{rid}/approve", json={}, headers=superadmin_headers)
    blocked = await client.delete(f"{API}/leave-requests/{rid}", headers=superadmin_headers)
    assert blocked.status_code == 409
    await client.post(
        f"{API}/leave-requests/{rid}/reject", json={"note": "revoked"}, headers=superadmin_headers
    )
    viewer = await headers_for("staff_leave_approval:view")
    assert (await client.delete(f"{API}/leave-requests/{rid}", headers=viewer)).status_code == 403
    assert (
        await client.post(f"{API}/leave-requests/{rid}/approve", json={}, headers=viewer)
    ).status_code == 403
    assert (
        await client.delete(f"{API}/leave-requests/{rid}", headers=superadmin_headers)
    ).status_code == 204
    assert (
        await client.get(f"{API}/leave-requests/{rid}", headers=superadmin_headers)
    ).status_code == 404


async def test_existing_statuses_enum() -> None:
    assert {s.value for s in LeaveStatus} == {"pending", "approved", "rejected", "cancelled"}
