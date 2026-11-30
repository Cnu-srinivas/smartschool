"""Fees dashboard widgets (registered in ``app.modules.dashboard.registry``).

Every provider is one or two aggregate queries. Money totals are decimal strings; chart
series values are JSON numbers. Series labels are machine keys that the frontend
translates (``dashboard.series.<key>``).
"""

from __future__ import annotations

from decimal import Decimal
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.dashboard.helpers import (
    money,
    month_end,
    month_start,
    num,
    school_zone,
    utc_bounds,
)
from app.modules.dashboard.registry import WidgetContext, register_widget
from app.modules.fees import repository as repo
from app.modules.fees.models import (
    FeeInvoice,
    FeeInvoiceLine,
    FeePayment,
    InvoiceStatus,
    PaymentStatus,
)

MODULE = "fees_collection"


async def collected_between(db: AsyncSession, ctx: WidgetContext) -> tuple[Decimal, int]:
    zone = await school_zone(db)
    start, end = utc_bounds(month_start(ctx.today), month_end(ctx.today), zone)
    row = (
        await db.execute(
            select(func.coalesce(func.sum(FeePayment.amount), 0), func.count(FeePayment.id)).where(
                FeePayment.status == PaymentStatus.COMPLETED,
                FeePayment.paid_at >= start,
                FeePayment.paid_at < end,
            )
        )
    ).one()
    return Decimal(row[0]), int(row[1])


@register_widget(
    "monthly_fees_collection_widget",
    title="Fees collected this month",
    kind="stat",
    module=MODULE,
    order=30,
)
async def monthly_fees_collection(db: AsyncSession, ctx: WidgetContext) -> dict[str, Any]:
    total, count = await collected_between(db, ctx)
    return {"value": money(total), "format": "money", "hint": "payments", "hint_value": count}


@register_widget(
    "fees_awaiting_payment_widget",
    title="Fees awaiting payment",
    kind="stat",
    module=MODULE,
    order=32,
)
async def fees_awaiting_payment(db: AsyncSession, ctx: WidgetContext) -> dict[str, Any]:
    balance = repo.line_balance_expr()
    row = (
        await db.execute(
            select(
                func.coalesce(func.sum(balance), 0),
                func.count(func.distinct(FeeInvoice.student_id)),
            )
            .select_from(FeeInvoiceLine)
            .join(FeeInvoice, FeeInvoice.id == FeeInvoiceLine.invoice_id)
            .where(
                FeeInvoice.status == InvoiceStatus.ACTIVE,
                FeeInvoice.academic_year_id == ctx.academic_year.id,
                balance > 0,
            )
        )
    ).one()
    return {
        "value": money(Decimal(row[0])),
        "format": "money",
        "hint": "students_with_dues",
        "hint_value": int(row[1]),
    }


@register_widget(
    "fees_overview_widget",
    title="Fees overview",
    kind="donut",
    module=MODULE,
    order=60,
    size="md",
)
async def fees_overview(db: AsyncSession, ctx: WidgetContext) -> dict[str, Any]:
    """The academic year's invoiced fees split into paid, discounted, carried forward and
    still due."""
    row = (
        await db.execute(
            select(
                func.coalesce(func.sum(FeeInvoiceLine.amount), 0),
                func.coalesce(func.sum(FeeInvoiceLine.paid_amount), 0),
                func.coalesce(func.sum(FeeInvoiceLine.discount_amount), 0),
                func.coalesce(func.sum(FeeInvoiceLine.carried_forward_amount), 0),
            )
            .select_from(FeeInvoiceLine)
            .join(FeeInvoice, FeeInvoice.id == FeeInvoiceLine.invoice_id)
            .where(
                FeeInvoice.status == InvoiceStatus.ACTIVE,
                FeeInvoice.academic_year_id == ctx.academic_year.id,
            )
        )
    ).one()
    total, paid, discount, carried = (Decimal(v) for v in row)
    due = total - paid - discount - carried
    series = [
        {"label": "paid", "value": num(paid)},
        {"label": "due", "value": num(due)},
        {"label": "discount", "value": num(discount)},
    ]
    if carried:
        series.append({"label": "carried_forward", "value": num(carried)})
    return {"series": series, "value": money(total), "format": "money"}
