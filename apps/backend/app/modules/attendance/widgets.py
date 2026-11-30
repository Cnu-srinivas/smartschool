"""Student attendance dashboard widgets (today, in the school timezone)."""

from __future__ import annotations

from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.attendance.models import (
    AttendanceType,
    LeaveStatus,
    StudentAttendance,
    StudentLeaveRequest,
)
from app.modules.core_students.models import Enrollment, EnrollmentStatus, Student
from app.modules.dashboard.registry import WidgetContext, register_widget

MODULE = "student_attendance"


def _year_enrollments(year_id: int) -> Any:
    return (
        select(Enrollment.id)
        .join(Student, Student.id == Enrollment.student_id)
        .where(
            Enrollment.academic_year_id == year_id,
            Enrollment.status == EnrollmentStatus.ACTIVE,
            Student.deleted_at.is_(None),
            Student.is_active.is_(True),
        )
    )


@register_widget(
    "today_attendance_widget",
    title="Attendance today",
    kind="donut",
    module=MODULE,
    order=50,
    size="md",
)
async def today_attendance(db: AsyncSession, ctx: WidgetContext) -> dict[str, Any]:
    """Students marked today per attendance type (a student counts once per type, so period
    attendance is not multiplied by the number of periods)."""
    rows = (
        await db.execute(
            select(AttendanceType.name, func.count(func.distinct(StudentAttendance.enrollment_id)))
            .join(AttendanceType, AttendanceType.id == StudentAttendance.attendance_type_id)
            .where(
                StudentAttendance.date == ctx.today,
                StudentAttendance.enrollment_id.in_(_year_enrollments(ctx.academic_year.id)),
            )
            .group_by(AttendanceType.id, AttendanceType.name, AttendanceType.sort_order)
            .order_by(AttendanceType.sort_order, AttendanceType.name)
        )
    ).all()
    marked = (
        await db.execute(
            select(func.count(func.distinct(StudentAttendance.enrollment_id))).where(
                StudentAttendance.date == ctx.today,
                StudentAttendance.enrollment_id.in_(_year_enrollments(ctx.academic_year.id)),
            )
        )
    ).scalar_one()
    return {
        "series": [{"label": name, "value": int(n)} for name, n in rows],
        "value": int(marked),
        "format": "number",
    }


@register_widget(
    "student_present_today_widget",
    title="Students present today",
    kind="stat",
    module=MODULE,
    order=36,
)
async def student_present_today(db: AsyncSession, ctx: WidgetContext) -> dict[str, Any]:
    enrolled = select(func.count()).select_from(_year_enrollments(ctx.academic_year.id).subquery())
    present = (
        select(func.count(func.distinct(StudentAttendance.enrollment_id)))
        .join(AttendanceType, AttendanceType.id == StudentAttendance.attendance_type_id)
        .where(
            StudentAttendance.date == ctx.today,
            AttendanceType.counts_as_present.is_(True),
            StudentAttendance.enrollment_id.in_(_year_enrollments(ctx.academic_year.id)),
        )
    )
    return {
        "value": int((await db.execute(present)).scalar_one()),
        "format": "number",
        "hint": "out_of",
        "hint_value": int((await db.execute(enrolled)).scalar_one()),
    }


@register_widget(
    "student_approved_leave_widget",
    title="Students on approved leave today",
    kind="stat",
    module=MODULE,
    order=38,
)
async def student_approved_leave(db: AsyncSession, ctx: WidgetContext) -> dict[str, Any]:
    base = select(StudentLeaveRequest.enrollment_id).where(
        StudentLeaveRequest.status == LeaveStatus.APPROVED,
        StudentLeaveRequest.enrollment_id.in_(_year_enrollments(ctx.academic_year.id)),
    )
    today = base.where(
        StudentLeaveRequest.from_date <= ctx.today, StudentLeaveRequest.to_date >= ctx.today
    )
    upcoming = base.where(StudentLeaveRequest.from_date > ctx.today)
    count = select(func.count(func.distinct(today.subquery().c.enrollment_id)))
    count_upcoming = select(func.count()).select_from(upcoming.subquery())
    return {
        "value": int((await db.execute(count)).scalar_one()),
        "format": "number",
        "hint": "upcoming",
        "hint_value": int((await db.execute(count_upcoming)).scalar_one()),
    }
