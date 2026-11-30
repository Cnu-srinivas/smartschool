"""Helpers shared by the ``transport`` and ``hostel`` modules (same owner).

- calendar helpers and billing periods;
- :func:`period_owners`: which assignment / allocation pays for a period;
- :func:`plan_sync`: the pure diff between the lines a module wants billed and the fees lines it
  billed before (what to create, update, re-point, remove, or keep because money is on it);
- CSV responses (formula-injection safe) and the portal feature gate.

Everything except the last two is pure and unit-tested.
"""

from __future__ import annotations

import csv
import io
from calendar import monthrange
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date, datetime, time
from decimal import Decimal
from typing import Any

from fastapi.responses import Response
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.deps import CurrentUser, get_school_settings_row
from app.core.errors import PermissionDenied
from app.modules.settings import service as settings_service
from app.modules.users.models import UserType

# --- Calendar ----------------------------------------------------------------------------------


def month_start(day: date) -> date:
    return day.replace(day=1)


def month_end(day: date) -> date:
    return day.replace(day=monthrange(day.year, day.month)[1])


def next_month(day: date) -> date:
    first = month_start(day)
    return date(first.year + (first.month == 12), first.month % 12 + 1, 1)


def year_months(start: date, end: date) -> list[date]:
    """First days of the months that overlap ``[start, end]``."""
    months: list[date] = []
    current = month_start(start)
    while current <= end:
        months.append(current)
        current = next_month(current)
    return months


def clamp(day: date, low: date, high: date) -> date:
    return min(max(day, low), high)


def shift_day(day: date, days: int) -> date:
    return date.fromordinal(day.toordinal() + days)


# --- Billing periods ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Span:
    """An assignment / allocation: active from ``start`` to ``end`` (inclusive, None = open)."""

    id: int
    start: date
    end: date | None

    @property
    def is_empty(self) -> bool:
        return self.end is not None and self.end < self.start

    def active_on(self, day: date) -> bool:
        return self.start <= day and (self.end is None or day <= self.end)

    def overlaps(self, start: date, end: date | None) -> bool:
        if self.is_empty:
            return False
        starts_before_end = end is None or self.start <= end
        ends_after_start = self.end is None or self.end >= start
        return starts_before_end and ends_after_start


@dataclass(frozen=True, slots=True)
class Period:
    """A billing period: ``start`` is its key (first day of a month, or a term start)."""

    start: date
    end: date


def month_periods(months: Iterable[date]) -> list[Period]:
    return [Period(month_start(m), month_end(m)) for m in sorted(set(months))]


def periods_from_starts(starts: Iterable[date], last_day: date) -> list[Period]:
    """Periods that run from each start to the day before the next one (the last one to
    ``last_day``)."""
    ordered = sorted(set(starts))
    periods = []
    for index, start in enumerate(ordered):
        end = shift_day(ordered[index + 1], -1) if index + 1 < len(ordered) else last_day
        periods.append(Period(start, max(end, start)))
    return periods


def period_owners(periods: Sequence[Period], spans: Sequence[Span]) -> dict[date, int]:
    """Which span pays for each period.

    Rule: the span active on the period's first day; if none was, the first span that starts
    during the period. So a change in the middle of a month leaves that month with the old row
    (billed once), and a student who joins mid-month pays for that month.
    """
    live = sorted((s for s in spans if not s.is_empty), key=lambda s: (s.start, s.id))
    owners: dict[date, int] = {}
    for period in periods:
        owner = next((s for s in live if s.active_on(period.start)), None)
        if owner is None:
            owner = next((s for s in live if period.start <= s.start <= period.end), None)
        if owner is not None:
            owners[period.start] = owner.id
    return owners


# --- Line sync planner -------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class WantedLine:
    """What should be billed for one period."""

    period: date
    owner_id: int  # assignment / allocation id
    ref_id: int  # pickup point / room id
    amount: Decimal
    due_date: date
    fine_rule: dict[str, Any]
    description: str


@dataclass(frozen=True, slots=True)
class CurrentLine:
    """What was billed for one period (mapping row + fresh fees line state)."""

    period: date
    owner_id: int
    ref_id: int
    line_id: int
    amount: Decimal
    due_date: date
    fine_rule: dict[str, Any]
    description: str
    locked: bool  # payments / discount / fine / carry-forward on the fees line
    void: bool  # its fees invoice was cancelled by staff


@dataclass
class SyncPlan:
    create: list[WantedLine] = field(default_factory=list)
    # Untouched fees line whose amount / due date / fine / text changes (mapping follows).
    update: list[tuple[CurrentLine, WantedLine]] = field(default_factory=list)
    # Same money: only the mapping row changes (owner or ref); the fees line is left alone.
    repoint: list[tuple[CurrentLine, WantedLine]] = field(default_factory=list)
    # Untouched lines that are no longer wanted: deleted.
    remove: list[CurrentLine] = field(default_factory=list)
    # Lines on a cancelled invoice that are no longer wanted: only the mapping row goes.
    drop: list[CurrentLine] = field(default_factory=list)
    # Money is on the line and the wanted state differs in money (or it is no longer
    # wanted): the line is kept as is.
    locked: list[tuple[CurrentLine, WantedLine | None]] = field(default_factory=list)
    unchanged: int = 0

    def locked_from(self, first_period: date) -> list[date]:
        return sorted(c.period for c, _ in self.locked if c.period >= first_period)

    @property
    def changes(self) -> int:
        return len(self.create) + len(self.update) + len(self.repoint) + len(self.remove)


def plan_sync(wanted: Mapping[date, WantedLine], current: Mapping[date, CurrentLine]) -> SyncPlan:
    plan = SyncPlan()
    for period in sorted(set(wanted) | set(current)):
        want = wanted.get(period)
        have = current.get(period)
        if have is None:
            if want is not None:
                plan.create.append(want)
            continue
        if have.void:
            if want is not None:
                plan.create.append(want)
            else:
                plan.drop.append(have)
            continue
        if want is None:
            if have.locked:
                plan.locked.append((have, None))
            else:
                plan.remove.append(have)
            continue
        same_money = (
            have.amount == want.amount
            and have.due_date == want.due_date
            and have.fine_rule == want.fine_rule
        )
        same_text = have.description == want.description
        same_link = have.owner_id == want.owner_id and have.ref_id == want.ref_id
        if have.locked:
            if not same_money:
                plan.locked.append((have, want))
            elif same_link:
                plan.unchanged += 1
            else:
                plan.repoint.append((have, want))
        elif same_money and same_text:
            if same_link:
                plan.unchanged += 1
            else:
                plan.repoint.append((have, want))
        else:
            plan.update.append((have, want))
    return plan


# --- CSV ---------------------------------------------------------------------------------------


def csv_cell(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, bool):
        return "yes" if value else "no"
    text = value.isoformat() if isinstance(value, date | datetime | time) else str(value)
    # Neutralise spreadsheet formula injection (a leading = + - @ tab or CR).
    if text and text[0] in "=+-@\t\r" and not _is_number(text):
        return "'" + text
    return text


def _is_number(text: str) -> bool:
    try:
        Decimal(text)
    except ArithmeticError:
        return False
    return True


def csv_response(filename: str, headers: Sequence[str], rows: Iterable[Sequence[Any]]) -> Response:
    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow(headers)
    for row in rows:
        writer.writerow([csv_cell(v) for v in row])
    return Response(
        buffer.getvalue(),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{filename}.csv"'},
    )


# --- Portal ------------------------------------------------------------------------------------


async def ensure_portal_feature(
    db: AsyncSession, current: CurrentUser, feature: str, module: str
) -> None:
    """The module must be on and the caller's panel (student / parent) feature toggle too."""
    row = await get_school_settings_row(db)
    if row is None:
        return
    panel = "parent" if current.user_type is UserType.PARENT else "student"
    enabled = settings_service.effective_modules(row).get(module, False) and (
        settings_service.effective_portal(row, panel).get(feature, False)
    )
    if not enabled:
        raise PermissionDenied("This feature is disabled for the portal", code="feature_disabled")
