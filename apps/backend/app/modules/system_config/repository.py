"""DB queries for ``system_config`` (no HTTP, no business rules)."""

from __future__ import annotations

from typing import Any

from sqlalchemy import Select, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.pagination import like_pattern
from app.modules.system_config.models import (
    PrintKind,
    SystemConfigCurrency,
    SystemConfigEmail,
    SystemConfigPrintTemplate,
    SystemConfigSms,
    SystemConfigUploadRule,
    UploadCategory,
)

# Tables that exist once their migration ran; probed before reads on hot paths (uploads)
# so a database without them degrades to the built-in defaults instead of failing.
_present_tables: set[str] = set()


async def table_present(db: AsyncSession, name: str) -> bool:
    if name in _present_tables:
        return True
    with db.no_autoflush:
        found = await db.scalar(text("SELECT to_regclass(:name) IS NOT NULL"), {"name": name})
    if found:
        _present_tables.add(name)
    return bool(found)


async def get_email(db: AsyncSession, *, for_update: bool = False) -> SystemConfigEmail | None:
    stmt = select(SystemConfigEmail).limit(1)
    if for_update:
        stmt = stmt.with_for_update()
    return (await db.execute(stmt)).scalar_one_or_none()


async def get_sms(db: AsyncSession, *, for_update: bool = False) -> SystemConfigSms | None:
    stmt = select(SystemConfigSms).limit(1)
    if for_update:
        stmt = stmt.with_for_update()
    return (await db.execute(stmt)).scalar_one_or_none()


async def list_print_templates(db: AsyncSession) -> list[SystemConfigPrintTemplate]:
    return list((await db.execute(select(SystemConfigPrintTemplate))).scalars())


async def get_print_template(db: AsyncSession, kind: PrintKind) -> SystemConfigPrintTemplate | None:
    stmt = select(SystemConfigPrintTemplate).where(SystemConfigPrintTemplate.kind == kind)
    return (await db.execute(stmt)).scalar_one_or_none()


def currencies_stmt(search: str | None, is_active: bool | None) -> Select[Any]:
    stmt = select(SystemConfigCurrency)
    if search:
        pattern = like_pattern(search)
        stmt = stmt.where(
            SystemConfigCurrency.code.ilike(pattern, escape="\\")
            | SystemConfigCurrency.name.ilike(pattern, escape="\\")
        )
    if is_active is not None:
        stmt = stmt.where(SystemConfigCurrency.is_active.is_(is_active))
    return stmt


async def currency_codes(db: AsyncSession) -> set[str]:
    return set((await db.execute(select(SystemConfigCurrency.code))).scalars())


async def get_currency(db: AsyncSession, currency_id: int) -> SystemConfigCurrency | None:
    return await db.get(SystemConfigCurrency, currency_id)


async def get_currency_by_code(db: AsyncSession, code: str) -> SystemConfigCurrency | None:
    stmt = select(SystemConfigCurrency).where(SystemConfigCurrency.code == code.upper())
    return (await db.execute(stmt)).scalar_one_or_none()


async def active_currencies(db: AsyncSession) -> list[SystemConfigCurrency]:
    stmt = (
        select(SystemConfigCurrency)
        .where(SystemConfigCurrency.is_active.is_(True))
        .order_by(SystemConfigCurrency.code)
    )
    return list((await db.execute(stmt)).scalars())


async def list_upload_rules(db: AsyncSession) -> list[SystemConfigUploadRule]:
    return list((await db.execute(select(SystemConfigUploadRule))).scalars())


async def get_upload_rule(
    db: AsyncSession, category: UploadCategory
) -> SystemConfigUploadRule | None:
    stmt = select(SystemConfigUploadRule).where(SystemConfigUploadRule.category == category)
    return (await db.execute(stmt)).scalar_one_or_none()
