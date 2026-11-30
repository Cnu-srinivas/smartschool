"""Calendar test helpers."""

from __future__ import annotations

from datetime import date, timedelta
from typing import Any

import httpx
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.attendance.models import AttendanceHoliday
from app.modules.settings.models import SchoolSettings

API = "/api/v1/calendar"


def code(res: httpx.Response) -> str:
    return str(res.json()["error"]["code"])


def in_year(start: date, offset: int) -> date:
    """A date ``offset`` days after the academic year's start (keeps tests inside it)."""
    return start + timedelta(days=offset)


async def holidays(db: AsyncSession) -> dict[tuple[date, int | None], AttendanceHoliday]:
    """Every attendance holiday, keyed like the sync helper."""
    rows = (await db.execute(select(AttendanceHoliday))).scalars().all()
    return {(h.date, h.class_section_id): h for h in rows}


async def holiday_type_id(client: httpx.AsyncClient, headers: dict[str, str], name: str) -> int:
    res = await client.get(f"{API}/holiday-types", headers=headers)
    assert res.status_code == 200, res.text
    return int(next(t["id"] for t in res.json()["items"] if t["name"] == name))


async def create_entry(
    client: httpx.AsyncClient, headers: dict[str, str], **body: Any
) -> dict[str, Any]:
    res = await client.post(f"{API}/annual-entries", json=body, headers=headers)
    assert res.status_code == 201, res.text
    return dict(res.json())


async def set_flags(
    db: AsyncSession, *, modules: dict[str, bool] | None = None, **panels: Any
) -> None:
    row = (await db.execute(select(SchoolSettings))).scalar_one()
    if modules:
        row.modules = {**(row.modules or {}), **modules}
    for panel, flags in panels.items():
        column = f"{panel}_portal"
        setattr(row, column, {**(getattr(row, column) or {}), **flags})
    await db.flush()
