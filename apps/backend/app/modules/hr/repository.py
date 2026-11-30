"""HR queries (no HTTP, no business rules)."""

from __future__ import annotations

from collections.abc import Iterable
from datetime import date
from decimal import Decimal
from typing import Any

from sqlalchemy import Select, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.pagination import like_pattern
from app.modules.core_staff.models import Department, Designation, Staff
from app.modules.hr.models import (
    LeaveAllocation,
    LeaveRequest,
    LeaveStatus,
    LeaveType,
    Payslip,
    SalaryComponent,
    StaffAttendance,
    StaffAttendanceType,
    StaffStatusChange,
)
from app.modules.users.models import User


def staff_list_stmt(
    *,
    search: str | None,
    is_active: bool | None,
    department_id: int | None = None,
    designation_id: int | None = None,
    role_id: int | None = None,
    contract_type: str | None = None,
    staff_ids: Iterable[int] | None = None,
) -> Select[Any]:
    stmt = select(Staff).where(Staff.deleted_at.is_(None))
    if is_active is not None:
        stmt = stmt.where(Staff.is_active.is_(is_active))
    if department_id is not None:
        stmt = stmt.where(Staff.department_id == department_id)
    if designation_id is not None:
        stmt = stmt.where(Staff.designation_id == designation_id)
    if contract_type is not None:
        stmt = stmt.where(Staff.contract_type == contract_type)
    if role_id is not None:
        role_staff = select(User.staff_id).where(
            User.role_id == role_id, User.deleted_at.is_(None), User.staff_id.is_not(None)
        )
        stmt = stmt.where(Staff.id.in_(role_staff))
    if staff_ids is not None:
        stmt = stmt.where(Staff.id.in_(list(staff_ids)))
    if search:
        pattern = like_pattern(search)
        full = func.concat_ws(" ", Staff.first_name, Staff.last_name)
        stmt = stmt.where(
            or_(
                full.ilike(pattern, escape="\\"),
                Staff.employee_id.ilike(pattern, escape="\\"),
                Staff.email.ilike(pattern, escape="\\"),
                Staff.phone.ilike(pattern, escape="\\"),
            )
        )
    return stmt


async def staff_counts(db: AsyncSession, column: Any, ids: Iterable[int]) -> dict[int, int]:
    ids = list(ids)
    if not ids:
        return {}
    stmt = (
        select(column, func.count())
        .where(column.in_(ids), Staff.deleted_at.is_(None))
        .group_by(column)
    )
    return {k: int(v) for k, v in (await db.execute(stmt)).all()}


def master_list_stmt(
    model: type[Department] | type[Designation], search: str | None
) -> Select[Any]:
    stmt = select(model).where(model.deleted_at.is_(None))
    if search:
        stmt = stmt.where(model.name.ilike(like_pattern(search), escape="\\"))
    return stmt


async def master_by_name(
    db: AsyncSession, model: type[Department] | type[Designation], name: str
) -> Department | Designation | None:
    stmt = select(model).where(func.lower(model.name) == name.lower(), model.deleted_at.is_(None))
    return (await db.execute(stmt)).scalars().first()


async def employee_id_taken(
    db: AsyncSession, employee_id: str, exclude_id: int | None = None
) -> bool:
    stmt = select(Staff.id).where(func.lower(Staff.employee_id) == employee_id.lower())
    if exclude_id is not None:
        stmt = stmt.where(Staff.id != exclude_id)
    return (await db.execute(stmt)).first() is not None


async def staff_email_taken(db: AsyncSession, email: str, exclude_id: int | None = None) -> bool:
    stmt = select(Staff.id).where(
        func.lower(Staff.email) == email.lower(), Staff.deleted_at.is_(None)
    )
    if exclude_id is not None:
        stmt = stmt.where(Staff.id != exclude_id)
    return (await db.execute(stmt)).first() is not None


async def employee_ids_with_prefix(db: AsyncSession, prefix: str) -> list[str]:
    stmt = select(Staff.employee_id).where(Staff.employee_id.startswith(prefix, autoescape=True))
    return list((await db.execute(stmt)).scalars())


async def last_status_changes(
    db: AsyncSession, staff_ids: Iterable[int]
) -> dict[int, StaffStatusChange]:
    ids = list(staff_ids)
    if not ids:
        return {}
    stmt = (
        select(StaffStatusChange)
        .where(StaffStatusChange.staff_id.in_(ids))
        .order_by(StaffStatusChange.id)
    )
    # Ascending ids: later rows overwrite earlier ones, leaving the latest change per staff.
    return {c.staff_id: c for c in (await db.execute(stmt)).scalars()}


# --- Attendance -------------------------------------------------------------------------------


async def attendance_types(
    db: AsyncSession, *, active_only: bool = False
) -> list[StaffAttendanceType]:
    stmt = select(StaffAttendanceType).order_by(
        StaffAttendanceType.sort_order, StaffAttendanceType.id
    )
    if active_only:
        stmt = stmt.where(StaffAttendanceType.is_active.is_(True))
    return list((await db.execute(stmt)).scalars())


async def attendance_for(
    db: AsyncSession, staff_ids: Iterable[int], start: date, end: date
) -> list[StaffAttendance]:
    ids = list(staff_ids)
    if not ids:
        return []
    stmt = select(StaffAttendance).where(
        StaffAttendance.staff_id.in_(ids),
        StaffAttendance.attendance_date >= start,
        StaffAttendance.attendance_date <= end,
    )
    return list((await db.execute(stmt)).scalars())


# --- Leave ------------------------------------------------------------------------------------


async def leave_types(db: AsyncSession, *, active_only: bool = False) -> list[LeaveType]:
    stmt = select(LeaveType).where(LeaveType.deleted_at.is_(None)).order_by(LeaveType.name)
    if active_only:
        stmt = stmt.where(LeaveType.is_active.is_(True))
    return list((await db.execute(stmt)).scalars())


async def allocations_for(
    db: AsyncSession,
    academic_year_id: int,
    *,
    staff_id: int | None = None,
    role_id: int | None = None,
) -> list[LeaveAllocation]:
    stmt = select(LeaveAllocation).where(LeaveAllocation.academic_year_id == academic_year_id)
    if staff_id is not None:
        stmt = stmt.where(LeaveAllocation.staff_id == staff_id)
    if role_id is not None:
        stmt = stmt.where(LeaveAllocation.role_id == role_id)
    return list((await db.execute(stmt)).scalars())


async def leave_days_by_type(
    db: AsyncSession,
    staff_id: int,
    academic_year_id: int,
    status: LeaveStatus,
    exclude_id: int | None = None,
) -> dict[int, Decimal]:
    stmt = (
        select(LeaveRequest.leave_type_id, func.coalesce(func.sum(LeaveRequest.days), 0))
        .where(
            LeaveRequest.staff_id == staff_id,
            LeaveRequest.academic_year_id == academic_year_id,
            LeaveRequest.status == status,
        )
        .group_by(LeaveRequest.leave_type_id)
    )
    if exclude_id is not None:
        stmt = stmt.where(LeaveRequest.id != exclude_id)
    return {k: Decimal(v) for k, v in (await db.execute(stmt)).all()}


async def overlapping_requests(
    db: AsyncSession,
    staff_id: int,
    start: date,
    end: date,
    statuses: Iterable[LeaveStatus],
    exclude_id: int | None = None,
) -> list[LeaveRequest]:
    stmt = select(LeaveRequest).where(
        LeaveRequest.staff_id == staff_id,
        LeaveRequest.status.in_(list(statuses)),
        LeaveRequest.start_date <= end,
        LeaveRequest.end_date >= start,
    )
    if exclude_id is not None:
        stmt = stmt.where(LeaveRequest.id != exclude_id)
    return list((await db.execute(stmt)).scalars())


async def approved_leave_in_range(
    db: AsyncSession, staff_ids: Iterable[int], start: date, end: date, *, unpaid_only: bool = False
) -> list[LeaveRequest]:
    ids = list(staff_ids)
    if not ids:
        return []
    stmt = select(LeaveRequest).where(
        LeaveRequest.staff_id.in_(ids),
        LeaveRequest.status == LeaveStatus.APPROVED,
        LeaveRequest.start_date <= end,
        LeaveRequest.end_date >= start,
    )
    if unpaid_only:
        stmt = stmt.join(LeaveType, LeaveType.id == LeaveRequest.leave_type_id).where(
            LeaveType.is_paid.is_(False)
        )
    return list((await db.execute(stmt)).scalars())


# --- Payroll ----------------------------------------------------------------------------------


async def components_for(
    db: AsyncSession, staff_ids: Iterable[int]
) -> dict[int, list[SalaryComponent]]:
    ids = list(staff_ids)
    out: dict[int, list[SalaryComponent]] = {i: [] for i in ids}
    if not ids:
        return out
    stmt = (
        select(SalaryComponent)
        .where(SalaryComponent.staff_id.in_(ids))
        .order_by(SalaryComponent.sort_order, SalaryComponent.id)
    )
    for comp in (await db.execute(stmt)).scalars():
        out[comp.staff_id].append(comp)
    return out


async def payslips_for_period(
    db: AsyncSession, year: int, month: int, staff_ids: Iterable[int]
) -> dict[int, Payslip]:
    ids = list(staff_ids)
    if not ids:
        return {}
    stmt = select(Payslip).where(
        Payslip.year == year, Payslip.month == month, Payslip.staff_id.in_(ids)
    )
    return {p.staff_id: p for p in (await db.execute(stmt)).scalars()}


def payslip_list_stmt(
    *,
    year: int | None,
    month: int | None,
    status: str | None,
    department_id: int | None,
    staff_id: int | None,
    search: str | None,
) -> Select[Any]:
    stmt = select(Payslip)
    if year is not None:
        stmt = stmt.where(Payslip.year == year)
    if month is not None:
        stmt = stmt.where(Payslip.month == month)
    if status is not None:
        stmt = stmt.where(Payslip.status == status)
    if department_id is not None:
        stmt = stmt.where(Payslip.department_id == department_id)
    if staff_id is not None:
        stmt = stmt.where(Payslip.staff_id == staff_id)
    if search:
        pattern = like_pattern(search)
        stmt = stmt.where(
            or_(
                Payslip.staff_name.ilike(pattern, escape="\\"),
                Payslip.employee_id.ilike(pattern, escape="\\"),
            )
        )
    return stmt


async def locked_payslip_months(
    db: AsyncSession, staff_id: int, start: date, end: date
) -> list[Payslip]:
    """Finalized/paid payslips of ``staff_id`` whose month overlaps ``[start, end]``."""
    months = {(d.year, d.month) for d in (start, end)}
    cur = date(start.year, start.month, 1)
    while cur <= end:
        months.add((cur.year, cur.month))
        cur = date(cur.year + (cur.month // 12), cur.month % 12 + 1, 1)
    stmt = select(Payslip).where(Payslip.staff_id == staff_id, Payslip.status != "draft")
    return [p for p in (await db.execute(stmt)).scalars() if (p.year, p.month) in months]
