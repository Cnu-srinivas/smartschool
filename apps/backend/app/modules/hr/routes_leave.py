"""Staff attendance and leave endpoints."""

from __future__ import annotations

from datetime import date
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Query
from fastapi.responses import Response

from app.core.deps import (
    AcademicYearDep,
    CurrentUser,
    DbSession,
    require_any_permission,
    require_permission,
)
from app.core.pagination import Page, PageParams, page_params
from app.modules.hr import attendance_service, leave_service
from app.modules.hr.common import require_own_staff_id
from app.modules.hr.models import LeaveStatus
from app.modules.hr.routes_staff import csv_response
from app.modules.hr.schemas import (
    AllocationRead,
    AllocationsSet,
    AttendanceGrid,
    AttendanceReport,
    AttendanceSave,
    AttendanceSaveResult,
    AttendanceTypeCreate,
    AttendanceTypeRead,
    AttendanceTypeUpdate,
    LeaveBalances,
    LeaveDecision,
    LeaveRequestCreate,
    LeaveRequestRead,
    LeaveTypeCreate,
    LeaveTypeRead,
    LeaveTypeUpdate,
    MyLeaveRequestCreate,
    WorkingDays,
)
from app.workers.queue import JobQueue, get_queue

router = APIRouter(tags=["hr"])
Params = Annotated[PageParams, Depends(page_params)]
Queue = Annotated[JobQueue, Depends(get_queue)]


AttView = Annotated[CurrentUser, Depends(require_permission("staff_attendance", "view"))]
AttAdd = Annotated[CurrentUser, Depends(require_permission("staff_attendance", "add"))]
AttEdit = Annotated[CurrentUser, Depends(require_permission("staff_attendance", "edit"))]
TypeView = Annotated[CurrentUser, Depends(require_permission("leave_type", "view"))]
TypeAdd = Annotated[CurrentUser, Depends(require_permission("leave_type", "add"))]
TypeEdit = Annotated[CurrentUser, Depends(require_permission("leave_type", "edit"))]
TypeDelete = Annotated[CurrentUser, Depends(require_permission("leave_type", "delete"))]
LeaveTypeView = Annotated[
    CurrentUser,
    Depends(
        require_any_permission(
            "leave_type:view", "staff_leave_request:view", "staff_leave_approval:view"
        )
    ),
]
ApprovalView = Annotated[CurrentUser, Depends(require_permission("staff_leave_approval", "view"))]
ApprovalEdit = Annotated[CurrentUser, Depends(require_permission("staff_leave_approval", "edit"))]
ApprovalDelete = Annotated[
    CurrentUser, Depends(require_permission("staff_leave_approval", "delete"))
]
MyView = Annotated[CurrentUser, Depends(require_permission("staff_leave_request", "view"))]
MyAdd = Annotated[CurrentUser, Depends(require_permission("staff_leave_request", "add"))]

# --- Staff attendance -------------------------------------------------------------------------


@router.get(
    "/staff-attendance-types",
    response_model=list[AttendanceTypeRead],
    summary="Staff attendance types",
)
async def list_attendance_types(
    db: DbSession,
    _: Annotated[
        CurrentUser,
        Depends(require_any_permission("staff_attendance:view", "staff_attendance_report:view")),
    ],
) -> list[AttendanceTypeRead]:
    return await attendance_service.list_types(db)


@router.post(
    "/staff-attendance-types",
    response_model=AttendanceTypeRead,
    status_code=201,
    summary="Add an attendance type",
)
async def create_attendance_type(
    db: DbSession, actor: AttEdit, body: AttendanceTypeCreate
) -> AttendanceTypeRead:
    return await attendance_service.create_type(db, actor, body)


@router.patch(
    "/staff-attendance-types/{type_id}",
    response_model=AttendanceTypeRead,
    summary="Edit or deactivate an attendance type",
)
async def update_attendance_type(
    db: DbSession, actor: AttEdit, type_id: int, body: AttendanceTypeUpdate
) -> AttendanceTypeRead:
    return await attendance_service.update_type(db, actor, type_id, body)


@router.get(
    "/staff-attendance",
    response_model=AttendanceGrid,
    summary="Attendance grid for a day (filter by department/role)",
)
async def attendance_grid(
    db: DbSession,
    _: AttView,
    day: Annotated[date, Query(alias="date")],
    department_id: int | None = None,
    role_id: int | None = None,
) -> AttendanceGrid:
    return await attendance_service.grid(db, day, department_id, role_id)


@router.put(
    "/staff-attendance",
    response_model=AttendanceSaveResult,
    summary="Save attendance for a day (upsert per staff and date)",
)
async def save_attendance(
    db: DbSession, actor: AttAdd, body: AttendanceSave
) -> AttendanceSaveResult:
    return await attendance_service.save(db, actor, body)


@router.get(
    "/staff-attendance/report",
    response_model=AttendanceReport,
    summary="Monthly staff attendance register (?format=csv)",
    responses={200: {"content": {"text/csv": {}}}},
)
async def attendance_report(
    db: DbSession,
    _: Annotated[CurrentUser, Depends(require_permission("staff_attendance_report", "view"))],
    year: Annotated[int, Query(ge=2000, le=2100)],
    month: Annotated[int, Query(ge=1, le=12)],
    department_id: int | None = None,
    role_id: int | None = None,
    staff_id: int | None = None,
    format: Literal["json", "csv"] = "json",
) -> AttendanceReport | Response:
    report = await attendance_service.monthly_report(
        db, year, month, department_id, role_id, staff_id=staff_id
    )
    if format == "csv":
        return csv_response(
            attendance_service.report_csv(report), f"staff-attendance-{year}-{month:02d}.csv"
        )
    return report


# --- Leave types ------------------------------------------------------------------------------


@router.get("/leave-types", response_model=list[LeaveTypeRead], summary="Staff leave types")
async def list_leave_types(
    db: DbSession, _: LeaveTypeView, active_only: bool = False
) -> list[LeaveTypeRead]:
    return await leave_service.list_types(db, active_only)


@router.post(
    "/leave-types", response_model=LeaveTypeRead, status_code=201, summary="Add a leave type"
)
async def create_leave_type(db: DbSession, actor: TypeAdd, body: LeaveTypeCreate) -> LeaveTypeRead:
    return await leave_service.create_type(db, actor, body)


@router.patch("/leave-types/{type_id}", response_model=LeaveTypeRead, summary="Edit a leave type")
async def update_leave_type(
    db: DbSession, actor: TypeEdit, type_id: int, body: LeaveTypeUpdate
) -> LeaveTypeRead:
    return await leave_service.update_type(db, actor, type_id, body)


@router.delete("/leave-types/{type_id}", status_code=204, summary="Delete an unused leave type")
async def delete_leave_type(db: DbSession, actor: TypeDelete, type_id: int) -> None:
    await leave_service.delete_type(db, actor, type_id)


# --- Allocations ------------------------------------------------------------------------------


@router.get(
    "/leave-allocations",
    response_model=list[AllocationRead],
    summary="Leave allocations of a staff member or role for the academic year",
)
async def list_allocations(
    db: DbSession,
    _: TypeView,
    year: AcademicYearDep,
    staff_id: int | None = None,
    role_id: int | None = None,
) -> list[AllocationRead]:
    return await leave_service.list_allocations(db, year, staff_id, role_id)


@router.put(
    "/leave-allocations",
    response_model=list[AllocationRead],
    summary="Replace the allocations of a staff member or role for the academic year",
)
async def set_allocations(
    db: DbSession, actor: TypeEdit, year: AcademicYearDep, body: AllocationsSet
) -> list[AllocationRead]:
    return await leave_service.set_allocations(db, actor, year, body)


# --- Balances / working days ------------------------------------------------------------------


@router.get(
    "/leave-balances/mine",
    response_model=LeaveBalances,
    summary="My leave balances for the academic year",
)
async def my_balances(db: DbSession, actor: MyView, year: AcademicYearDep) -> LeaveBalances:
    return await leave_service.balances(db, require_own_staff_id(actor), year)


@router.get(
    "/leave-balances", response_model=LeaveBalances, summary="Leave balances of a staff member"
)
async def balances(
    db: DbSession, _: ApprovalView, year: AcademicYearDep, staff_id: int
) -> LeaveBalances:
    return await leave_service.balances(db, staff_id, year)


@router.get(
    "/leave-requests/working-days",
    response_model=WorkingDays,
    summary="Working days between two dates (weekends excluded)",
)
async def working_days(
    db: DbSession,
    _: Annotated[
        CurrentUser,
        Depends(require_any_permission("staff_leave_request:view", "staff_leave_approval:view")),
    ],
    start_date: date,
    end_date: date,
) -> WorkingDays:
    return await leave_service.compute_days(db, start_date, end_date)


# --- My requests (self-service) ---------------------------------------------------------------


@router.get(
    "/leave-requests/mine", response_model=Page[LeaveRequestRead], summary="My leave requests"
)
async def my_requests(
    db: DbSession, actor: MyView, params: Params, status: LeaveStatus | None = None
) -> Page[LeaveRequestRead]:
    return await leave_service.list_requests(
        db, params, staff_id=require_own_staff_id(actor), status=status
    )


@router.post(
    "/leave-requests/mine",
    response_model=LeaveRequestRead,
    status_code=201,
    summary="Apply for leave",
)
async def apply_leave(
    db: DbSession, actor: MyAdd, queue: Queue, year: AcademicYearDep, body: MyLeaveRequestCreate
) -> LeaveRequestRead:
    return await leave_service.create_request(
        db, actor, queue, require_own_staff_id(actor), year, body
    )


@router.post(
    "/leave-requests/mine/{request_id}/cancel",
    response_model=LeaveRequestRead,
    summary="Cancel my pending request",
)
async def cancel_my_request(db: DbSession, actor: MyAdd, request_id: int) -> LeaveRequestRead:
    return await leave_service.cancel_mine(db, actor, require_own_staff_id(actor), request_id)


# --- Approvals --------------------------------------------------------------------------------


@router.get(
    "/leave-requests",
    response_model=Page[LeaveRequestRead],
    summary="All staff leave requests (approval queue)",
)
async def list_requests(
    db: DbSession,
    _: ApprovalView,
    params: Params,
    staff_id: int | None = None,
    status: LeaveStatus | None = None,
    leave_type_id: int | None = None,
    academic_year_id: int | None = None,
    date_from: date | None = None,
    date_to: date | None = None,
) -> Page[LeaveRequestRead]:
    return await leave_service.list_requests(
        db, params, staff_id=staff_id, status=status, leave_type_id=leave_type_id,
        academic_year_id=academic_year_id, date_from=date_from, date_to=date_to,
    )  # fmt: skip


@router.post(
    "/leave-requests",
    response_model=LeaveRequestRead,
    status_code=201,
    summary="Add a leave request on behalf of a staff member (pending)",
)
async def create_request(
    db: DbSession,
    actor: ApprovalEdit,
    queue: Queue,
    year: AcademicYearDep,
    body: LeaveRequestCreate,
) -> LeaveRequestRead:
    data = MyLeaveRequestCreate(**body.model_dump(exclude={"staff_id"}))
    return await leave_service.create_request(db, actor, queue, body.staff_id, year, data)


@router.get(
    "/leave-requests/{request_id}", response_model=LeaveRequestRead, summary="One leave request"
)
async def get_request(db: DbSession, _: ApprovalView, request_id: int) -> LeaveRequestRead:
    return await leave_service.get_request(db, request_id)


@router.post(
    "/leave-requests/{request_id}/approve",
    response_model=LeaveRequestRead,
    summary="Approve (balance checked now)",
)
async def approve_request(
    db: DbSession, actor: ApprovalEdit, queue: Queue, request_id: int, body: LeaveDecision
) -> LeaveRequestRead:
    return await leave_service.approve(db, actor, queue, request_id, body)


@router.post(
    "/leave-requests/{request_id}/reject",
    response_model=LeaveRequestRead,
    summary="Reject (or revoke an approval)",
)
async def reject_request(
    db: DbSession, actor: ApprovalEdit, queue: Queue, request_id: int, body: LeaveDecision
) -> LeaveRequestRead:
    return await leave_service.reject(db, actor, queue, request_id, body)


@router.delete(
    "/leave-requests/{request_id}", status_code=204, summary="Delete a non-approved request"
)
async def delete_request(db: DbSession, actor: ApprovalDelete, request_id: int) -> None:
    await leave_service.delete_request(db, actor, request_id)
