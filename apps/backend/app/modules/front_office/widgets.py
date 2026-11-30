"""Front office dashboard widgets (legacy ``enquiry_overview_widegts`` and
``conveted_leads_widegts``): enquiries dated in the current month of the school calendar."""

from __future__ import annotations

from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.dashboard.helpers import month_end, month_start
from app.modules.dashboard.registry import WidgetContext, register_widget
from app.modules.front_office import repository as repo
from app.modules.front_office.models import EnquiryStatus

MODULE = "front_office"
LABELS = {
    EnquiryStatus.ACTIVE: "Active",
    EnquiryStatus.PASSIVE: "Passive",
    EnquiryStatus.WON: "Won",
    EnquiryStatus.LOST: "Lost",
    EnquiryStatus.DEAD: "Dead",
}


async def _month_counts(db: AsyncSession, ctx: WidgetContext) -> dict[str, int]:
    return await repo.enquiry_status_counts(db, month_start(ctx.today), month_end(ctx.today))


@register_widget(
    "enquiry_overview_widget",
    title="Enquiries this month",
    kind="donut",
    module=MODULE,
    order=60,
)
async def enquiry_overview(db: AsyncSession, ctx: WidgetContext) -> dict[str, Any]:
    counts = await _month_counts(db, ctx)
    series = [
        {"label": label, "value": counts.get(status.value, 0)} for status, label in LABELS.items()
    ]
    return {"series": series, "value": sum(counts.values()), "format": "number"}


@register_widget(
    "converted_leads_widget",
    title="Converted leads this month",
    kind="stat",
    module=MODULE,
    order=61,
)
async def converted_leads(db: AsyncSession, ctx: WidgetContext) -> dict[str, Any]:
    counts = await _month_counts(db, ctx)
    return {
        "value": counts.get(EnquiryStatus.WON.value, 0),
        "format": "number",
        "hint": "out_of",
        "hint_value": sum(counts.values()),
    }
