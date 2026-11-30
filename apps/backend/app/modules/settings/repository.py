from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings, get_settings
from app.core.permissions import CATALOG, PORTAL_FEATURES
from app.modules.settings.models import SchoolSettings


def default_modules() -> dict[str, bool]:
    return {m.key: True for m in CATALOG}


def default_portal(panel: str) -> dict[str, bool]:
    return {f.key: bool(getattr(f, panel)) for f in PORTAL_FEATURES}


def build_default(config: Settings | None = None) -> SchoolSettings:
    config = config or get_settings()
    return SchoolSettings(
        name=config.default_school_name,
        currency_code=config.default_currency_code.upper(),
        currency_symbol=config.default_currency_symbol,
        timezone=config.default_timezone,
        date_format=config.default_date_format,
        locale=config.default_locale,
        modules=default_modules(),
        student_portal=default_portal("student"),
        parent_portal=default_portal("parent"),
        extra={},
    )


async def get(db: AsyncSession) -> SchoolSettings | None:
    return (await db.execute(select(SchoolSettings).limit(1))).scalar_one_or_none()


async def get_or_create(db: AsyncSession) -> SchoolSettings:
    row = await get(db)
    if row is None:
        row = build_default()
        db.add(row)
        await db.flush()
    return row
