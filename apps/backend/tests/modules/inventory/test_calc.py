"""Unit tests for the pure inventory computations."""

from __future__ import annotations

from decimal import Decimal

import pytest

from app.modules.inventory import calc


def test_line_total_is_exact() -> None:
    assert calc.line_total(3, Decimal("0.10")) == Decimal("0.30")
    assert calc.line_total(7, Decimal("12.35")) == Decimal("86.45")
    assert calc.line_total(1, Decimal("0")) == Decimal("0.00")


def test_apply_delta_refuses_negative_stock() -> None:
    assert calc.apply_delta(10, -10) == 0
    assert calc.apply_delta(0, 5) == 5
    with pytest.raises(calc.InsufficientStockError) as exc:
        calc.apply_delta(4, -5)
    assert exc.value.available == 4
    assert exc.value.requested == 5


@pytest.mark.parametrize(
    ("quantity", "level", "low"),
    [(0, 0, False), (5, 0, False), (5, 5, True), (4, 5, True), (6, 5, False)],
)
def test_is_low_stock(quantity: int, level: int, low: bool) -> None:
    assert calc.is_low_stock(quantity, level) is low


def test_stock_period_closing() -> None:
    period = calc.StockPeriod(opening=10, stock_in=5, issued=7, returned=2, adjusted=-1)
    assert period.closing == 9
