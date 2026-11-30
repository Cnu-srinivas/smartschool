"""Module dashboard widgets (fees, finance, attendance, HR) and the module default seeds."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Any

import httpx
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.attendance.models import AttendanceType, StudentAttendance
from app.modules.exams.models import GradingScale
from app.modules.finance.models import Expense, ExpenseHead
from app.modules.hr.models import LeaveStatus, LeaveType, StaffAttendance, StaffAttendanceType
from app.modules.payments.models import PaymentGatewaySetting
from app.seeds import seed_module_defaults
from tests.factories import Factory, auth_headers
from tests.modules.fees.helpers import build as build_fees
from tests.modules.fees.helpers import collect, line_ids
from tests.modules.hr.conftest import HrFactory

API = "/api/v1"
MODULE_WIDGETS = {
    "monthly_fees_collection_widget",
    "fees_awaiting_payment_widget",
    "fees_overview_widget",
    "monthly_expense_widget",
    "income_donut_graph",
    "expense_donut_graph",
    "fees_collection_expense_monthly_chart",
    "fees_collection_expense_yearly_chart",
    "today_attendance_widget",
    "student_present_today_widget",
    "student_approved_leave_widget",
    "staff_present_today_widget",
    "staff_approved_leave_widget",
}


async def _widgets(client: httpx.AsyncClient, headers: dict[str, str]) -> dict[str, Any]:
    r = await client.get(f"{API}/dashboard/widgets", headers=headers)
    assert r.status_code == 200, r.text
    return {w["key"]: w for w in r.json()["widgets"]}


async def test_fee_and_finance_widgets(
    client: httpx.AsyncClient, factory: Factory, db: AsyncSession
) -> None:
    s = await build_fees(client, factory, amounts=("1000.00", "500.00"))
    r = await collect(
        client, s.headers, s.student.id, [{"line_id": line_ids(s.invoice)[0], "amount": "400.00"}]
    )
    assert r.status_code == 201, r.text
    head = ExpenseHead(name="Utilities W")
    db.add(head)
    await db.flush()
    db.add(Expense(head_id=head.id, name="Power", entry_date=datetime.now(UTC).date(),
                   amount=Decimal("120.00")))  # fmt: skip
    await db.flush()

    widgets = await _widgets(client, s.headers)
    assert set(widgets) >= MODULE_WIDGETS
    assert all(widgets[k]["error"] is None for k in MODULE_WIDGETS)
    assert Decimal(widgets["monthly_fees_collection_widget"]["data"]["value"]) >= Decimal("400.00")
    assert Decimal(widgets["fees_awaiting_payment_widget"]["data"]["value"]) >= Decimal("1100.00")
    overview = {p["label"]: p["value"] for p in widgets["fees_overview_widget"]["data"]["series"]}
    assert overview["paid"] >= 400
    assert Decimal(widgets["monthly_expense_widget"]["data"]["value"]) >= Decimal("120.00")
    donut = widgets["expense_donut_graph"]["data"]["series"]
    assert {"label": "Utilities W", "value": 120.0} in donut
    monthly = widgets["fees_collection_expense_monthly_chart"]["data"]
    assert monthly["keys"] == ["fees", "expense"]
    today = monthly["series"][-1]
    assert today["values"]["fees"] >= 400
    assert today["values"]["expense"] >= 120
    yearly = widgets["fees_collection_expense_yearly_chart"]["data"]
    assert Decimal(yearly["totals"]["fees"]) >= Decimal("400.00")


async def test_attendance_and_hr_widgets(
    client: httpx.AsyncClient, factory: Factory, db: AsyncSession, hr: HrFactory
) -> None:
    admin = await factory.user(superadmin=True)
    headers = auth_headers(admin)
    today = (await client.get(f"{API}/dashboard/widgets", headers=headers)).json()["today"]
    day = datetime.fromisoformat(today).date()
    year = await factory.current_academic_year()
    cs = await factory.class_section("Widget", "W")
    present = (
        await db.execute(select(AttendanceType).where(AttendanceType.code == "present"))
    ).scalar_one()
    for i in range(2):
        student = await factory.student(first_name=f"W{i}")
        enrollment = await factory.enrollment(student, year=year, class_section=cs, roll_no=str(i))
        if i == 0:
            db.add(StudentAttendance(enrollment_id=enrollment.id, class_section_id=cs.id, date=day,
                                     attendance_type_id=present.id))  # fmt: skip
    staff = await hr.staff(first_name="Present")
    on_leave = await hr.staff(first_name="Away")
    await client.get(f"{API}/staff-attendance-types", headers=headers)  # creates the defaults
    staff_present = (
        await db.execute(select(StaffAttendanceType).where(StaffAttendanceType.code == "P"))
    ).scalar_one()
    db.add(StaffAttendance(staff_id=staff.id, attendance_date=day,
                           attendance_type_id=staff_present.id))  # fmt: skip
    await hr.leave(on_leave, await hr.leave_type(), day, day + timedelta(days=1), 2,
                   status=LeaveStatus.APPROVED)  # fmt: skip
    await db.flush()

    widgets = await _widgets(client, headers)
    assert widgets["student_present_today_widget"]["data"]["value"] >= 1
    assert widgets["student_present_today_widget"]["data"]["hint_value"] >= 2
    labels = {p["label"] for p in widgets["today_attendance_widget"]["data"]["series"]}
    assert "Present" in labels
    assert widgets["staff_present_today_widget"]["data"]["value"] >= 1
    assert widgets["staff_approved_leave_widget"]["data"]["value"] >= 1


async def test_widgets_follow_permissions(client: httpx.AsyncClient, headers_for: Any) -> None:
    headers = await headers_for(
        "monthly_fees_collection_widget:view", "staff_present_today_widget:view"
    )
    widgets = await _widgets(client, headers)
    assert set(widgets) & MODULE_WIDGETS == {
        "monthly_fees_collection_widget",
        "staff_present_today_widget",
    }


async def test_module_seeds_are_idempotent(db: AsyncSession) -> None:
    # the session-wide seed already ran once (tests/conftest.py); running again adds nothing
    before = {
        "scales": await db.scalar(select(func.count()).select_from(GradingScale)),
        "leave_types": await db.scalar(select(func.count()).select_from(LeaveType)),
        "gateways": await db.scalar(select(func.count()).select_from(PaymentGatewaySetting)),
    }
    assert before["scales"] >= 1
    assert before["leave_types"] >= 3
    assert before["gateways"] == 3
    summary = await seed_module_defaults(db)
    assert summary["grading_scale_created"] is False
    assert summary["leave_types_created"] == 0
    assert summary["payment_gateways_created"] == 0
    gateways = (await db.execute(select(PaymentGatewaySetting))).scalars().all()
    assert not any(g.is_enabled for g in gateways)
    scale = (await db.execute(select(GradingScale).limit(1))).scalar_one()
    assert scale.bands[0].min_percent == Decimal("0.00")
    assert scale.bands[-1].max_percent == Decimal("100.00")
