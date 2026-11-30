"""Login history: recording (called by auth), listing, CSV export, retention and purge."""

from __future__ import annotations

import csv
import io
from collections.abc import Sequence
from datetime import date, datetime, timedelta
from typing import Any

import structlog
from sqlalchemy import Select, delete, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import audit
from app.core.db import utcnow
from app.core.deps import CurrentUser
from app.core.errors import ValidationFailed
from app.core.pagination import Page, PageParams, apply_sort, like_pattern, paginate
from app.modules.dashboard.helpers import school_zone, utc_bounds
from app.modules.system_config.repository import table_present
from app.modules.user_logs.models import LoginResult, UserLogEntry, UserLogSettings
from app.modules.user_logs.schemas import (
    UserLogPurgeResult,
    UserLogRead,
    UserLogSettingsRead,
    UserLogSettingsUpdate,
)
from app.modules.users.models import User, UserType

logger = structlog.get_logger(__name__)

EXPORT_LIMIT = 50_000
SORTABLE = {
    "created_at": UserLogEntry.created_at,
    "username": UserLogEntry.username,
    "result": UserLogEntry.result,
    "ip_address": UserLogEntry.ip_address,
}
_FORMULA_PREFIXES = ("=", "+", "-", "@", "\t", "\r")


# --- Recording (public API for the auth module) ------------------------------------------------


async def record_login(
    db: AsyncSession,
    *,
    identifier: str,
    result: LoginResult,
    user: User | None = None,
    ip: str | None = None,
    user_agent: str | None = None,
) -> None:
    """Add a login-history row to the caller's transaction (the caller commits).

    Never raises: on a database where the table does not exist yet nothing is recorded.
    """
    try:
        if not await table_present(db, UserLogEntry.__tablename__):
            return
        db.add(
            UserLogEntry(
                user_id=user.id if user else None,
                username=(identifier or "").strip()[:255],
                user_type=user.user_type if user else None,
                role_name=(user.role.name[:100] if user and user.role else None),
                result=result,
                ip_address=(ip or None) and ip[:64],
                user_agent=(user_agent or None) and user_agent[:512],
            )
        )
    except Exception as exc:  # pragma: no cover - logging must never block a login
        logger.warning("user_log_record_failed", error=str(exc)[:200])


# --- Listing / export --------------------------------------------------------------------------


async def _filtered(
    db: AsyncSession,
    *,
    search: str | None,
    result: LoginResult | None,
    user_type: UserType | None,
    user_id: int | None,
    date_from: date | None,
    date_to: date | None,
) -> Select[Any]:
    if date_from and date_to and date_from > date_to:
        raise ValidationFailed(
            "date_from must be on or before date_to", details={"field": "date_from"}
        )
    stmt = select(UserLogEntry)
    if search:
        pattern = like_pattern(search)
        stmt = stmt.where(
            or_(
                UserLogEntry.username.ilike(pattern, escape="\\"),
                UserLogEntry.ip_address.ilike(pattern, escape="\\"),
                UserLogEntry.role_name.ilike(pattern, escape="\\"),
            )
        )
    if result is not None:
        stmt = stmt.where(UserLogEntry.result == result)
    if user_type is not None:
        stmt = stmt.where(UserLogEntry.user_type == user_type)
    if user_id is not None:
        stmt = stmt.where(UserLogEntry.user_id == user_id)
    if date_from or date_to:
        zone = await school_zone(db)
        start, end = utc_bounds(date_from or date(2000, 1, 1), date_to or date(2999, 12, 31), zone)
        if date_from:
            stmt = stmt.where(UserLogEntry.created_at >= start)
        if date_to:
            stmt = stmt.where(UserLogEntry.created_at < end)
    return stmt


async def list_entries(db: AsyncSession, params: PageParams, **filters: Any) -> Page[UserLogRead]:
    stmt = apply_sort(
        await _filtered(db, search=params.search, **filters),
        params.sort,
        SORTABLE,
        [UserLogEntry.created_at.desc(), UserLogEntry.id.desc()],
    )
    rows, total = await paginate(db, stmt, params)
    return Page[UserLogRead](
        items=[UserLogRead.model_validate(r) for r in rows],
        total=total,
        page=params.page,
        size=params.size,
    )


def csv_cell(value: object) -> str:
    """Text for a CSV cell, neutralising spreadsheet formulas (usernames and user agents are
    typed by whoever tried to sign in)."""
    if value is None:
        return ""
    text = value.isoformat() if isinstance(value, datetime) else str(getattr(value, "value", value))
    return f"'{text}" if text.startswith(_FORMULA_PREFIXES) else text


def to_csv(rows: Sequence[UserLogEntry]) -> str:
    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow(
        ["time_utc", "username", "user_type", "role", "result", "ip_address", "user_agent"]
    )
    for row in rows:
        values = (
            row.created_at,
            row.username,
            row.user_type,
            row.role_name,
            row.result,
            row.ip_address,
            row.user_agent,
        )
        writer.writerow(csv_cell(v) for v in values)
    return buffer.getvalue()


async def export_csv(
    db: AsyncSession, actor: CurrentUser, search: str | None, **filters: Any
) -> str:
    stmt = (await _filtered(db, search=search, **filters)).order_by(
        UserLogEntry.created_at.desc(), UserLogEntry.id.desc()
    )
    rows = list((await db.execute(stmt.limit(EXPORT_LIMIT))).scalars())
    await audit.record(db, actor, "export", "user_log", None, {"rows": len(rows)})
    await db.commit()
    return to_csv(rows)


# --- Retention / purge -------------------------------------------------------------------------


async def get_or_create_settings(db: AsyncSession) -> UserLogSettings:
    row = (await db.execute(select(UserLogSettings).limit(1))).scalar_one_or_none()
    if row is None:
        row = UserLogSettings(retention_days=365)
        db.add(row)
        await db.flush()
    return row


async def read_settings(db: AsyncSession) -> UserLogSettingsRead:
    row = await get_or_create_settings(db)
    await db.commit()
    return UserLogSettingsRead.model_validate(row)


async def update_settings(
    db: AsyncSession, actor: CurrentUser, data: UserLogSettingsUpdate
) -> UserLogSettingsRead:
    row = await get_or_create_settings(db)
    before = row.retention_days
    row.retention_days = data.retention_days
    await audit.record(
        db,
        actor,
        "update",
        "user_log_settings",
        row.id,
        {"retention_days": {"from": before, "to": data.retention_days}},
    )
    await db.commit()
    return UserLogSettingsRead.model_validate(row)


async def delete_older_than(db: AsyncSession, cutoff: datetime) -> int:
    result = await db.execute(delete(UserLogEntry).where(UserLogEntry.created_at < cutoff))
    return int(getattr(result, "rowcount", 0) or 0)


async def purge(db: AsyncSession, actor: CurrentUser, older_than_days: int) -> UserLogPurgeResult:
    cutoff = utcnow() - timedelta(days=older_than_days)
    deleted = await delete_older_than(db, cutoff)
    await audit.record(
        db,
        actor,
        "purge",
        "user_log",
        None,
        {"older_than_days": older_than_days, "deleted": deleted},
    )
    await db.commit()
    return UserLogPurgeResult(deleted=deleted, cutoff=cutoff)


async def apply_retention(db: AsyncSession, *, now: datetime | None = None) -> int:
    """Delete entries older than the retention period (daily job)."""
    if not await table_present(db, UserLogEntry.__tablename__):
        return 0
    config = await get_or_create_settings(db)
    deleted = await delete_older_than(db, (now or utcnow()) - timedelta(days=config.retention_days))
    if deleted:
        await audit.record(db, None, "retention", "user_log", None, {"deleted": deleted})
    await db.commit()
    return deleted
