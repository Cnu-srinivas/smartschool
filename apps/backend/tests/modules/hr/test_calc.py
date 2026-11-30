"""Unit tests for the pure payroll / working-day calculations."""

from __future__ import annotations

from datetime import date
from decimal import Decimal

from app.modules.hr.calc import (
    ComponentInput,
    compute_payslip,
    line_amount,
    month_bounds,
    overlap,
    working_days,
)
from app.modules.hr.models import CalcType, ComponentKind

SAT_SUN = [5, 6]
D = Decimal


def comp(name: str, kind: ComponentKind, calc: CalcType, value: str) -> ComponentInput:
    return ComponentInput(name, kind, calc, D(value))


# --- Working days -----------------------------------------------------------------------------


def test_working_days_excludes_weekends() -> None:
    # Mon 2026-06-01 .. Sun 2026-06-14: two full weeks = 10 working days
    assert working_days(date(2026, 6, 1), date(2026, 6, 14), SAT_SUN) == 10


def test_working_days_single_day_and_weekend_only() -> None:
    assert working_days(date(2026, 6, 3), date(2026, 6, 3), SAT_SUN) == 1
    assert working_days(date(2026, 6, 6), date(2026, 6, 7), SAT_SUN) == 0


def test_working_days_custom_weekend_and_holidays() -> None:
    # Only Friday off (weekday 4), and one holiday on Wednesday.
    days = working_days(date(2026, 6, 1), date(2026, 6, 7), [4], holidays=[date(2026, 6, 3)])
    assert days == 5


def test_working_days_reversed_range_is_zero() -> None:
    assert working_days(date(2026, 6, 10), date(2026, 6, 1), SAT_SUN) == 0


def test_month_bounds_and_overlap() -> None:
    assert month_bounds(2028, 2) == (date(2028, 2, 1), date(2028, 2, 29))
    assert overlap(date(2026, 5, 28), date(2026, 6, 3), *month_bounds(2026, 6)) == (
        date(2026, 6, 1),
        date(2026, 6, 3),
    )
    assert overlap(date(2026, 5, 1), date(2026, 5, 3), *month_bounds(2026, 6)) is None


# --- Payroll ----------------------------------------------------------------------------------


def test_fixed_and_percent_components() -> None:
    result = compute_payslip(
        basic=D("10000.00"),
        components=[
            comp("HRA", ComponentKind.EARNING, CalcType.PERCENT_OF_BASIC, "40"),
            comp("Transport", ComponentKind.EARNING, CalcType.FIXED, "1500"),
            comp("PF", ComponentKind.DEDUCTION, CalcType.PERCENT_OF_BASIC, "12"),
            comp("Loan", ComponentKind.DEDUCTION, CalcType.FIXED, "500.50"),
        ],
        working_days=22,
        lwp_days=D(0),
        tax_percent=D("0"),
    )
    assert result.total_earnings == D("5500.00")
    assert result.gross == D("15500.00")
    assert result.total_other_deductions == D("1700.50")
    assert result.lwp_deduction == D("0.00")
    assert result.tax == D("0.00")
    assert result.total_deductions == D("1700.50")
    assert result.net == D("13799.50")
    assert [ln.amount for ln in result.lines] == [
        D("4000.00"),
        D("1500.00"),
        D("1200.00"),
        D("500.50"),
    ]
    assert result.warnings == []


def test_tax_applies_to_gross_after_lwp() -> None:
    result = compute_payslip(
        basic=D("22000"), components=[], working_days=22, lwp_days=D(2), tax_percent=D("10")
    )
    assert result.lwp_deduction == D("2000.00")  # 22000 / 22 * 2
    assert result.tax == D("2000.00")  # 10% of (22000 - 2000)
    assert result.total_deductions == D("4000.00")
    assert result.net == D("18000.00")


def test_rounding_is_half_up_per_amount() -> None:
    # every computed amount is rounded to 2 dp, half up
    result = compute_payslip(
        basic=D("1234.57"),
        components=[comp("Bonus", ComponentKind.EARNING, CalcType.PERCENT_OF_BASIC, "3.33")],
        working_days=21,
        lwp_days=D(1),
        tax_percent=D("2.5"),
    )
    assert result.lines[0].amount == D("41.11")  # 1234.57 * 3.33 / 100 = 41.111...
    assert result.gross == D("1275.68")
    assert result.lwp_deduction == D("60.75")  # 1275.68 / 21 = 60.746...
    assert result.tax == D("30.37")  # (1275.68 - 60.75) * 2.5% = 30.37325
    assert result.net == D("1184.56")
    assert line_amount(D("0.10"), CalcType.PERCENT_OF_BASIC, D("5")) == D("0.01")  # 0.005 -> 0.01


def test_lwp_capped_at_gross_and_zero_working_days() -> None:
    capped = compute_payslip(
        basic=D("1000"), components=[], working_days=20, lwp_days=D(25), tax_percent=D(0)
    )
    assert capped.lwp_deduction == D("1000.00")
    assert capped.net == D("0.00")
    none = compute_payslip(
        basic=D("1000"), components=[], working_days=0, lwp_days=D(3), tax_percent=D(0)
    )
    assert none.lwp_deduction == D("0.00")


def test_negative_net_is_flagged() -> None:
    result = compute_payslip(
        basic=D("100"),
        components=[comp("Loan", ComponentKind.DEDUCTION, CalcType.FIXED, "500")],
        working_days=20,
        lwp_days=D(0),
        tax_percent=D(0),
    )
    assert result.net == D("-400.00")
    assert "negative_net" in result.warnings
    zero = compute_payslip(
        basic=D(0), components=[], working_days=20, lwp_days=D(0), tax_percent=D(0)
    )
    assert "no_basic_salary" in zero.warnings
