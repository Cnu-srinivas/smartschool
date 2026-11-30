"""Unit tests for the pure library computations."""

from __future__ import annotations

from datetime import date
from decimal import Decimal

import pytest

from app.modules.library import calc
from app.modules.library.reminders import is_overdue_reminder_day


def test_default_due_date() -> None:
    assert calc.default_due_date(date(2026, 1, 28), 14) == date(2026, 2, 11)


@pytest.mark.parametrize(
    ("due", "on", "days"),
    [
        (date(2026, 3, 10), date(2026, 3, 9), 0),
        (date(2026, 3, 10), date(2026, 3, 10), 0),
        (date(2026, 3, 10), date(2026, 3, 11), 1),
        (date(2026, 2, 27), date(2026, 3, 2), 3),
    ],
)
def test_overdue_days(due: date, on: date, days: int) -> None:
    assert calc.overdue_days(due, on) == days


def test_overdue_fine_per_day_and_cap() -> None:
    assert calc.overdue_fine(0, Decimal("2.00"), None) == Decimal("0.00")
    assert calc.overdue_fine(5, Decimal("0.00"), None) == Decimal("0.00")
    assert calc.overdue_fine(4, Decimal("1.25"), None) == Decimal("5.00")
    assert calc.overdue_fine(30, Decimal("1.50"), Decimal("20.00")) == Decimal("20.00")
    assert calc.overdue_fine(3, Decimal("1.50"), Decimal("20.00")) == Decimal("4.50")
    # Exact decimal maths, no float drift.
    assert calc.overdue_fine(3, Decimal("0.10"), None) == Decimal("0.30")


def test_renewed_due_date_extends_from_later_of_today_and_due() -> None:
    assert calc.renewed_due_date(date(2026, 5, 20), date(2026, 5, 10), 14) == date(2026, 6, 3)
    assert calc.renewed_due_date(date(2026, 5, 5), date(2026, 5, 10), 7) == date(2026, 5, 17)


def test_lost_charge_falls_back_to_prices() -> None:
    assert calc.lost_charge(Decimal("12.5"), Decimal("9"), Decimal("8")) == Decimal("12.50")
    assert calc.lost_charge(None, Decimal("9"), Decimal("8")) == Decimal("9.00")
    assert calc.lost_charge(None, None, Decimal("8")) == Decimal("8.00")
    assert calc.lost_charge(None, None, None) == Decimal("0.00")


def test_overdue_reminder_days() -> None:
    assert [d for d in range(0, 30) if is_overdue_reminder_day(d)] == [1, 7, 14, 21, 28]
