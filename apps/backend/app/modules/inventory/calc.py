"""Pure inventory computations (unit-tested): line totals, stock levels, report maths."""

from __future__ import annotations

from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal

CENT = Decimal("0.01")


class InsufficientStockError(Exception):
    def __init__(self, available: int, requested: int) -> None:
        self.available = available
        self.requested = requested
        super().__init__(f"Only {available} in stock, {requested} requested")


def line_total(quantity: int, unit_price: Decimal) -> Decimal:
    return (Decimal(quantity) * unit_price).quantize(CENT, rounding=ROUND_HALF_UP)


def apply_delta(available: int, delta: int) -> int:
    """New stock after a signed movement; refuses to go below zero."""
    new = available + delta
    if new < 0:
        raise InsufficientStockError(available, -delta)
    return new


def is_low_stock(quantity: int, reorder_level: int) -> bool:
    """Low when a reorder level is set and the stock is at or below it."""
    return reorder_level > 0 and quantity <= reorder_level


@dataclass(frozen=True, slots=True)
class StockPeriod:
    """Ledger totals of one item over a period (issued is a positive number)."""

    opening: int
    stock_in: int
    issued: int
    returned: int
    adjusted: int

    @property
    def closing(self) -> int:
        return self.opening + self.stock_in - self.issued + self.returned + self.adjusted
