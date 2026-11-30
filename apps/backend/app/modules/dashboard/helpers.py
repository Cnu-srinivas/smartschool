"""Small helpers for widget providers (school timezone, date bounds, chart numbers)."""

from __future__ import annotations

from datetime import UTC, date, datetime, time, timedelta
from decimal import Decimal
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.deps import get_school_settings_row


async def school_zone(db: AsyncSession) -> ZoneInfo:
    row = await get_school_settings_row(db)
    try:
        return ZoneInfo(row.timezone) if row and row.timezone else ZoneInfo("UTC")
    except (ZoneInfoNotFoundError, ValueError):
        return ZoneInfo("UTC")


def utc_bounds(first: date, last: date, zone: ZoneInfo) -> tuple[datetime, datetime]:
    """``[first 00:00, last+1 00:00)`` in the school timezone, as UTC instants (so a
    timestamptz range filter can use its index)."""
    start = datetime.combine(first, time.min, tzinfo=zone).astimezone(UTC)
    end = datetime.combine(last + timedelta(days=1), time.min, tzinfo=zone).astimezone(UTC)
    return start, end


def month_start(day: date) -> date:
    return day.replace(day=1)


def month_end(day: date) -> date:
    nxt = (day.replace(day=28) + timedelta(days=4)).replace(day=1)
    return nxt - timedelta(days=1)


def months_between(first: date, last: date) -> list[date]:
    """First day of every month from ``first``'s month to ``last``'s month."""
    out: list[date] = []
    cur = month_start(first)
    while cur <= last:
        out.append(cur)
        cur = (cur.replace(day=28) + timedelta(days=4)).replace(day=1)
    return out


def num(value: Decimal | int | None) -> float:
    """Chart value (series values are JSON numbers; exact totals stay decimal strings)."""
    return float(value or 0)


def money(value: Decimal | None) -> str:
    return format((value or Decimal("0")).quantize(Decimal("0.01")), "f")
