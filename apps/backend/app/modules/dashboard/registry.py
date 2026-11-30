"""Pluggable dashboard widget registry.

Any module can contribute widgets by adding ``app/modules/<module>/widgets.py``::

    from app.modules.dashboard.registry import WidgetContext, register_widget

    @register_widget(
        "monthly_fees_collection_widget",   # a dashboard_and_widgets permission resource
        title="Fees collected this month",
        kind="stat",                        # "stat" | "bar" | "donut" | "list"
        module="fees_collection",           # hidden when that module is switched off
        order=30,
    )
    async def monthly_fees(db: AsyncSession, ctx: WidgetContext) -> dict[str, Any] | None:
        total = ...  # one aggregate query, scoped to ctx.academic_year / ctx.today
        return {"value": str(total), "format": "money"}

The key must be a resource of the ``dashboard_and_widgets`` module in
``app/core/permissions.py``; ``GET /dashboard/widgets`` only returns widgets whose
``<key>:view`` permission the user has. Return ``None`` to hide the widget (e.g. no data
source yet). ``widgets.py`` files are imported automatically; nothing else to register.

Data shapes the frontend renders:
- ``stat``: ``{"value": int | str, "format": "number" | "money" | "percent", "hint": str?}``
- ``bar`` / ``donut``: ``{"series": [{"label": str, "value": number}], "value": total?,
  "format": ...}``
- ``list``: ``{"items": [{"label": str, "value": str | number, "href": str?}]}``
"""

from __future__ import annotations

import importlib
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import date
from functools import lru_cache
from typing import Any, Literal

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db_registry import iter_module_names
from app.core.deps import CurrentUser
from app.core.permissions import is_valid_permission, module_for_resource
from app.modules.academic_years.models import AcademicYear

WidgetKind = Literal["stat", "bar", "donut", "list"]
WidgetSize = Literal["sm", "md", "lg"]
WIDGET_MODULE = "dashboard_and_widgets"


@dataclass(frozen=True, slots=True)
class WidgetContext:
    user: CurrentUser
    academic_year: AcademicYear
    today: date


WidgetProvider = Callable[[AsyncSession, WidgetContext], Awaitable[dict[str, Any] | None]]


@dataclass(frozen=True, slots=True)
class WidgetDef:
    key: str
    title: str
    kind: WidgetKind
    provider: WidgetProvider
    module: str | None = None
    order: int = 100
    size: WidgetSize = "sm"

    @property
    def permission(self) -> str:
        return f"{self.key}:view"


_REGISTRY: dict[str, WidgetDef] = {}


def register_widget(
    key: str,
    *,
    title: str,
    kind: WidgetKind = "stat",
    module: str | None = None,
    order: int = 100,
    size: WidgetSize = "sm",
) -> Callable[[WidgetProvider], WidgetProvider]:
    """Decorator registering ``provider`` for the widget ``key`` (fails fast on bad keys)."""
    if not is_valid_permission(key, "view") or module_for_resource(key) != WIDGET_MODULE:
        raise RuntimeError(
            f"Unknown dashboard widget '{key}': it must be a '{WIDGET_MODULE}' resource "
            "in app/core/permissions.py"
        )

    def decorator(provider: WidgetProvider) -> WidgetProvider:
        existing = _REGISTRY.get(key)
        if existing is not None and existing.provider is not provider:
            qualname = getattr(existing.provider, "__qualname__", repr(existing.provider))
            raise RuntimeError(f"Dashboard widget '{key}' is already provided by {qualname}")
        _REGISTRY[key] = WidgetDef(
            key=key, title=title, kind=kind, provider=provider, module=module, order=order,
            size=size,
        )  # fmt: skip
        return provider

    return decorator


def unregister_widget(key: str) -> None:
    """For tests."""
    _REGISTRY.pop(key, None)


@lru_cache
def load_widget_modules() -> None:
    """Import every ``app.modules.<name>.widgets`` so their decorators run."""
    for name in iter_module_names():
        dotted = f"app.modules.{name}.widgets"
        try:
            importlib.import_module(dotted)
        except ModuleNotFoundError as exc:
            if exc.name != dotted:
                raise


def registered_widgets() -> list[WidgetDef]:
    load_widget_modules()
    return sorted(_REGISTRY.values(), key=lambda w: (w.order, w.key))
