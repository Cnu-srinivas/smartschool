"""Pure money rules: fines, discounts, balances. No I/O, fully unit-tested.

All results are quantised to cents with ROUND_HALF_UP. Inputs are ``Decimal``; floats are
never accepted.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from datetime import date
from decimal import ROUND_HALF_UP, Decimal
from typing import Any

from pydantic import TypeAdapter

from app.modules.fees.models import ZERO, DiscountKind
from app.modules.fees.schemas import FineRule, FixedFine, NoFine, PercentageFine, PerDayFine

CENT = Decimal("0.01")
_RULE_ADAPTER: TypeAdapter[NoFine | FixedFine | PercentageFine | PerDayFine] = TypeAdapter(FineRule)


def q(value: Decimal) -> Decimal:
    """Quantise to cents (ROUND_HALF_UP)."""
    return value.quantize(CENT, rounding=ROUND_HALF_UP)


def parse_rule(raw: Mapping[str, Any] | None) -> NoFine | FixedFine | PercentageFine | PerDayFine:
    return _RULE_ADAPTER.validate_python(dict(raw or {"kind": "none"}))


def dump_rule(rule: NoFine | FixedFine | PercentageFine | PerDayFine) -> dict[str, Any]:
    return rule.model_dump(mode="json")


def overdue_days(due_date: date, as_of: date, grace_days: int = 0) -> int:
    """Days past ``due_date + grace_days`` (0 when not overdue)."""
    return max((as_of - due_date).days - grace_days, 0)


def compute_fine(
    rule: NoFine | FixedFine | PercentageFine | PerDayFine | Mapping[str, Any] | None,
    amount: Decimal,
    due_date: date,
    as_of: date,
) -> Decimal:
    """Total fine a line has accrued by ``as_of`` under ``rule`` (independent of payments)."""
    if rule is None or isinstance(rule, Mapping):
        rule = parse_rule(rule)
    if isinstance(rule, NoFine):
        return ZERO
    days = overdue_days(due_date, as_of, rule.grace_days)
    if days <= 0:
        return ZERO
    if isinstance(rule, FixedFine):
        return q(rule.amount)
    if isinstance(rule, PercentageFine):
        return q(amount * rule.percent / Decimal(100))
    fine = q(rule.amount * days)
    if rule.cap is not None:
        fine = min(fine, q(rule.cap))
    return fine


def accrued_fine(
    rule: Mapping[str, Any] | None,
    amount: Decimal,
    due_date: date,
    as_of: date,
    *,
    balance: Decimal,
    posted_fines: Decimal,
) -> Decimal:
    """Fine not yet posted as a fine line. Stops accruing once the line is settled."""
    if balance <= 0:
        return ZERO
    return max(compute_fine(rule, amount, due_date, as_of) - posted_fines, ZERO)


def discount_for_line(
    kind: DiscountKind, value: Decimal, line_amount: Decimal, remaining: Decimal
) -> Decimal:
    """Server-computed discount for one line, capped at what is still unpaid."""
    if remaining <= 0:
        return ZERO
    raw = value if kind is DiscountKind.FIXED else line_amount * value / Decimal(100)
    return min(q(raw), remaining)


def line_balance(
    amount: Decimal, discount: Decimal, paid: Decimal, carried: Decimal = ZERO
) -> Decimal:
    return amount - discount - paid - carried


def total(values: Iterable[Decimal]) -> Decimal:
    return sum(values, ZERO)
