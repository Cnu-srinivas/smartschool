"""DB queries for languages (no HTTP, no business rules)."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import ColumnElement, Select, delete, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.pagination import like_pattern
from app.modules.languages.models import LanguageLocale, LanguageOverride, LanguageUserPreference


def languages_stmt(search: str | None, is_enabled: bool | None) -> Select[Any]:
    stmt = select(LanguageLocale)
    if search:
        pattern = like_pattern(search)
        stmt = stmt.where(
            or_(
                LanguageLocale.code.ilike(pattern, escape="\\"),
                LanguageLocale.name.ilike(pattern, escape="\\"),
                LanguageLocale.native_name.ilike(pattern, escape="\\"),
            )
        )
    if is_enabled is not None:
        stmt = stmt.where(LanguageLocale.is_enabled.is_(is_enabled))
    return stmt


async def codes(db: AsyncSession) -> set[str]:
    return set((await db.execute(select(LanguageLocale.code))).scalars())


async def get(db: AsyncSession, language_id: int) -> LanguageLocale | None:
    return await db.get(LanguageLocale, language_id)


async def get_by_code(db: AsyncSession, code: str) -> LanguageLocale | None:
    stmt = select(LanguageLocale).where(func.lower(LanguageLocale.code) == code.lower())
    return (await db.execute(stmt)).scalar_one_or_none()


async def enabled(db: AsyncSession) -> list[LanguageLocale]:
    stmt = (
        select(LanguageLocale)
        .where(LanguageLocale.is_enabled.is_(True))
        .order_by(LanguageLocale.is_builtin.desc(), LanguageLocale.name)
    )
    return list((await db.execute(stmt)).scalars())


async def override_counts(db: AsyncSession, language_ids: list[int]) -> dict[int, int]:
    if not language_ids:
        return {}
    stmt = (
        select(LanguageOverride.language_id, func.count())
        .where(LanguageOverride.language_id.in_(language_ids))
        .group_by(LanguageOverride.language_id)
    )
    return {lang_id: int(count) for lang_id, count in (await db.execute(stmt)).all()}


def overrides_stmt(language_id: int, namespace: str | None, search: str | None) -> Select[Any]:
    stmt = select(LanguageOverride).where(LanguageOverride.language_id == language_id)
    if namespace:
        stmt = stmt.where(LanguageOverride.namespace == namespace)
    if search:
        pattern = like_pattern(search)
        stmt = stmt.where(
            or_(
                LanguageOverride.key.ilike(pattern, escape="\\"),
                LanguageOverride.value.ilike(pattern, escape="\\"),
            )
        )
    return stmt


async def all_overrides(db: AsyncSession, language_id: int) -> list[LanguageOverride]:
    stmt = (
        select(LanguageOverride)
        .where(LanguageOverride.language_id == language_id)
        .order_by(LanguageOverride.namespace, LanguageOverride.key)
    )
    return list((await db.execute(stmt)).scalars())


async def overrides_version(db: AsyncSession, language_id: int) -> tuple[int, datetime | None]:
    stmt = select(func.count(), func.max(LanguageOverride.updated_at)).where(
        LanguageOverride.language_id == language_id
    )
    count, latest = (await db.execute(stmt)).one()
    return int(count), latest


async def get_override(
    db: AsyncSession, language_id: int, namespace: str, key: str
) -> LanguageOverride | None:
    stmt = select(LanguageOverride).where(
        LanguageOverride.language_id == language_id,
        LanguageOverride.namespace == namespace,
        LanguageOverride.key == key,
    )
    return (await db.execute(stmt)).scalar_one_or_none()


async def colliding_keys(db: AsyncSession, language_id: int, namespace: str, key: str) -> list[str]:
    """Keys that cannot coexist with ``key`` in one nested messages object: a parent path
    (``a`` for ``a.b``) or a child path (``a.b`` for ``a``)."""
    parts = key.split(".")
    parents = [".".join(parts[:i]) for i in range(1, len(parts))]
    conditions: list[ColumnElement[bool]] = [
        LanguageOverride.key.like(like_pattern(key + ".")[1:], escape="\\")
    ]
    if parents:
        conditions.append(LanguageOverride.key.in_(parents))
    stmt = select(LanguageOverride.key).where(
        LanguageOverride.language_id == language_id,
        LanguageOverride.namespace == namespace,
        or_(*conditions),
    )
    return list((await db.execute(stmt)).scalars())


async def delete_overrides(db: AsyncSession, language_id: int) -> int:
    result = await db.execute(
        delete(LanguageOverride).where(LanguageOverride.language_id == language_id)
    )
    return int(getattr(result, "rowcount", 0) or 0)


async def get_preference(db: AsyncSession, user_id: int) -> LanguageUserPreference | None:
    stmt = select(LanguageUserPreference).where(LanguageUserPreference.user_id == user_id)
    return (await db.execute(stmt)).scalar_one_or_none()
