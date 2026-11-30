"""Pure library computations (unit-tested): due dates, overdue days and fines."""

from __future__ import annotations

from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal

CENT = Decimal("0.01")
ZERO = Decimal("0.00")


def money(value: Decimal | int | None) -> Decimal:
    return Decimal(value or 0).quantize(CENT, rounding=ROUND_HALF_UP)


def default_due_date(issued_on: date, loan_days: int) -> date:
    return issued_on + timedelta(days=loan_days)


def overdue_days(due_on: date, on: date) -> int:
    """Whole days late on ``on`` (0 when returned on or before the due date)."""
    return max(0, (on - due_on).days)


def overdue_fine(days: int, fine_per_day: Decimal, max_fine: Decimal | None) -> Decimal:
    """``days * fine_per_day``, capped at ``max_fine`` (``None`` = no cap)."""
    if days <= 0 or fine_per_day <= 0:
        return ZERO
    amount = money(fine_per_day * days)
    if max_fine is not None and amount > max_fine:
        amount = money(max_fine)
    return amount


def renewed_due_date(current_due: date, today: date, loan_days: int) -> date:
    """A renewal extends the loan by one loan period from the later of today/the due date."""
    return max(current_due, today) + timedelta(days=loan_days)


def lost_charge(
    explicit: Decimal | None, copy_price: Decimal | None, book_price: Decimal | None
) -> Decimal:
    """Replacement charge for a lost copy: the given amount, else the copy/book price."""
    if explicit is not None:
        return money(explicit)
    for price in (copy_price, book_price):
        if price is not None:
            return money(price)
    return ZERO
