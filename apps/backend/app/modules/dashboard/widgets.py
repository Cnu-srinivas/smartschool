"""Built-in widgets computed from the shared models (students, enrollments, staff, users).

Fees, finance and attendance widgets belong to their modules: they register providers in
their own ``widgets.py`` (see ``app.modules.dashboard.registry``).
"""

from __future__ import annotations

from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.core_academics.models import ClassSection, SchoolClass
from app.modules.core_staff.models import Staff
from app.modules.core_students.models import Enrollment, EnrollmentStatus, Student
from app.modules.dashboard.registry import WidgetContext, register_widget
from app.modules.roles.models import Role
from app.modules.users.models import User, UserType


def _active_enrollments(year_id: int) -> Any:
    return (
        select(Enrollment)
        .join(Student, Student.id == Enrollment.student_id)
        .where(
            Enrollment.academic_year_id == year_id,
            Enrollment.status == EnrollmentStatus.ACTIVE,
            Student.deleted_at.is_(None),
            Student.is_active.is_(True),
        )
    )


@register_widget("student_count_widget", title="Students", kind="stat", order=10)
async def student_count(db: AsyncSession, ctx: WidgetContext) -> dict[str, Any]:
    enrolled = select(func.count()).select_from(
        _active_enrollments(ctx.academic_year.id).subquery()
    )
    month_start = ctx.today.replace(day=1)
    admitted = select(func.count()).where(
        Student.deleted_at.is_(None),
        Student.admission_date.is_not(None),
        Student.admission_date >= month_start,
        Student.admission_date <= ctx.today,
    )
    return {
        "value": int((await db.execute(enrolled)).scalar_one()),
        "format": "number",
        "hint_value": int((await db.execute(admitted)).scalar_one()),
        "hint": "admitted_this_month",
    }


@register_widget(
    "student_head_count_widget", title="Students by class", kind="bar", order=40, size="md"
)
async def students_by_class(db: AsyncSession, ctx: WidgetContext) -> dict[str, Any]:
    stmt = (
        select(SchoolClass.name, func.count(Enrollment.id))
        .select_from(Enrollment)
        .join(Student, Student.id == Enrollment.student_id)
        .join(ClassSection, ClassSection.id == Enrollment.class_section_id)
        .join(SchoolClass, SchoolClass.id == ClassSection.class_id)
        .where(
            Enrollment.academic_year_id == ctx.academic_year.id,
            Enrollment.status == EnrollmentStatus.ACTIVE,
            Student.deleted_at.is_(None),
            Student.is_active.is_(True),
        )
        .group_by(SchoolClass.id, SchoolClass.name, SchoolClass.sort_order)
        .order_by(SchoolClass.sort_order, SchoolClass.name)
    )
    series = [{"label": name, "value": int(count)} for name, count in (await db.execute(stmt))]
    return {"series": series, "value": sum(s["value"] for s in series), "format": "number"}


@register_widget("staff_role_count_widget", title="Staff by role", kind="bar", order=20, size="md")
async def staff_by_role(db: AsyncSession, ctx: WidgetContext) -> dict[str, Any]:
    stmt = (
        select(Role.name, func.count(User.id))
        .select_from(User)
        .join(Role, Role.id == User.role_id)
        .where(
            User.user_type == UserType.STAFF,
            User.deleted_at.is_(None),
            User.is_active.is_(True),
        )
        .group_by(Role.id, Role.name)
        .order_by(func.count(User.id).desc(), Role.name)
    )
    series = [{"label": name, "value": int(count)} for name, count in (await db.execute(stmt))]
    staff_total = select(func.count()).where(Staff.deleted_at.is_(None), Staff.is_active.is_(True))
    return {
        "series": series,
        "value": int((await db.execute(staff_total)).scalar_one()),
        "format": "number",
    }
