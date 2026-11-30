from __future__ import annotations

from datetime import date
from decimal import Decimal

import pytest
from pydantic import ValidationError

from app.modules.fees import calc
from app.modules.fees.models import DiscountKind

D = Decimal
DUE = date(2026, 1, 10)


@pytest.mark.parametrize(
    ("rule", "as_of", "expected"),
    [
        ({"kind": "none"}, date(2026, 3, 1), "0.00"),
        ({"kind": "fixed", "amount": "50.00"}, date(2026, 1, 10), "0.00"),  # due day: not late
        ({"kind": "fixed", "amount": "50.00"}, date(2026, 1, 11), "50.00"),
        ({"kind": "fixed", "amount": "50.00", "grace_days": 5}, date(2026, 1, 15), "0.00"),
        ({"kind": "fixed", "amount": "50.00", "grace_days": 5}, date(2026, 1, 16), "50.00"),
        ({"kind": "percentage", "percent": "2.5"}, date(2026, 2, 1), "25.00"),
        ({"kind": "percentage", "percent": "3.33"}, date(2026, 2, 1), "33.30"),
        ({"kind": "per_day", "amount": "10.00"}, date(2026, 1, 13), "30.00"),
        ({"kind": "per_day", "amount": "10.00", "cap": "45.00"}, date(2026, 2, 13), "45.00"),
        ({"kind": "per_day", "amount": "10.00", "grace_days": 2}, date(2026, 1, 13), "10.00"),
    ],
)
def test_compute_fine(rule: dict, as_of: date, expected: str) -> None:
    assert calc.compute_fine(rule, D("1000.00"), DUE, as_of) == D(expected)


def test_percentage_fine_rounds_half_up() -> None:
    rule = {"kind": "percentage", "percent": "1.5"}
    assert calc.compute_fine(rule, D("0.70"), DUE, date(2026, 2, 1)) == D("0.01")  # 0.0105


def test_accrued_fine_subtracts_posted_and_stops_when_settled() -> None:
    rule = {"kind": "per_day", "amount": "10.00"}
    args = (rule, D("100.00"), DUE, date(2026, 1, 15))
    assert calc.accrued_fine(*args, balance=D("100.00"), posted_fines=D("0")) == D("50.00")
    assert calc.accrued_fine(*args, balance=D("100.00"), posted_fines=D("30.00")) == D("20.00")
    assert calc.accrued_fine(*args, balance=D("100.00"), posted_fines=D("80.00")) == D("0.00")
    assert calc.accrued_fine(*args, balance=D("0.00"), posted_fines=D("0")) == D("0.00")


def test_invalid_rules_rejected() -> None:
    with pytest.raises(ValidationError):
        calc.parse_rule({"kind": "percentage", "percent": "150"})
    with pytest.raises(ValidationError):
        calc.parse_rule({"kind": "fixed", "amount": "-1"})
    with pytest.raises(ValidationError):
        calc.parse_rule({"kind": "cumulative"})


@pytest.mark.parametrize(
    ("kind", "value", "amount", "remaining", "expected"),
    [
        (DiscountKind.FIXED, "100.00", "1000.00", "1000.00", "100.00"),
        (DiscountKind.FIXED, "1500.00", "1000.00", "1000.00", "1000.00"),  # capped at line
        (DiscountKind.FIXED, "100.00", "1000.00", "40.00", "40.00"),  # capped at unpaid
        (DiscountKind.PERCENTAGE, "10", "999.99", "999.99", "100.00"),  # 99.999 -> 100.00
        (DiscountKind.PERCENTAGE, "100", "250.00", "250.00", "250.00"),
        (DiscountKind.PERCENTAGE, "10", "1000.00", "0.00", "0.00"),
    ],
)
def test_discount_for_line(kind, value, amount, remaining, expected) -> None:  # type: ignore[no-untyped-def]
    assert calc.discount_for_line(kind, D(value), D(amount), D(remaining)) == D(expected)
