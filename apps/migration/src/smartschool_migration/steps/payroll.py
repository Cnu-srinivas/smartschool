"""Step ``payroll``: ``staff_payslip`` -> ``payslips`` and ``payslip_allowance`` ->
``payslip_lines``.

Legacy stores the month as a name and the year as text, and only totals: ``basic``,
``total_allowance``, ``total_deduction``, ``tax`` (text), ``leave_deduction`` (int) and
``net_salary``. They map to ``basic``, ``total_earnings``, ``total_other_deductions``,
``tax``, ``lwp_deduction`` and ``net``; ``gross = basic + total_allowance``. The legacy net is
kept as recorded; a mismatch with the recomputed net is reported. ``working_days`` is the
number of Monday-Friday days of the month (legacy has no such figure).
Status: ``paid`` -> paid, ``generated`` -> finalized, anything else -> draft.
"""

from __future__ import annotations

from decimal import ROUND_HALF_UP, Decimal
from typing import Any

from sqlalchemy import delete, select

from smartschool_migration import convert as cv
from smartschool_migration.context import Context

STEP = "payroll"
PLAN = [
    ("staff_payslip", "payslips", "one per staff/year/month; staff snapshot taken now"),
    ("payslip_allowance", "payslip_lines", "positive -> earning, negative -> deduction"),
]

_METHODS = {
    "cash": "cash",
    "cheque": "cheque",
    "check": "cheque",
    "bank_transfer": "bank_transfer",
    "bank transfer": "bank_transfer",
    "online": "online",
}


async def run(ctx: Context) -> None:
    from app.modules.core_staff.models import Staff
    from app.modules.hr.models import Payslip, PayslipLine

    staff = {s.id: s for s in (await ctx.session.execute(select(Staff))).scalars()}
    items = []
    seen: set[tuple[int, int, int]] = set()
    for row in ctx.legacy.all("staff_payslip"):
        staff_id = await ctx.idmap.get("staff", row.get("staff_id"))
        month = cv.month_number(row.get("month"))
        year = cv.int_or_none(row.get("year"))
        if staff_id is None or month is None or year is None or not 1900 < year < 2200:
            ctx.skip(
                "payslip",
                "staff_payslip",
                row["id"],
                "invalid_row",
                "Staff not migrated or invalid month/year",
            )
            continue
        if (staff_id, year, month) in seen:
            ctx.skip(
                "payslip",
                "staff_payslip",
                row["id"],
                "duplicate_month",
                "Second payslip for the same staff and month",
            )
            continue
        seen.add((staff_id, year, month))
        basic = cv.money(row.get("basic"))
        earnings = cv.money(row.get("total_allowance"))
        other = cv.money(row.get("total_deduction"))
        tax = cv.money(row.get("tax"))
        lwp = cv.money(row.get("leave_deduction"))
        net = cv.money(row.get("net_salary"))
        gross = basic + earnings
        total_deductions = other + tax + lwp
        if gross - total_deductions != net:
            ctx.warn(
                "payslip",
                "staff_payslip",
                row["id"],
                "net_mismatch",
                f"Legacy net differs from gross - deductions by {net - gross + total_deductions}"
                "; legacy net kept",
            )
        taxable = gross - lwp
        tax_percent = (
            (tax * 100 / taxable).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
            if taxable > 0
            else Decimal("0.00")
        )
        status_raw = (cv.text(row.get("status")) or "").lower()
        status = {"paid": "paid", "generated": "finalized"}.get(status_raw, "draft")
        paid_on = cv.to_date(row.get("payment_date")) if status == "paid" else None
        if status == "paid" and paid_on is None:
            ctx.warn(
                "payslip",
                "staff_payslip",
                row["id"],
                "paid_without_date",
                "Paid payslip without a payment date; kept as finalized",
            )
            status = "finalized"
        mode = (cv.text(row.get("payment_mode")) or "").lower()
        member = staff[staff_id]
        items.append(
            (
                row["id"],
                {
                    "staff_id": staff_id,
                    "year": year,
                    "month": month,
                    "status": status,
                    "staff_name": member.full_name[:210],
                    "employee_id": member.employee_id,
                    "department_id": member.department_id,
                    "department_name": member.department.name if member.department else None,
                    "designation_name": member.designation.name if member.designation else None,
                    "basic": basic,
                    "total_earnings": earnings,
                    "gross": gross,
                    "working_days": cv.weekdays_in_month(year, month),
                    "lwp_days": Decimal("0.0"),
                    "lwp_deduction": lwp,
                    "total_other_deductions": other,
                    "tax_percent": min(tax_percent, Decimal("999.99")),
                    "tax": tax,
                    "total_deductions": total_deductions,
                    "net": net,
                    "generated_by_id": await ctx.idmap.get("user_staff", row.get("generated_by")),
                    "finalized_at": cv.naive_local_to_utc(row.get("created_at"), ctx.tz)
                    if status != "draft"
                    else None,
                    "paid_on": paid_on if status == "paid" else None,
                    "payment_method": (_METHODS.get(mode, "cash") if status == "paid" else None),
                    "payment_note": cv.text(row.get("remark")),
                    "payment_reference": None,
                },
            )
        )
    mapped = await ctx.upsert("payslip", Payslip, items)
    await ctx.commit()

    # Lines are owned by the payslip: replace them wholesale on every run.
    if mapped:
        await ctx.session.execute(
            delete(PayslipLine).where(PayslipLine.payslip_id.in_(list(mapped.values())))
        )
    lines: list[Any] = []
    order: dict[int, int] = {}
    for row in ctx.legacy.all("payslip_allowance"):
        payslip = mapped.get(str(row.get("payslip_id")))
        if payslip is None:
            ctx.skip(
                "payslip_line",
                "payslip_allowance",
                row["id"],
                "missing_parent",
                "Payslip not migrated",
            )
            continue
        amount = cv.money(row.get("amount"))
        kind = (
            "deduction" if (cv.text(row.get("cal_type")) or "").lower() == "negative" else "earning"
        )
        order[payslip] = order.get(payslip, 0) + 1
        lines.append(
            PayslipLine(
                payslip_id=payslip,
                name=cv.text(row.get("allowance_type"), 100) or kind.title(),
                kind=kind,
                calc_type="fixed",
                rate=amount,
                amount=amount,
                sort_order=order[payslip],
            )
        )
    ctx.session.add_all(lines)
    ctx.count("payslip_line", "inserted", len(lines))
    await ctx.commit()
