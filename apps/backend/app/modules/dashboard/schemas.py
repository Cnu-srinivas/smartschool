from __future__ import annotations

from datetime import date
from typing import Any

from pydantic import BaseModel

from app.modules.dashboard.registry import WidgetKind, WidgetSize


class WidgetRead(BaseModel):
    key: str
    title: str
    kind: WidgetKind
    size: WidgetSize
    order: int
    data: dict[str, Any] | None
    error: str | None = None


class DashboardRead(BaseModel):
    academic_year_id: int
    today: date
    widgets: list[WidgetRead]
