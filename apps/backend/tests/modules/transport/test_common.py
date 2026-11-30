"""Unit tests for the pure billing helpers shared by transport and hostel."""

from __future__ import annotations

from datetime import date
from decimal import Decimal

from app.modules.transport.common import (
    CurrentLine,
    Period,
    Span,
    WantedLine,
    csv_cell,
    month_end,
    month_periods,
    next_month,
    period_owners,
    periods_from_starts,
    plan_sync,
    year_months,
)

APR, MAY, JUN = date(2030, 4, 1), date(2030, 5, 1), date(2030, 6, 1)
NONE = {"kind": "none"}


def want(period: date, owner: int = 1, amount: str = "500.00", ref: int = 10) -> WantedLine:
    return WantedLine(
        period=period,
        owner_id=owner,
        ref_id=ref,
        amount=Decimal(amount),
        due_date=period.replace(day=10),
        fine_rule=NONE,
        description=f"fee {period:%m}",
    )


def have(
    period: date,
    owner: int = 1,
    amount: str = "500.00",
    *,
    locked: bool = False,
    void: bool = False,
    ref: int = 10,
) -> CurrentLine:
    return CurrentLine(
        period=period,
        owner_id=owner,
        ref_id=ref,
        line_id=100 + period.month,
        amount=Decimal(amount),
        due_date=period.replace(day=10),
        fine_rule=NONE,
        description=f"fee {period:%m}",
        locked=locked,
        void=void,
    )


def test_calendar_helpers() -> None:
    assert month_end(date(2031, 2, 3)) == date(2031, 2, 28)
    assert next_month(date(2030, 12, 15)) == date(2031, 1, 1)
    assert year_months(date(2030, 4, 15), date(2030, 7, 1)) == [APR, MAY, JUN, date(2030, 7, 1)]
    assert month_periods([MAY, APR, MAY]) == [
        Period(APR, date(2030, 4, 30)),
        Period(MAY, date(2030, 5, 31)),
    ]


def test_periods_from_starts_run_to_the_next_start() -> None:
    terms = periods_from_starts([date(2030, 9, 1), date(2030, 4, 1)], date(2031, 3, 31))
    assert terms == [
        Period(date(2030, 4, 1), date(2030, 8, 31)),
        Period(date(2030, 9, 1), date(2031, 3, 31)),
    ]


def test_owner_is_the_span_active_on_the_first_day() -> None:
    periods = month_periods([APR, MAY, JUN])
    # Changed on 15 May: April and May belong to the old row, June to the new one.
    spans = [Span(1, APR, date(2030, 5, 14)), Span(2, date(2030, 5, 15), None)]
    assert period_owners(periods, spans) == {APR: 1, MAY: 1, JUN: 2}


def test_joining_mid_month_pays_that_month_and_empty_rows_never_own() -> None:
    periods = month_periods([APR, MAY, JUN])
    spans = [Span(1, date(2030, 4, 20), None), Span(9, MAY, date(2030, 4, 30))]
    assert period_owners(periods, spans) == {APR: 1, MAY: 1, JUN: 1}
    cancelled = [Span(1, APR, date(2030, 5, 31))]
    assert period_owners(periods, cancelled) == {APR: 1, MAY: 1}


def test_span_overlaps() -> None:
    span = Span(1, APR, date(2030, 5, 31))
    assert span.overlaps(date(2030, 5, 1), None)
    assert not span.overlaps(JUN, None)
    assert not Span(2, MAY, date(2030, 4, 30)).overlaps(APR, None)


def test_plan_creates_updates_and_removes_untouched_lines() -> None:
    plan = plan_sync(
        {APR: want(APR), MAY: want(MAY, amount="600.00")},
        {MAY: have(MAY), JUN: have(JUN)},
    )
    assert [w.period for w in plan.create] == [APR]
    assert [c.period for c, _ in plan.update] == [MAY]
    assert [c.period for c in plan.remove] == [JUN]
    assert plan.locked == []
    assert plan.unchanged == 0


def test_plan_never_touches_lines_with_money() -> None:
    plan = plan_sync(
        {MAY: want(MAY, amount="600.00")},
        {MAY: have(MAY, locked=True), JUN: have(JUN, locked=True)},
    )
    assert plan.create == []
    assert plan.update == []
    assert plan.remove == []
    assert [c.period for c, _ in plan.locked] == [MAY, JUN]
    assert plan.locked_from(JUN) == [JUN]


def test_plan_repoints_a_paid_line_when_only_the_owner_changes() -> None:
    plan = plan_sync({MAY: want(MAY, owner=2)}, {MAY: have(MAY, owner=1, locked=True)})
    assert [(c.owner_id, w.owner_id) for c, w in plan.repoint] == [(1, 2)]
    assert plan.locked == []


def test_plan_recreates_lines_of_a_cancelled_invoice() -> None:
    plan = plan_sync({MAY: want(MAY)}, {MAY: have(MAY, void=True), JUN: have(JUN, void=True)})
    assert [w.period for w in plan.create] == [MAY]
    assert [c.period for c in plan.drop] == [JUN]


def test_plan_counts_unchanged() -> None:
    plan = plan_sync({APR: want(APR)}, {APR: have(APR)})
    assert plan.unchanged == 1
    assert plan.changes == 0


def test_csv_cell_neutralises_formulas() -> None:
    assert csv_cell("=SUM(A1)") == "'=SUM(A1)"
    assert csv_cell("@cmd") == "'@cmd"
    assert csv_cell("-12.50") == "-12.50"
    assert csv_cell(None) == ""
    assert csv_cell(date(2030, 4, 1)) == "2030-04-01"
    assert csv_cell(True) == "yes"
