"""Staff leave: types, per-year allocations, requests, approval and balances.

Rules (fixing legacy docs/40 §7.3 and Q1/Q5/B5):
- ``days`` = working days in [start, end], computed by the server: weekends from HR settings
  and school-wide holidays (attendance module holidays, via
  ``attendance.service.school_holiday_dates``) are excluded;
- ``end >= start``, both inside the request's academic year, no overlap with another pending
  or approved request of the same staff member;
- allocation per academic year: a staff-specific row overrides the default of the staff
  member's login role; no row = 0 days;
- **pending requests do not consume balance**; only approved ones do. The balance is checked
  when approving (and, as a courtesy, when submitting) for paid leave types. Unpaid leave
  types need no allocation and are deducted in payroll (leave without pay);
- a decision cannot change leave in a month whose payslip is finalized or paid.
"""

from __future__ import annotations

from collections.abc import Sequence
from datetime import date
from decimal import Decimal
from functools import partial

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import audit
from app.core.db import utcnow
from app.core.deps import CurrentUser
from app.core.errors import Conflict, NotFound, ValidationFailed
from app.core.pagination import Page, PageParams, apply_sort, paginate
from app.modules.academic_years.models import AcademicYear
from app.modules.communications.notify import notification_hook, notify_safely
from app.modules.communications.recipients import staff_recipients
from app.modules.core_staff.models import Staff
from app.modules.files.models import StoredFile
from app.modules.hr import repository as repo
from app.modules.hr.calc import working_days
from app.modules.hr.common import (
    get_hr_settings,
    get_role_or_404,
    get_staff_or_404,
    notify,
    role_ids_for,
    school_holidays,
)
from app.modules.hr.models import LeaveAllocation, LeaveRequest, LeaveStatus, LeaveType
from app.modules.hr.schemas import (
    AllocationRead,
    AllocationsSet,
    LeaveBalance,
    LeaveBalances,
    LeaveDecision,
    LeaveRequestBase,
    LeaveRequestRead,
    LeaveTypeCreate,
    LeaveTypeRead,
    LeaveTypeUpdate,
    WorkingDays,
)
from app.workers.queue import JobQueue

ZERO = Decimal("0.0")
ONE_DP = Decimal("0.1")
OPEN_STATUSES = (LeaveStatus.PENDING, LeaveStatus.APPROVED)
REQUEST_SORTABLE = {
    "start_date": LeaveRequest.start_date,
    "created_at": LeaveRequest.created_at,
    "status": LeaveRequest.status,
    "id": LeaveRequest.id,
}

# --- Leave types ------------------------------------------------------------------------------


async def _type_or_404(db: AsyncSession, type_id: int) -> LeaveType:
    obj = await db.get(LeaveType, type_id)
    if obj is None or obj.deleted_at is not None:
        raise NotFound("Leave type not found")
    return obj


async def _ensure_type_name(db: AsyncSession, name: str, exclude_id: int | None) -> None:
    for t in await repo.leave_types(db):
        if t.id != exclude_id and t.name.lower() == name.lower():
            raise Conflict(
                "A leave type with this name already exists", details={"name": "duplicate"}
            )


async def list_types(db: AsyncSession, active_only: bool = False) -> list[LeaveTypeRead]:
    return [
        LeaveTypeRead.model_validate(t) for t in await repo.leave_types(db, active_only=active_only)
    ]


async def create_type(db: AsyncSession, actor: CurrentUser, data: LeaveTypeCreate) -> LeaveTypeRead:
    await _ensure_type_name(db, data.name, None)
    obj = LeaveType(**data.model_dump())
    db.add(obj)
    await db.flush()
    await audit.record(db, actor, "create", "leave_type", obj.id, data.model_dump())
    await db.commit()
    return LeaveTypeRead.model_validate(obj)


async def update_type(
    db: AsyncSession, actor: CurrentUser, type_id: int, data: LeaveTypeUpdate
) -> LeaveTypeRead:
    obj = await _type_or_404(db, type_id)
    changes = data.model_dump(exclude_unset=True, exclude_none=True)
    if "name" in changes:
        await _ensure_type_name(db, changes["name"], obj.id)
    before = audit.snapshot(obj, changes)
    for key, value in changes.items():
        setattr(obj, key, value)
    await audit.record(
        db, actor, "update", "leave_type", obj.id, audit.diff(before, audit.snapshot(obj, changes))
    )
    await db.commit()
    return LeaveTypeRead.model_validate(obj)


async def delete_type(db: AsyncSession, actor: CurrentUser, type_id: int) -> None:
    obj = await _type_or_404(db, type_id)
    used = (
        await db.execute(
            select(LeaveRequest.id).where(LeaveRequest.leave_type_id == obj.id).limit(1)
        )
    ).first()
    allocated = (
        await db.execute(
            select(LeaveAllocation.id).where(LeaveAllocation.leave_type_id == obj.id).limit(1)
        )
    ).first()
    if used or allocated:
        raise Conflict(
            "This leave type has allocations or leave requests; deactivate it instead",
            code="in_use",
        )
    obj.soft_delete()
    await audit.record(db, actor, "delete", "leave_type", obj.id, {"name": obj.name})
    await db.commit()


# --- Allocations ------------------------------------------------------------------------------


def _alloc_read(a: LeaveAllocation) -> AllocationRead:
    return AllocationRead(
        id=a.id,
        academic_year_id=a.academic_year_id,
        leave_type_id=a.leave_type_id,
        leave_type_name=a.leave_type.name,
        staff_id=a.staff_id,
        role_id=a.role_id,
        days=a.days,
    )


async def list_allocations(
    db: AsyncSession, year: AcademicYear, staff_id: int | None, role_id: int | None
) -> list[AllocationRead]:
    rows = await repo.allocations_for(db, year.id, staff_id=staff_id, role_id=role_id)
    return [_alloc_read(a) for a in rows if a.leave_type.deleted_at is None]


async def set_allocations(
    db: AsyncSession, actor: CurrentUser, year: AcademicYear, data: AllocationsSet
) -> list[AllocationRead]:
    if data.staff_id is not None:
        await get_staff_or_404(db, data.staff_id)
    else:
        await get_role_or_404(db, data.role_id or 0)
    type_ids = [i.leave_type_id for i in data.items]
    if len(set(type_ids)) != len(type_ids):
        raise ValidationFailed(
            "Each leave type may appear once", details={"items": "duplicate leave type"}
        )
    for type_id in type_ids:
        await _type_or_404(db, type_id)
    target = (
        LeaveAllocation.staff_id == data.staff_id
        if data.staff_id is not None
        else LeaveAllocation.role_id == data.role_id
    )
    await db.execute(
        delete(LeaveAllocation).where(LeaveAllocation.academic_year_id == year.id, target)
    )
    for item in data.items:
        db.add(
            LeaveAllocation(
                academic_year_id=year.id,
                leave_type_id=item.leave_type_id,
                staff_id=data.staff_id,
                role_id=data.role_id,
                days=item.days,
            )
        )
    await db.flush()
    await audit.record(
        db,
        actor,
        "set_allocations",
        "leave_allocation",
        data.staff_id or data.role_id,
        {
            "academic_year_id": year.id,
            "staff_id": data.staff_id,
            "role_id": data.role_id,
            "items": {str(i.leave_type_id): i.days for i in data.items},
        },
    )
    await db.commit()
    return await list_allocations(db, year, data.staff_id, data.role_id)


async def _effective_allocations(
    db: AsyncSession, staff_id: int, year_id: int
) -> dict[int, tuple[Decimal, str]]:
    result: dict[int, tuple[Decimal, str]] = {}
    role_id = (await role_ids_for(db, [staff_id])).get(staff_id)
    if role_id is not None:
        for a in await repo.allocations_for(db, year_id, role_id=role_id):
            result[a.leave_type_id] = (a.days, "role")
    for a in await repo.allocations_for(db, year_id, staff_id=staff_id):
        result[a.leave_type_id] = (a.days, "staff")
    return result


async def balances(db: AsyncSession, staff_id: int, year: AcademicYear) -> LeaveBalances:
    await get_staff_or_404(db, staff_id)
    allocs = await _effective_allocations(db, staff_id, year.id)
    used = await repo.leave_days_by_type(db, staff_id, year.id, LeaveStatus.APPROVED)
    pending = await repo.leave_days_by_type(db, staff_id, year.id, LeaveStatus.PENDING)
    items = []
    for t in await repo.leave_types(db):
        if not t.is_active and t.id not in used and t.id not in allocs:
            continue
        allocated, source = allocs.get(t.id, (ZERO, "none"))
        u = used.get(t.id, ZERO)
        items.append(
            LeaveBalance(
                leave_type_id=t.id,
                leave_type_name=t.name,
                is_paid=t.is_paid,
                allocated=allocated,
                used=u,
                pending=pending.get(t.id, ZERO),
                available=(allocated - u).quantize(ONE_DP) if t.is_paid else ZERO,
                source=source,
            )
        )
    return LeaveBalances(staff_id=staff_id, academic_year_id=year.id, balances=items)


# --- Requests ---------------------------------------------------------------------------------


async def compute_days(db: AsyncSession, start: date, end: date) -> WorkingDays:
    if end < start:
        raise ValidationFailed(
            "end_date must be on or after start_date", details={"end_date": "before start"}
        )
    if (end - start).days > 366:
        raise ValidationFailed("The range cannot exceed one year")
    settings = await get_hr_settings(db)
    holidays = await school_holidays(db, start, end)
    return WorkingDays(
        start_date=start,
        end_date=end,
        days=working_days(start, end, settings.weekend_days, holidays),
        weekend_days=settings.weekend_days,
        holidays_applied=True,
        holidays=sorted(holidays),
    )


async def _to_read(db: AsyncSession, requests: Sequence[LeaveRequest]) -> list[LeaveRequestRead]:
    ids = {r.staff_id for r in requests}
    staff = (
        {s.id: s for s in (await db.execute(select(Staff).where(Staff.id.in_(ids)))).scalars()}
        if ids
        else {}
    )
    out = []
    for r in requests:
        s = staff.get(r.staff_id)
        item = LeaveRequestRead.model_validate(r)
        item.staff_name = s.full_name if s else ""
        item.employee_id = s.employee_id if s else ""
        item.leave_type_name = r.leave_type.name
        item.is_paid = r.leave_type.is_paid
        out.append(item)
    return out


async def _available(
    db: AsyncSession, staff_id: int, year_id: int, leave_type_id: int, exclude_id: int | None
) -> Decimal:
    allocs = await _effective_allocations(db, staff_id, year_id)
    used = await repo.leave_days_by_type(
        db, staff_id, year_id, LeaveStatus.APPROVED, exclude_id=exclude_id
    )
    return allocs.get(leave_type_id, (ZERO, "none"))[0] - used.get(leave_type_id, ZERO)


async def _validate_request(
    db: AsyncSession, staff: Staff, year: AcademicYear, data: LeaveRequestBase
) -> tuple[LeaveType, Decimal]:
    leave_type = await _type_or_404(db, data.leave_type_id)
    if not leave_type.is_active:
        raise ValidationFailed(
            "This leave type is not active", details={"leave_type_id": "inactive"}
        )
    if not staff.is_active:
        raise ValidationFailed("Disabled staff cannot apply for leave")
    if data.start_date < year.start_date or data.end_date > year.end_date:
        raise ValidationFailed(
            "The leave must fall inside the academic year",
            code="outside_academic_year",
            details={"academic_year": {"start": year.start_date, "end": year.end_date}},
        )
    days = Decimal((await compute_days(db, data.start_date, data.end_date)).days).quantize(ONE_DP)
    if days <= 0:
        raise ValidationFailed("The selected range has no working days", code="no_working_days")
    overlaps = await repo.overlapping_requests(
        db, staff.id, data.start_date, data.end_date, OPEN_STATUSES
    )
    if overlaps:
        raise Conflict(
            "This overlaps another pending or approved leave request",
            code="leave_overlap",
            details={"request_ids": [o.id for o in overlaps]},
        )
    if data.attachment_file_id is not None:
        file = await db.get(StoredFile, data.attachment_file_id)
        if file is None or file.deleted_at is not None:
            raise ValidationFailed(
                "Attachment not found", details={"attachment_file_id": "not found"}
            )
    if leave_type.is_paid:
        available = await _available(db, staff.id, year.id, leave_type.id, None)
        if days > available:
            raise ValidationFailed(
                f"Not enough leave balance ({available} day(s) available, {days} requested)",
                code="insufficient_balance",
                details={"available": available, "requested": days},
            )
    return leave_type, days


async def _create(
    db: AsyncSession,
    actor: CurrentUser,
    queue: JobQueue | None,
    staff: Staff,
    year: AcademicYear,
    data: LeaveRequestBase,
) -> LeaveRequestRead:
    leave_type, days = await _validate_request(db, staff, year, data)
    req = LeaveRequest(
        staff_id=staff.id,
        leave_type_id=leave_type.id,
        academic_year_id=year.id,
        start_date=data.start_date,
        end_date=data.end_date,
        days=days,
        reason=data.reason,
        attachment_file_id=data.attachment_file_id,
        status=LeaveStatus.PENDING,
        applied_by_id=actor.id,
    )
    db.add(req)
    await db.flush()
    await audit.record(
        db,
        actor,
        "create",
        "staff_leave_request",
        req.id,
        {
            "staff_id": staff.id,
            "leave_type_id": leave_type.id,
            "start_date": data.start_date,
            "end_date": data.end_date,
            "days": days,
        },
    )
    await db.commit()
    await db.refresh(req, attribute_names=["leave_type"])
    settings = await get_hr_settings(db)
    await notify(
        queue,
        to=[settings.leave_notification_email or ""],
        template="hr_leave_submitted",
        context={
            "staff_name": staff.full_name,
            "employee_id": staff.employee_id,
            "leave_type": leave_type.name,
            "start_date": data.start_date.isoformat(),
            "end_date": data.end_date.isoformat(),
            "days": str(days),
            "reason": data.reason or "",
        },
    )
    return (await _to_read(db, [req]))[0]


async def create_request(
    db: AsyncSession,
    actor: CurrentUser,
    queue: JobQueue | None,
    staff_id: int,
    year: AcademicYear,
    data: LeaveRequestBase,
) -> LeaveRequestRead:
    return await _create(db, actor, queue, await get_staff_or_404(db, staff_id), year, data)


async def list_requests(
    db: AsyncSession,
    params: PageParams,
    *,
    staff_id: int | None = None,
    status: LeaveStatus | None = None,
    leave_type_id: int | None = None,
    academic_year_id: int | None = None,
    date_from: date | None = None,
    date_to: date | None = None,
) -> Page[LeaveRequestRead]:
    stmt = select(LeaveRequest)
    if staff_id is not None:
        stmt = stmt.where(LeaveRequest.staff_id == staff_id)
    if status is not None:
        stmt = stmt.where(LeaveRequest.status == status)
    if leave_type_id is not None:
        stmt = stmt.where(LeaveRequest.leave_type_id == leave_type_id)
    if academic_year_id is not None:
        stmt = stmt.where(LeaveRequest.academic_year_id == academic_year_id)
    if date_from is not None:
        stmt = stmt.where(LeaveRequest.end_date >= date_from)
    if date_to is not None:
        stmt = stmt.where(LeaveRequest.start_date <= date_to)
    if params.search:
        staff_ids = repo.staff_list_stmt(search=params.search, is_active=None).with_only_columns(
            Staff.id
        )
        stmt = stmt.where(LeaveRequest.staff_id.in_(staff_ids))
    stmt = apply_sort(
        stmt,
        params.sort,
        REQUEST_SORTABLE,
        [LeaveRequest.created_at.desc(), LeaveRequest.id.desc()],
    )
    rows, total = await paginate(db, stmt, params)
    return Page[LeaveRequestRead](
        items=await _to_read(db, rows), total=total, page=params.page, size=params.size
    )


async def _request_or_404(db: AsyncSession, request_id: int) -> LeaveRequest:
    req = await db.get(LeaveRequest, request_id)
    if req is None:
        raise NotFound("Leave request not found")
    return req


async def get_request(db: AsyncSession, request_id: int) -> LeaveRequestRead:
    return (await _to_read(db, [await _request_or_404(db, request_id)]))[0]


async def _ensure_not_locked(db: AsyncSession, req: LeaveRequest) -> None:
    locked = await repo.locked_payslip_months(db, req.staff_id, req.start_date, req.end_date)
    if locked:
        raise Conflict(
            "A finalized or paid payslip covers this leave; revert the payslip first",
            code="payroll_locked",
            details={"payslip_ids": [p.id for p in locked]},
        )


@notification_hook("hr.leave_status")
async def _notify_decision(db: AsyncSession, queue: JobQueue | None, request_id: int) -> None:
    """``leave_status`` to the staff member (admin-editable template, Notification Settings
    apply). A revoked approval is a new status and is sent again."""
    async with db.begin_nested():
        req = await db.get(LeaveRequest, request_id)
        if req is None:
            return
        staff = await db.get(Staff, req.staff_id)
        if staff is None:
            return
        status = req.status.value
        context = {
            "applicant_name": staff.full_name,
            "status": status,
            "from_date": req.start_date.isoformat(),
            "to_date": req.end_date.isoformat(),
            "remarks": req.decision_note or "",
            "leave_type": req.leave_type.name,
            "days": str(req.days),
        }
        staff_id = staff.id
        actor_id = req.decided_by_id
    await notify_safely(
        db,
        "leave_status",
        partial(staff_recipients, db, [staff_id]),
        context,
        queue=queue,
        dedupe_key=f"leave_status:staff:{request_id}:{status}",
        link="/admin/hr/my-leave",
        actor_id=actor_id,
    )


async def approve(
    db: AsyncSession,
    actor: CurrentUser,
    queue: JobQueue | None,
    request_id: int,
    data: LeaveDecision,
) -> LeaveRequestRead:
    req = await _request_or_404(db, request_id)
    if req.status is not LeaveStatus.PENDING:
        raise Conflict(
            f"Only pending requests can be approved (this one is {req.status.value})",
            code="invalid_status",
        )
    overlaps = await repo.overlapping_requests(
        db, req.staff_id, req.start_date, req.end_date, [LeaveStatus.APPROVED], exclude_id=req.id
    )
    if overlaps:
        raise Conflict(
            "This overlaps an approved leave request",
            code="leave_overlap",
            details={"request_ids": [o.id for o in overlaps]},
        )
    if req.leave_type.is_paid:
        available = await _available(
            db, req.staff_id, req.academic_year_id, req.leave_type_id, req.id
        )
        if req.days > available:
            raise Conflict(
                f"Not enough leave balance ({available} day(s) available, {req.days} requested)",
                code="insufficient_balance",
                details={"available": available, "requested": req.days},
            )
    await _ensure_not_locked(db, req)
    req.status = LeaveStatus.APPROVED
    req.decision_note = data.note
    req.decided_by_id = actor.id
    req.decided_at = utcnow()
    await audit.record(
        db, actor, "approve", "staff_leave_request", req.id, {"note": data.note, "days": req.days}
    )
    await db.commit()
    result = (await _to_read(db, [req]))[0]
    await _notify_decision(db, queue, req.id)
    return result


async def reject(
    db: AsyncSession,
    actor: CurrentUser,
    queue: JobQueue | None,
    request_id: int,
    data: LeaveDecision,
) -> LeaveRequestRead:
    req = await _request_or_404(db, request_id)
    if req.status not in (LeaveStatus.PENDING, LeaveStatus.APPROVED):
        raise Conflict(f"This request is already {req.status.value}", code="invalid_status")
    if req.status is LeaveStatus.APPROVED:
        await _ensure_not_locked(db, req)
    previous = req.status
    req.status = LeaveStatus.REJECTED
    req.decision_note = data.note
    req.decided_by_id = actor.id
    req.decided_at = utcnow()
    await audit.record(
        db, actor, "reject", "staff_leave_request", req.id, {"note": data.note, "from": previous}
    )
    await db.commit()
    result = (await _to_read(db, [req]))[0]
    await _notify_decision(db, queue, req.id)
    return result


async def cancel_mine(
    db: AsyncSession, actor: CurrentUser, staff_id: int, request_id: int
) -> LeaveRequestRead:
    req = await _request_or_404(db, request_id)
    if req.staff_id != staff_id:
        raise NotFound("Leave request not found")
    if req.status is not LeaveStatus.PENDING:
        raise Conflict("Only pending requests can be cancelled", code="invalid_status")
    req.status = LeaveStatus.CANCELLED
    req.decided_at = utcnow()
    await audit.record(db, actor, "cancel", "staff_leave_request", req.id, None)
    await db.commit()
    return (await _to_read(db, [req]))[0]


async def delete_request(db: AsyncSession, actor: CurrentUser, request_id: int) -> None:
    req = await _request_or_404(db, request_id)
    if req.status is LeaveStatus.APPROVED:
        raise Conflict("Approved leave cannot be deleted; reject it first", code="invalid_status")
    await audit.record(
        db,
        actor,
        "delete",
        "staff_leave_request",
        req.id,
        {
            "staff_id": req.staff_id,
            "status": req.status,
            "start_date": req.start_date,
            "end_date": req.end_date,
        },
    )
    await db.delete(req)
    await db.commit()


# --- Seed defaults ----------------------------------------------------------------------------

DEFAULT_LEAVE_TYPES: tuple[tuple[str, bool], ...] = (
    ("Casual Leave", True),
    ("Sick Leave", True),
    ("Leave Without Pay", False),
)


async def ensure_default_leave_types(db: AsyncSession) -> int:
    """Seed the usual leave types on a fresh install (only while the table is empty, so types
    the school deleted are not re-created). No commit. Returns the number created."""
    if (await db.execute(select(LeaveType.id).limit(1))).first() is not None:
        return 0
    for name, is_paid in DEFAULT_LEAVE_TYPES:
        db.add(LeaveType(name=name, is_paid=is_paid, is_active=True))
    await db.flush()
    return len(DEFAULT_LEAVE_TYPES)
