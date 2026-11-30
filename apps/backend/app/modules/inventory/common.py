"""Helpers shared by the inventory services: today, module toggle, CSV."""

from __future__ import annotations

import csv
import io
from collections.abc import Iterable, Sequence
from datetime import date
from decimal import Decimal

from fastapi.responses import Response
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import PermissionDenied, ValidationFailed

MODULE_KEY = "inventory"
CSV_ROW_LIMIT = 20000


async def today(db: AsyncSession) -> date:
    """The school's local date (settings timezone)."""
    from app.modules.dashboard.service import school_today

    return await school_today(db)


async def ensure_enabled(db: AsyncSession) -> None:
    from app.modules.settings.service import is_module_enabled

    if not await is_module_enabled(db, MODULE_KEY):
        raise PermissionDenied("The inventory module is switched off", code="module_disabled")


def check_range(date_from: date | None, date_to: date | None) -> None:
    if date_from and date_to and date_to < date_from:
        raise ValidationFailed(
            "The end date must be on or after the start date",
            details={"date_to": "Before date_from"},
        )


def csv_safe(value: object) -> object:
    """Neutralise spreadsheet formula injection in exported cells."""
    if isinstance(value, str) and value[:1] in ("=", "+", "-", "@", "\t", "\r"):
        return "'" + value
    if isinstance(value, Decimal):
        return format(value, "f")
    return "" if value is None else value


def csv_response(
    header: Sequence[str], rows: Iterable[Sequence[object]], filename: str
) -> Response:
    out = io.StringIO()
    writer = csv.writer(out)
    writer.writerow(header)
    for row in rows:
        writer.writerow([csv_safe(v) for v in row])
    return Response(
        content="﻿" + out.getvalue(),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )
