"""Collects the widgets the user may see and runs their providers."""

from __future__ import annotations

from datetime import date, datetime
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import structlog
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.deps import CurrentUser, get_school_settings_row
from app.modules.academic_years.models import AcademicYear
from app.modules.dashboard.registry import WidgetContext, WidgetDef, registered_widgets
from app.modules.dashboard.schemas import DashboardRead, WidgetRead
from app.modules.settings import service as settings_service

logger = structlog.get_logger(__name__)


async def school_today(db: AsyncSession) -> date:
    row = await get_school_settings_row(db)
    try:
        zone = ZoneInfo(row.timezone) if row else ZoneInfo("UTC")
    except ZoneInfoNotFoundError:
        zone = ZoneInfo("UTC")
    return datetime.now(zone).date()


async def visible_widgets(db: AsyncSession, actor: CurrentUser) -> list[WidgetDef]:
    row = await get_school_settings_row(db)
    modules = settings_service.effective_modules(row) if row else {}
    return [
        w
        for w in registered_widgets()
        if actor.has_key(w.permission) and (w.module is None or modules.get(w.module, True))
    ]


async def get_widgets(
    db: AsyncSession, actor: CurrentUser, year: AcademicYear, keys: set[str] | None = None
) -> DashboardRead:
    today = await school_today(db)
    ctx = WidgetContext(user=actor, academic_year=year, today=today)
    widgets: list[WidgetRead] = []
    for widget in await visible_widgets(db, actor):
        if keys is not None and widget.key not in keys:
            continue
        data = None
        error = None
        try:
            async with db.begin_nested():
                data = await widget.provider(db, ctx)
        except Exception as exc:  # one broken widget must not break the dashboard
            logger.exception("dashboard_widget_failed", widget=widget.key)
            error = type(exc).__name__
        if data is None and error is None:
            continue
        widgets.append(
            WidgetRead(
                key=widget.key,
                title=widget.title,
                kind=widget.kind,
                size=widget.size,
                order=widget.order,
                data=data,
                error=error,
            )
        )
    return DashboardRead(academic_year_id=year.id, today=today, widgets=widgets)
