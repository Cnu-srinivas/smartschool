"""Read-only access to the audit trail (there is intentionally no delete)."""

from __future__ import annotations

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import NotFound
from app.core.pagination import Page, PageParams, apply_sort, paginate
from app.modules.audit import repository as repo
from app.modules.audit.models import AuditLog
from app.modules.audit.schemas import AuditLogRead

SORTABLE = {"created_at": AuditLog.created_at, "action": AuditLog.action, "id": AuditLog.id}


async def list_logs(
    db: AsyncSession, params: PageParams, filters: repo.AuditFilters
) -> Page[AuditLogRead]:
    stmt = apply_sort(
        repo.list_stmt(filters, params.search),
        params.sort,
        SORTABLE,
        [AuditLog.created_at.desc(), AuditLog.id.desc()],
    )
    rows, total = await paginate(db, stmt, params)
    return Page[AuditLogRead](
        items=[AuditLogRead.model_validate(r) for r in rows],
        total=total,
        page=params.page,
        size=params.size,
    )


async def read_log(db: AsyncSession, log_id: int) -> AuditLogRead:
    row = await repo.get(db, log_id)
    if row is None:
        raise NotFound("Audit entry not found")
    return AuditLogRead.model_validate(row)
