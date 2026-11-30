"""DB queries for backups (no HTTP, no business rules)."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import Select, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.backups.models import BackupArchive, BackupSettings, BackupStatus, BackupTrigger


def list_stmt(status: BackupStatus | None) -> Select[Any]:
    stmt = select(BackupArchive)
    if status is not None:
        stmt = stmt.where(BackupArchive.status == status)
    return stmt


async def get(
    db: AsyncSession, backup_id: int, *, for_update: bool = False
) -> BackupArchive | None:
    stmt = select(BackupArchive).where(BackupArchive.id == backup_id)
    if for_update:
        stmt = stmt.with_for_update()
    return (await db.execute(stmt)).scalar_one_or_none()


async def in_progress(db: AsyncSession) -> list[BackupArchive]:
    stmt = select(BackupArchive).where(
        BackupArchive.status.in_([BackupStatus.PENDING, BackupStatus.RUNNING])
    )
    return list((await db.execute(stmt)).scalars())


async def completed_newest_first(db: AsyncSession) -> list[BackupArchive]:
    stmt = (
        select(BackupArchive)
        .where(BackupArchive.status == BackupStatus.COMPLETED)
        .order_by(BackupArchive.created_at.desc(), BackupArchive.id.desc())
    )
    return list((await db.execute(stmt)).scalars())


async def failed_before(db: AsyncSession, cutoff: datetime) -> list[BackupArchive]:
    stmt = select(BackupArchive).where(
        BackupArchive.status == BackupStatus.FAILED, BackupArchive.created_at < cutoff
    )
    return list((await db.execute(stmt)).scalars())


async def scheduled_since(db: AsyncSession, since: datetime) -> BackupArchive | None:
    stmt = (
        select(BackupArchive)
        .where(BackupArchive.trigger == BackupTrigger.SCHEDULED, BackupArchive.created_at >= since)
        .limit(1)
    )
    return (await db.execute(stmt)).scalar_one_or_none()


async def get_settings_row(db: AsyncSession, *, for_update: bool = False) -> BackupSettings | None:
    stmt = select(BackupSettings).limit(1)
    if for_update:
        stmt = stmt.with_for_update()
    return (await db.execute(stmt)).scalar_one_or_none()
