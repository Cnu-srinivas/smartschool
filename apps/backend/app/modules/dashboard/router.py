from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Query

from app.core.deps import AcademicYearDep, CurrentUser, DbSession, require_staff_user
from app.modules.dashboard import service
from app.modules.dashboard.schemas import DashboardRead

router = APIRouter(prefix="/dashboard", tags=["dashboard"])

Staff = Annotated[CurrentUser, Depends(require_staff_user())]


@router.get(
    "/widgets",
    response_model=DashboardRead,
    summary="Dashboard widgets the current user may see (dashboard_and_widgets.* keys)",
)
async def get_widgets(
    db: DbSession,
    actor: Staff,
    year: AcademicYearDep,
    keys: Annotated[
        list[str] | None, Query(description="Only these widget keys", max_length=50)
    ] = None,
) -> DashboardRead:
    return await service.get_widgets(db, actor, year, set(keys) if keys else None)
