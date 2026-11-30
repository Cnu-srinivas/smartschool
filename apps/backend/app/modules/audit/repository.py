from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Any

from sqlalchemy import Select, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.pagination import like_pattern
from app.modules.audit.models import AuditLog


@dataclass(frozen=True, slots=True)
class AuditFilters:
    actor_user_id: int | None = None
    action: str | None = None
    entity_type: str | None = None
    entity_id: str | None = None
    date_from: datetime | None = None
    date_to: datetime | None = None


def list_stmt(filters: AuditFilters, search: str | None) -> Select[Any]:
    stmt = select(AuditLog)
    if filters.actor_user_id is not None:
        stmt = stmt.where(AuditLog.actor_user_id == filters.actor_user_id)
    if filters.action:
        stmt = stmt.where(AuditLog.action == filters.action)
    if filters.entity_type:
        stmt = stmt.where(AuditLog.entity_type == filters.entity_type)
    if filters.entity_id:
        stmt = stmt.where(AuditLog.entity_id == filters.entity_id)
    if filters.date_from:
        stmt = stmt.where(AuditLog.created_at >= filters.date_from)
    if filters.date_to:
        stmt = stmt.where(AuditLog.created_at < filters.date_to)
    if search:
        pattern = like_pattern(search)
        stmt = stmt.where(
            or_(
                AuditLog.actor_label.ilike(pattern, escape="\\"),
                AuditLog.entity_type.ilike(pattern, escape="\\"),
                AuditLog.action.ilike(pattern, escape="\\"),
            )
        )
    return stmt


async def get(db: AsyncSession, log_id: int) -> AuditLog | None:
    return await db.get(AuditLog, log_id)
