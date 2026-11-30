"""Payroll -> finance: a paid payslip posts exactly one salary expense; reverting voids it."""

from __future__ import annotations

from datetime import date

import httpx
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.attendance.models import AttendanceHoliday
from app.modules.finance.models import Expense, ExpenseHead
from tests.modules.hr.conftest import HrFactory

API = "/api/v1"
YEAR, MONTH = 2026, 6
PAY = {"payment_method": "bank_transfer", "paid_on": "2026-07-01", "reference": "TX-9"}


async def _finalized_slip(
    client: httpx.AsyncClient, headers: dict[str, str], hr: HrFactory, basic: str = "3000.00"
) -> int:
    staff = await hr.staff(basic_salary=basic, first_name="Nia", employee_id=f"PAY{basic[:4]}")
    r = await client.post(
        f"{API}/payroll/generate",
        json={"year": YEAR, "month": MONTH, "staff_ids": [staff.id]},
        headers=headers,
    )
    assert r.status_code == 200, r.text
    slip_id = int(r.json()["created"][0])
    r = await client.post(f"{API}/payslips/{slip_id}/finalize", headers=headers)
    assert r.status_code == 200, r.text
    return slip_id


async def _active_expenses(db: AsyncSession, slip_id: int) -> list[Expense]:
    rows = await db.execute(
        select(Expense).where(
            Expense.invoice_no == f"PAYSLIP-{slip_id}", Expense.deleted_at.is_(None)
        )
    )
    return list(rows.scalars())


async def test_pay_posts_one_expense_and_revert_voids_it(
    client: httpx.AsyncClient, superadmin_headers: dict[str, str], hr: HrFactory, db: AsyncSession
) -> None:
    slip_id = await _finalized_slip(client, superadmin_headers, hr)
    paid = await client.post(f"{API}/payslips/{slip_id}/pay", json=PAY, headers=superadmin_headers)
    assert paid.status_code == 200, paid.text
    expense_id = paid.json()["expense_id"]
    assert expense_id is not None
    [expense] = await _active_expenses(db, slip_id)
    assert expense.id == expense_id
    assert str(expense.amount) == paid.json()["net"]
    assert expense.entry_date == date(2026, 7, 1)
    head = await db.get(ExpenseHead, expense.head_id)
    assert head is not None
    assert head.name == "Salaries"
    listed = await client.get(
        f"{API}/expenses", params={"head_id": head.id}, headers=superadmin_headers
    )
    assert expense_id in [e["id"] for e in listed.json()["items"]]

    # paying again is refused (already paid): still exactly one expense
    again = await client.post(f"{API}/payslips/{slip_id}/pay", json=PAY, headers=superadmin_headers)
    assert again.status_code == 409
    assert len(await _active_expenses(db, slip_id)) == 1

    reverted = await client.post(f"{API}/payslips/{slip_id}/revert", headers=superadmin_headers)
    assert reverted.status_code == 200, reverted.text
    assert reverted.json()["expense_id"] is None
    assert await _active_expenses(db, slip_id) == []
    await db.refresh(expense)
    assert expense.deleted_at is not None

    # paying again after the revert posts a fresh expense (the voided one stays for audit)
    repaid = await client.post(
        f"{API}/payslips/{slip_id}/pay", json=PAY, headers=superadmin_headers
    )
    assert repaid.status_code == 200, repaid.text
    assert repaid.json()["expense_id"] not in (None, expense_id)
    assert len(await _active_expenses(db, slip_id)) == 1
    heads = await db.scalar(
        select(func.count()).select_from(ExpenseHead).where(ExpenseHead.name == "Salaries")
    )
    assert heads == 1  # the default head is reused, not re-created


async def test_configured_salary_head_and_validation(
    client: httpx.AsyncClient, superadmin_headers: dict[str, str], hr: HrFactory, db: AsyncSession
) -> None:
    head = ExpenseHead(name="Payroll 2026")
    inactive = ExpenseHead(name="Old payroll", is_active=False)
    db.add_all([head, inactive])
    await db.flush()
    bad = await client.put(
        f"{API}/hr/settings",
        json={"salary_expense_head_id": inactive.id},
        headers=superadmin_headers,
    )
    assert bad.status_code == 422
    r = await client.put(
        f"{API}/hr/settings", json={"salary_expense_head_id": head.id}, headers=superadmin_headers
    )
    assert r.status_code == 200, r.text
    assert r.json()["salary_expense_head_id"] == head.id
    slip_id = await _finalized_slip(client, superadmin_headers, hr, basic="2500.00")
    paid = await client.post(f"{API}/payslips/{slip_id}/pay", json=PAY, headers=superadmin_headers)
    assert paid.status_code == 200, paid.text
    [expense] = await _active_expenses(db, slip_id)
    assert expense.head_id == head.id

    # a head that became unusable blocks the payment (and nothing is posted)
    head.is_active = False
    await db.flush()
    slip2 = await _finalized_slip(client, superadmin_headers, hr, basic="2600.00")
    blocked = await client.post(f"{API}/payslips/{slip2}/pay", json=PAY, headers=superadmin_headers)
    assert blocked.status_code == 409
    assert blocked.json()["error"]["code"] == "salary_expense_head_invalid"
    assert await _active_expenses(db, slip2) == []
    # clearing the setting falls back to the default "Salaries" head
    r = await client.put(
        f"{API}/hr/settings", json={"salary_expense_head_id": None}, headers=superadmin_headers
    )
    assert r.json()["salary_expense_head_id"] is None
    ok = await client.post(f"{API}/payslips/{slip2}/pay", json=PAY, headers=superadmin_headers)
    assert ok.status_code == 200, ok.text


async def test_leave_and_payroll_working_days_exclude_school_holidays(
    client: httpx.AsyncClient, superadmin_headers: dict[str, str], hr: HrFactory, db: AsyncSession
) -> None:
    # 2026-06-01 is a Monday; weekends are Sat/Sun (HR default)
    db.add(AttendanceHoliday(date=date(2026, 6, 3), name="Founders' Day"))
    section = await hr.factory.class_section("Holiday", "H")
    db.add(AttendanceHoliday(date=date(2026, 6, 4), name="Class trip", class_section_id=section.id))
    await db.flush()
    r = await client.get(
        f"{API}/leave-requests/working-days",
        params={"start_date": "2026-06-01", "end_date": "2026-06-05"},
        headers=superadmin_headers,
    )
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["days"] == 4  # the section-only holiday does not count for staff
    assert body["holidays"] == ["2026-06-03"]
    assert body["holidays_applied"] is True

    staff = await hr.staff(basic_salary="2100.00")
    preview = await client.post(
        f"{API}/payroll/preview",
        json={"year": YEAR, "month": MONTH, "staff_ids": [staff.id]},
        headers=superadmin_headers,
    )
    assert preview.status_code == 200, preview.text
    assert preview.json()["items"][0]["working_days"] == 21  # 22 weekdays in June 2026 - 1
