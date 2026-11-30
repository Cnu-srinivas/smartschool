"""Pure HR calculations (no DB): working days and payslip amounts.

Payroll formula (all amounts ``Decimal``, each computed amount rounded to 2 dp, half up):

- ``basic``            = staff.basic_salary
- earning line amount  = value (fixed) or ``basic * value / 100`` (percent of basic)
- ``total_earnings``   = sum of earning lines
- ``gross``            = basic + total_earnings
- ``lwp_deduction``    = ``gross / working_days * lwp_days`` (capped at gross; 0 when the
  month has no working days). ``lwp_days`` = working days of approved *unpaid* leave in
  the month.
- deduction line       = value (fixed) or ``basic * value / 100``
- ``total_other_deductions`` = sum of deduction lines
- ``tax``              = ``(gross - lwp_deduction) * tax_percent / 100`` (never negative)
- ``total_deductions`` = total_other_deductions + lwp_deduction + tax
- ``net``              = gross - total_deductions (a negative net is reported, and refused
  at generation)
"""

from __future__ import annotations

import calendar
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal

from app.modules.hr.models import CalcType, ComponentKind

CENT = Decimal("0.01")
ZERO = Decimal("0.00")
HUNDRED = Decimal("100")


def money(value: Decimal) -> Decimal:
    return value.quantize(CENT, rounding=ROUND_HALF_UP)


# --- Working days -----------------------------------------------------------------------------


def iter_days(start: date, end: date) -> Iterable[date]:
    day = start
    while day <= end:
        yield day
        day += timedelta(days=1)


def is_working_day(day: date, weekend_days: Iterable[int], holidays: Iterable[date] = ()) -> bool:
    """``weekend_days`` uses ``date.weekday()`` numbering (0 = Monday ... 6 = Sunday)."""
    return day.weekday() not in set(weekend_days) and day not in set(holidays)


def working_days(
    start: date, end: date, weekend_days: Iterable[int], holidays: Iterable[date] = ()
) -> int:
    """Working days in ``[start, end]`` (inclusive), excluding weekends and holidays."""
    if end < start:
        return 0
    weekend = set(weekend_days)
    off = set(holidays)
    return sum(1 for d in iter_days(start, end) if d.weekday() not in weekend and d not in off)


def month_bounds(year: int, month: int) -> tuple[date, date]:
    last = calendar.monthrange(year, month)[1]
    return date(year, month, 1), date(year, month, last)


def overlap(a_start: date, a_end: date, b_start: date, b_end: date) -> tuple[date, date] | None:
    start, end = max(a_start, b_start), min(a_end, b_end)
    return (start, end) if start <= end else None


# --- Payroll ----------------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class ComponentInput:
    name: str
    kind: ComponentKind
    calc_type: CalcType
    value: Decimal


@dataclass(frozen=True, slots=True)
class LineResult:
    name: str
    kind: ComponentKind
    calc_type: CalcType
    rate: Decimal
    amount: Decimal


@dataclass(frozen=True, slots=True)
class PayslipComputation:
    basic: Decimal
    total_earnings: Decimal
    gross: Decimal
    working_days: int
    lwp_days: Decimal
    lwp_deduction: Decimal
    total_other_deductions: Decimal
    tax_percent: Decimal
    tax: Decimal
    total_deductions: Decimal
    net: Decimal
    lines: list[LineResult] = field(default_factory=list)

    @property
    def warnings(self) -> list[str]:
        out: list[str] = []
        if self.net < 0:
            out.append("negative_net")
        if self.basic <= 0:
            out.append("no_basic_salary")
        return out


def line_amount(basic: Decimal, calc_type: CalcType, value: Decimal) -> Decimal:
    if calc_type is CalcType.PERCENT_OF_BASIC:
        return money(basic * value / HUNDRED)
    return money(value)


def compute_payslip(
    *,
    basic: Decimal,
    components: Sequence[ComponentInput],
    working_days: int,
    lwp_days: Decimal,
    tax_percent: Decimal,
) -> PayslipComputation:
    basic = money(Decimal(basic))
    lines = [
        LineResult(
            name=c.name,
            kind=c.kind,
            calc_type=c.calc_type,
            rate=money(Decimal(c.value)),
            amount=line_amount(basic, c.calc_type, Decimal(c.value)),
        )
        for c in components
    ]
    total_earnings = sum((ln.amount for ln in lines if ln.kind is ComponentKind.EARNING), ZERO)
    total_other = sum((ln.amount for ln in lines if ln.kind is ComponentKind.DEDUCTION), ZERO)
    gross = money(basic + total_earnings)

    lwp_days = Decimal(lwp_days)
    if working_days > 0 and lwp_days > 0:
        lwp_deduction = min(money(gross * lwp_days / Decimal(working_days)), gross)
    else:
        lwp_deduction = ZERO

    tax_percent = money(Decimal(tax_percent))
    taxable = gross - lwp_deduction
    tax = money(taxable * tax_percent / HUNDRED) if taxable > 0 else ZERO

    total_deductions = money(total_other + lwp_deduction + tax)
    net = money(gross - total_deductions)
    return PayslipComputation(
        basic=basic,
        total_earnings=money(total_earnings),
        gross=gross,
        working_days=working_days,
        lwp_days=lwp_days,
        lwp_deduction=lwp_deduction,
        total_other_deductions=money(total_other),
        tax_percent=tax_percent,
        tax=tax,
        total_deductions=total_deductions,
        net=net,
        lines=lines,
    )
