from __future__ import annotations

from datetime import UTC, datetime
from typing import Annotated

from fastapi import APIRouter, Depends, Query

from app.core.deps import CurrentUser, DbSession, require_permission
from app.core.pagination import Page, PageParams, page_params
from app.modules.audit import service
from app.modules.audit.repository import AuditFilters
from app.modules.audit.schemas import AuditLogRead

router = APIRouter(prefix="/audit-logs", tags=["audit"])

CanView = Annotated[CurrentUser, Depends(require_permission("audit_log", "view"))]


def _as_utc(value: datetime | None) -> datetime | None:
    if value is None or value.tzinfo is not None:
        return value
    return value.replace(tzinfo=UTC)


@router.get("", response_model=Page[AuditLogRead], summary="Search the audit trail")
async def list_audit_logs(
    db: DbSession,
    _: CanView,
    params: Annotated[PageParams, Depends(page_params)],
    actor_user_id: Annotated[int | None, Query(ge=1)] = None,
    action: Annotated[str | None, Query(max_length=50)] = None,
    entity_type: Annotated[str | None, Query(max_length=100)] = None,
    entity_id: Annotated[str | None, Query(max_length=64)] = None,
    date_from: Annotated[
        datetime | None,
        Query(description="Inclusive lower bound, ISO 8601 with offset (naive = UTC)"),
    ] = None,
    date_to: Annotated[
        datetime | None,
        Query(description="Exclusive upper bound, ISO 8601 with offset (naive = UTC)"),
    ] = None,
) -> Page[AuditLogRead]:
    date_from, date_to = _as_utc(date_from), _as_utc(date_to)
    filters = AuditFilters(
        actor_user_id=actor_user_id,
        action=action,
        entity_type=entity_type,
        entity_id=entity_id,
        date_from=date_from,
        date_to=date_to,
    )
    return await service.list_logs(db, params, filters)


@router.get("/{log_id}", response_model=AuditLogRead, summary="Get one audit entry")
async def get_audit_log(db: DbSession, _: CanView, log_id: int) -> AuditLogRead:
    return await service.read_log(db, log_id)
