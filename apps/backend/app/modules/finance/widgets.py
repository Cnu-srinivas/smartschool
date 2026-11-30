"""Finance dashboard widgets: expenses this month, income/expense by head, and fee
collections vs expenses (per day of the month and per month of the academic year).

Aggregates run in SQL. Fee collections are read through ``finance.reports``' existing
dependency on the fees payments table (completed payments, net of reversals); local dates
use the school timezone.
"""

from __future__ import annotations

from datetime import date, timedelta
from decimal import Decimal
from typing import Any

from sqlalchemy import Date, cast, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.dashboard.helpers import (
    money,
    month_end,
    month_start,
    months_between,
    num,
    school_zone,
    utc_bounds,
)
from app.modules.dashboard.registry import WidgetContext, register_widget
from app.modules.fees.models import FeePayment, PaymentStatus
from app.modules.finance.models import Expense, ExpenseHead, Income, IncomeHead

SERIES_KEYS = ["fees", "expense"]


@register_widget(
    "monthly_expense_widget", title="Expenses this month", kind="stat", module="expense", order=34
)
async def monthly_expense(db: AsyncSession, ctx: WidgetContext) -> dict[str, Any]:
    row = (
        await db.execute(
            select(func.coalesce(func.sum(Expense.amount), 0), func.count(Expense.id)).where(
                Expense.deleted_at.is_(None),
                Expense.entry_date >= month_start(ctx.today),
                Expense.entry_date <= month_end(ctx.today),
            )
        )
    ).one()
    return {
        "value": money(Decimal(row[0])),
        "format": "money",
        "hint": "entries",
        "hint_value": int(row[1]),
    }


async def _by_head(
    db: AsyncSession,
    entry: type[Income] | type[Expense],
    head: type[IncomeHead] | type[ExpenseHead],
    ctx: WidgetContext,
) -> dict[str, Any]:
    stmt = (
        select(head.name, func.sum(entry.amount))
        .join(head, head.id == entry.head_id)
        .where(
            entry.deleted_at.is_(None),
            entry.entry_date >= month_start(ctx.today),
            entry.entry_date <= month_end(ctx.today),
        )
        .group_by(head.id, head.name)
        .order_by(func.sum(entry.amount).desc(), head.name)
    )
    rows = (await db.execute(stmt)).all()
    total = sum((Decimal(r[1]) for r in rows), Decimal("0"))
    return {
        "series": [{"label": name, "value": num(amount)} for name, amount in rows],
        "value": money(total),
        "format": "money",
    }


@register_widget(
    "income_donut_graph", title="Income this month", kind="donut", module="income", order=70,
    size="md",
)  # fmt: skip
async def income_donut(db: AsyncSession, ctx: WidgetContext) -> dict[str, Any]:
    return await _by_head(db, Income, IncomeHead, ctx)


@register_widget(
    "expense_donut_graph", title="Expenses this month", kind="donut", module="expense", order=72,
    size="md",
)  # fmt: skip
async def expense_donut(db: AsyncSession, ctx: WidgetContext) -> dict[str, Any]:
    return await _by_head(db, Expense, ExpenseHead, ctx)


async def _fees_by(db: AsyncSession, first: date, last: date, unit: str) -> dict[date, Decimal]:
    zone = await school_zone(db)
    start, end = utc_bounds(first, last, zone)
    local_day = cast(func.timezone(zone.key, FeePayment.paid_at), Date)
    bucket = local_day if unit == "day" else cast(func.date_trunc("month", local_day), Date)
    rows = await db.execute(
        select(bucket, func.sum(FeePayment.amount))
        .where(
            FeePayment.status == PaymentStatus.COMPLETED,
            FeePayment.paid_at >= start,
            FeePayment.paid_at < end,
        )
        .group_by(bucket)
    )
    return {r[0]: Decimal(r[1]) for r in rows.all()}


async def _expenses_by(db: AsyncSession, first: date, last: date, unit: str) -> dict[date, Decimal]:
    bucket = (
        Expense.entry_date
        if unit == "day"
        else cast(func.date_trunc("month", Expense.entry_date), Date)
    )
    rows = await db.execute(
        select(bucket, func.sum(Expense.amount))
        .where(
            Expense.deleted_at.is_(None),
            Expense.entry_date >= first,
            Expense.entry_date <= last,
        )
        .group_by(bucket)
    )
    return {r[0]: Decimal(r[1]) for r in rows.all()}


def _grouped(
    buckets: list[date], label: Any, fees: dict[date, Decimal], expense: dict[date, Decimal]
) -> dict[str, Any]:
    series = []
    for b in buckets:
        f, e = fees.get(b, Decimal("0")), expense.get(b, Decimal("0"))
        series.append(
            {"label": label(b), "value": num(f), "values": {"fees": num(f), "expense": num(e)}}
        )
    return {
        "series": series,
        "keys": SERIES_KEYS,
        "format": "money",
        "totals": {
            "fees": money(sum(fees.values(), Decimal("0"))),
            "expense": money(sum(expense.values(), Decimal("0"))),
        },
    }


@register_widget(
    "fees_collection_expense_monthly_chart",
    title="Fees collection and expenses this month",
    kind="bar",
    module="fees_collection",
    order=80,
    size="lg",
)
async def collection_vs_expense_month(db: AsyncSession, ctx: WidgetContext) -> dict[str, Any]:
    first, last = month_start(ctx.today), ctx.today
    days = [first + timedelta(days=i) for i in range((last - first).days + 1)]
    fees = await _fees_by(db, first, last, "day")
    expense = await _expenses_by(db, first, last, "day")
    return _grouped(days, lambda d: f"{d.day:02d}", fees, expense)


@register_widget(
    "fees_collection_expense_yearly_chart",
    title="Fees collection and expenses this academic year",
    kind="bar",
    module="fees_collection",
    order=82,
    size="lg",
)
async def collection_vs_expense_year(db: AsyncSession, ctx: WidgetContext) -> dict[str, Any]:
    year = ctx.academic_year
    first, last = year.start_date, min(year.end_date, max(ctx.today, year.start_date))
    months = months_between(first, last)
    fees = await _fees_by(db, first, last, "month")
    expense = await _expenses_by(db, first, last, "month")
    return _grouped(months, lambda d: f"{d.year}-{d.month:02d}", fees, expense)
