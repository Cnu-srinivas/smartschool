"""HR dashboard widgets: staff present today, staff on approved leave today."""

from __future__ import annotations

from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.core_staff.models import Staff
from app.modules.dashboard.registry import WidgetContext, register_widget
from app.modules.hr.models import (
    AttendanceCategory,
    LeaveRequest,
    LeaveStatus,
    StaffAttendance,
    StaffAttendanceType,
)

MODULE = "human_resource"
PRESENT_CATEGORIES = (
    AttendanceCategory.PRESENT,
    AttendanceCategory.LATE,
    AttendanceCategory.HALF_DAY,
)


def _active_staff() -> Any:
    return select(Staff.id).where(Staff.deleted_at.is_(None), Staff.is_active.is_(True))


@register_widget(
    "staff_present_today_widget", title="Staff present today", kind="stat", module=MODULE, order=37
)
async def staff_present_today(db: AsyncSession, ctx: WidgetContext) -> dict[str, Any]:
    present = (
        select(func.count(func.distinct(StaffAttendance.staff_id)))
        .join(StaffAttendanceType, StaffAttendanceType.id == StaffAttendance.attendance_type_id)
        .where(
            StaffAttendance.attendance_date == ctx.today,
            StaffAttendanceType.category.in_(PRESENT_CATEGORIES),
            StaffAttendance.staff_id.in_(_active_staff()),
        )
    )
    total = select(func.count()).select_from(_active_staff().subquery())
    return {
        "value": int((await db.execute(present)).scalar_one()),
        "format": "number",
        "hint": "out_of",
        "hint_value": int((await db.execute(total)).scalar_one()),
    }


@register_widget(
    "staff_approved_leave_widget",
    title="Staff on approved leave today",
    kind="stat",
    module=MODULE,
    order=39,
)
async def staff_approved_leave(db: AsyncSession, ctx: WidgetContext) -> dict[str, Any]:
    base = select(LeaveRequest.staff_id).where(
        LeaveRequest.status == LeaveStatus.APPROVED, LeaveRequest.staff_id.in_(_active_staff())
    )
    today = base.where(LeaveRequest.start_date <= ctx.today, LeaveRequest.end_date >= ctx.today)
    upcoming = base.where(LeaveRequest.start_date > ctx.today)
    return {
        "value": int(
            (
                await db.execute(select(func.count(func.distinct(today.subquery().c.staff_id))))
            ).scalar_one()
        ),
        "format": "number",
        "hint": "upcoming",
        "hint_value": int(
            (await db.execute(select(func.count()).select_from(upcoming.subquery()))).scalar_one()
        ),
    }
