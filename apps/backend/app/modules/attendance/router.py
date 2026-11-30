"""Student attendance API (staff, device and portal endpoints)."""

from __future__ import annotations

from datetime import date, datetime
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Header, Query, Request, status
from fastapi.responses import Response

from app.core.deps import (
    AcademicYearDep,
    CurrentUser,
    DbSession,
    require_any_permission,
    require_permission,
    require_portal_user,
)
from app.core.pagination import Page, PageParams, page_params
from app.modules.attendance import device_service, leave_service, reports, service
from app.modules.attendance.models import LeaveStatus, PunchStatus
from app.modules.attendance.schemas import (
    AttendanceSettingsRead,
    AttendanceSettingsUpdate,
    AttendanceTypeCreate,
    AttendanceTypeRead,
    AttendanceTypeUpdate,
    ClassSectionOption,
    ClassSectionSettingRead,
    ClassSectionSettingUpdate,
    DailySummaryReport,
    DeviceCreate,
    DeviceRead,
    DeviceUpdate,
    DeviceWithSecret,
    HolidayCreate,
    HolidayRead,
    LeaveCreate,
    LeaveRead,
    LeaveReview,
    LeaveUpdate,
    MonthlyRegister,
    PeriodSummaryReport,
    PortalAttendanceMonth,
    PortalLeaveCreate,
    PunchBatchResult,
    PunchLogRead,
    SheetRead,
    SheetSave,
    SheetSaveResult,
    StudentSummaryReport,
)
from app.workers.queue import JobQueue, get_queue

router = APIRouter(tags=["attendance"])

ANY_ATTENDANCE = (
    "student_attendance:view",
    "attendance_by_date:view",
    "student_leave:view",
    "attendance_report:view",
    "student_attendance_type_report:view",
    "student_period_attendance_report:view",
    "daily_attendance_report:view",
)
CanAny = Annotated[CurrentUser, Depends(require_any_permission(*ANY_ATTENDANCE))]
CanView = Annotated[CurrentUser, Depends(require_permission("student_attendance", "view"))]
CanEdit = Annotated[CurrentUser, Depends(require_permission("student_attendance", "edit"))]
CanMark = Annotated[
    CurrentUser,
    Depends(require_any_permission("student_attendance:add", "student_attendance:edit")),
]
CanByDate = Annotated[CurrentUser, Depends(require_permission("attendance_by_date", "view"))]
CanRegister = Annotated[CurrentUser, Depends(require_permission("attendance_report", "view"))]
CanTypeReport = Annotated[
    CurrentUser, Depends(require_permission("student_attendance_type_report", "view"))
]
CanDailyReport = Annotated[
    CurrentUser, Depends(require_permission("daily_attendance_report", "view"))
]
CanPeriodReport = Annotated[
    CurrentUser, Depends(require_permission("student_period_attendance_report", "view"))
]
CanBiometricLog = Annotated[
    CurrentUser, Depends(require_permission("biometric_attendance_log", "view"))
]
CanListDevices = Annotated[
    CurrentUser,
    Depends(require_any_permission("student_attendance:edit", "biometric_attendance_log:view")),
]
LeaveView = Annotated[CurrentUser, Depends(require_permission("student_leave", "view"))]
LeaveAdd = Annotated[CurrentUser, Depends(require_permission("student_leave", "add"))]
LeaveEdit = Annotated[CurrentUser, Depends(require_permission("student_leave", "edit"))]
LeaveDelete = Annotated[CurrentUser, Depends(require_permission("student_leave", "delete"))]
Portal = Annotated[CurrentUser, Depends(require_portal_user())]
QueueDep = Annotated[JobQueue, Depends(get_queue)]
Params = Annotated[PageParams, Depends(page_params)]
Format = Annotated[Literal["json", "csv"], Query(description="json (default) or csv")]


def csv_response(content: str, filename: str) -> Response:
    return Response(
        content=content.encode("utf-8-sig"),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


# --- Settings / lookups --------------------------------------------------------------------


@router.get(
    "/attendance/settings", response_model=AttendanceSettingsRead, summary="Attendance settings"
)
async def get_settings(db: DbSession, _: CanAny) -> AttendanceSettingsRead:
    return await service.read_settings(db)


@router.patch(
    "/attendance/settings",
    response_model=AttendanceSettingsRead,
    summary="Update attendance settings (edit window, weekly off days, auto-absent switch)",
)
async def update_settings(
    db: DbSession, actor: CanEdit, body: AttendanceSettingsUpdate
) -> AttendanceSettingsRead:
    return await service.update_settings(db, actor, body)


@router.get(
    "/attendance/class-sections",
    response_model=list[ClassSectionOption],
    summary="Active class-sections (picker for attendance screens)",
)
async def class_sections(db: DbSession, _: CanAny) -> list[ClassSectionOption]:
    return await service.list_class_sections(db)


@router.get(
    "/attendance/class-sections/{class_section_id}/students",
    response_model=list[ClassSectionOption],
    summary="Active students of a class-section (id = enrollment id)",
)
async def class_section_students(
    db: DbSession, _: CanAny, year: AcademicYearDep, class_section_id: int
) -> list[ClassSectionOption]:
    return await service.roster_options(db, year, class_section_id)


@router.get(
    "/attendance/subjects",
    response_model=list[ClassSectionOption],
    summary="Active subjects (picker for period attendance)",
)
async def subjects(db: DbSession, _: CanAny) -> list[ClassSectionOption]:
    return await service.list_subjects(db)


@router.get(
    "/attendance/class-section-settings",
    response_model=list[ClassSectionSettingRead],
    summary="Per class-section auto-absent cut-off and late-after times",
)
async def section_settings(db: DbSession, _: CanView) -> list[ClassSectionSettingRead]:
    return await service.list_section_settings(db)


@router.put(
    "/attendance/class-section-settings/{class_section_id}",
    response_model=ClassSectionSettingRead,
    summary="Set a class-section's cut-off / late-after times",
)
async def update_section_setting(
    db: DbSession, actor: CanEdit, class_section_id: int, body: ClassSectionSettingUpdate
) -> ClassSectionSettingRead:
    return await service.update_section_setting(db, actor, class_section_id, body)


# --- Types ---------------------------------------------------------------------------------


@router.get(
    "/attendance/types", response_model=list[AttendanceTypeRead], summary="Attendance types"
)
async def list_types(
    db: DbSession, _: CanAny, active_only: Annotated[bool, Query()] = False
) -> list[AttendanceTypeRead]:
    return await service.list_types(db, active_only=active_only)


@router.post(
    "/attendance/types",
    response_model=AttendanceTypeRead,
    status_code=status.HTTP_201_CREATED,
    summary="Create an attendance type",
)
async def create_type(
    db: DbSession, actor: CanEdit, body: AttendanceTypeCreate
) -> AttendanceTypeRead:
    return await service.create_type(db, actor, body)


@router.patch(
    "/attendance/types/{type_id}",
    response_model=AttendanceTypeRead,
    summary="Update an attendance type",
)
async def update_type(
    db: DbSession, actor: CanEdit, type_id: int, body: AttendanceTypeUpdate
) -> AttendanceTypeRead:
    return await service.update_type(db, actor, type_id, body)


@router.delete(
    "/attendance/types/{type_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Delete an unused attendance type",
)
async def delete_type(db: DbSession, actor: CanEdit, type_id: int) -> None:
    await service.delete_type(db, actor, type_id)


# --- Holidays ------------------------------------------------------------------------------


@router.get(
    "/attendance/holidays", response_model=Page[HolidayRead], summary="List attendance holidays"
)
async def list_holidays(
    db: DbSession,
    _: CanView,
    params: Params,
    date_from: Annotated[date | None, Query()] = None,
    date_to: Annotated[date | None, Query()] = None,
    class_section_id: Annotated[int | None, Query(ge=1)] = None,
) -> Page[HolidayRead]:
    return await service.list_holidays(db, params, date_from, date_to, class_section_id)


@router.post(
    "/attendance/holidays",
    response_model=HolidayRead,
    status_code=status.HTTP_201_CREATED,
    summary="Add a holiday (school-wide or for one class-section)",
)
async def create_holiday(db: DbSession, actor: CanEdit, body: HolidayCreate) -> HolidayRead:
    return await service.create_holiday(db, actor, body)


@router.delete(
    "/attendance/holidays/{holiday_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Delete a holiday",
)
async def delete_holiday(db: DbSession, actor: CanEdit, holiday_id: int) -> None:
    await service.delete_holiday(db, actor, holiday_id)


# --- Sheet ---------------------------------------------------------------------------------


@router.get(
    "/attendance/sheet",
    response_model=SheetRead,
    summary="Attendance sheet of a class-section for a date (and period)",
)
async def read_sheet(
    db: DbSession,
    actor: CanView,
    year: AcademicYearDep,
    class_section_id: Annotated[int, Query(ge=1)],
    date: Annotated[date, Query()],
    period_id: Annotated[int | None, Query(ge=1)] = None,
) -> SheetRead:
    return await service.read_sheet(db, actor, year, class_section_id, date, period_id)


@router.put(
    "/attendance/sheet",
    response_model=SheetSaveResult,
    summary="Save (upsert) attendance for a class-section and date; idempotent",
)
async def save_sheet(
    db: DbSession, actor: CanMark, year: AcademicYearDep, queue: QueueDep, body: SheetSave
) -> SheetSaveResult:
    return await service.save_sheet(db, actor, year, body, queue)


@router.get(
    "/attendance/by-date",
    response_model=SheetRead,
    summary="Attendance recorded for a class-section on a date (read-only)",
)
async def by_date(
    db: DbSession,
    actor: CanByDate,
    year: AcademicYearDep,
    class_section_id: Annotated[int, Query(ge=1)],
    date: Annotated[date, Query()],
    period_id: Annotated[int | None, Query(ge=1)] = None,
    format: Format = "json",
) -> SheetRead | Response:
    sheet = await service.read_sheet(
        db, actor, year, class_section_id, date, period_id, enforce_mode=False
    )
    if format == "csv":
        types = await service.types_by_id(db)
        rows = [
            [
                r.admission_no,
                r.roll_no,
                r.full_name,
                types[r.attendance_type_id].name if r.attendance_type_id else "",
                r.remark,
                r.in_time,
                r.out_time,
            ]
            for r in sheet.rows
        ]
        return csv_response(reports.sheet_csv(rows), f"attendance-{date.isoformat()}.csv")
    return sheet


# --- Reports -------------------------------------------------------------------------------


@router.get(
    "/attendance/reports/monthly-register",
    response_model=MonthlyRegister,
    summary="Class-section monthly attendance register",
)
async def monthly_register(
    db: DbSession,
    _: CanRegister,
    year: AcademicYearDep,
    class_section_id: Annotated[int, Query(ge=1)],
    year_number: Annotated[int, Query(alias="year", ge=2000, le=2100)],
    month: Annotated[int, Query(ge=1, le=12)],
    format: Format = "json",
) -> MonthlyRegister | Response:
    report = await reports.monthly_register(db, year, class_section_id, year_number, month)
    if format == "csv":
        return csv_response(
            reports.register_csv(report), f"attendance-register-{year_number}-{month:02d}.csv"
        )
    return report


@router.get(
    "/attendance/reports/student-summary",
    response_model=StudentSummaryReport,
    summary="Per-student attendance counts and percentage over a date range",
)
async def student_summary(
    db: DbSession,
    _: CanTypeReport,
    year: AcademicYearDep,
    class_section_id: Annotated[int, Query(ge=1)],
    date_from: Annotated[date, Query()],
    date_to: Annotated[date, Query()],
    attendance_type_id: Annotated[int | None, Query(ge=1)] = None,
    format: Format = "json",
) -> StudentSummaryReport | Response:
    report = await reports.student_summary(
        db, year, class_section_id, date_from, date_to, attendance_type_id
    )
    if format == "csv":
        return csv_response(reports.summary_csv(report), "attendance-summary.csv")
    return report


@router.get(
    "/attendance/reports/daily-summary",
    response_model=DailySummaryReport,
    summary="Daily attendance summary by class-section",
)
async def daily_summary(
    db: DbSession,
    _: CanDailyReport,
    year: AcademicYearDep,
    date: Annotated[date, Query()],
    format: Format = "json",
) -> DailySummaryReport | Response:
    report = await reports.daily_summary(db, year, date)
    if format == "csv":
        return csv_response(reports.daily_csv(report), f"daily-attendance-{date.isoformat()}.csv")
    return report


@router.get(
    "/attendance/reports/period-summary",
    response_model=PeriodSummaryReport,
    summary="Period (subject-wise) attendance summary",
)
async def period_summary(
    db: DbSession,
    _: CanPeriodReport,
    year: AcademicYearDep,
    class_section_id: Annotated[int, Query(ge=1)],
    date_from: Annotated[date, Query()],
    date_to: Annotated[date, Query()],
    subject_id: Annotated[int | None, Query(ge=1)] = None,
    format: Format = "json",
) -> PeriodSummaryReport | Response:
    report = await reports.period_summary(
        db, year, class_section_id, date_from, date_to, subject_id
    )
    if format == "csv":
        return csv_response(reports.period_csv(report), "period-attendance.csv")
    return report


# --- Leave ---------------------------------------------------------------------------------


@router.get(
    "/attendance/leave-requests", response_model=Page[LeaveRead], summary="Student leave requests"
)
async def list_leaves(
    db: DbSession,
    _: LeaveView,
    year: AcademicYearDep,
    params: Params,
    status_filter: Annotated[LeaveStatus | None, Query(alias="status")] = None,
    class_section_id: Annotated[int | None, Query(ge=1)] = None,
) -> Page[LeaveRead]:
    return await leave_service.list_leaves(
        db, params, status=status_filter, class_section_id=class_section_id, year=year
    )


@router.get(
    "/attendance/leave-requests/{leave_id}", response_model=LeaveRead, summary="Leave request"
)
async def get_leave(db: DbSession, _: LeaveView, leave_id: int) -> LeaveRead:
    return await leave_service.read_leave(db, leave_id)


@router.post(
    "/attendance/leave-requests",
    response_model=LeaveRead,
    status_code=status.HTTP_201_CREATED,
    summary="Add a leave request on behalf of a student",
)
async def create_leave(db: DbSession, actor: LeaveAdd, body: LeaveCreate) -> LeaveRead:
    return await leave_service.create_leave(db, actor, body)


@router.patch(
    "/attendance/leave-requests/{leave_id}",
    response_model=LeaveRead,
    summary="Edit a pending leave request",
)
async def update_leave(
    db: DbSession, actor: LeaveEdit, leave_id: int, body: LeaveUpdate
) -> LeaveRead:
    return await leave_service.update_leave(db, actor, leave_id, body)


@router.post(
    "/attendance/leave-requests/{leave_id}/approve",
    response_model=LeaveRead,
    summary="Approve a leave request (writes leave attendance records)",
)
async def approve_leave(
    db: DbSession, actor: LeaveEdit, queue: QueueDep, leave_id: int, body: LeaveReview
) -> LeaveRead:
    return await leave_service.approve_leave(db, actor, leave_id, body, queue)


@router.post(
    "/attendance/leave-requests/{leave_id}/reject",
    response_model=LeaveRead,
    summary="Reject (or revoke an approved) leave request",
)
async def reject_leave(
    db: DbSession, actor: LeaveEdit, queue: QueueDep, leave_id: int, body: LeaveReview
) -> LeaveRead:
    return await leave_service.reject_leave(db, actor, leave_id, body, queue)


@router.delete(
    "/attendance/leave-requests/{leave_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Delete a leave request",
)
async def delete_leave(db: DbSession, actor: LeaveDelete, leave_id: int) -> None:
    await leave_service.delete_leave(db, actor, leave_id)


# --- Devices -------------------------------------------------------------------------------


@router.post(
    "/attendance/devices/punches",
    response_model=PunchBatchResult,
    summary="Device punch ingestion (HMAC-signed; no user session)",
    description=(device_service.__doc__ or "").split("Outcome per punch")[0],
)
async def ingest_punches(
    request: Request,
    db: DbSession,
    x_device_serial: Annotated[str | None, Header()] = None,
    x_timestamp: Annotated[str | None, Header()] = None,
    x_signature: Annotated[str | None, Header()] = None,
) -> PunchBatchResult:
    body = await request.body()
    return await device_service.ingest(db, x_device_serial, x_timestamp, x_signature, body)


@router.get("/attendance/devices", response_model=Page[DeviceRead], summary="Biometric devices")
async def list_devices(db: DbSession, _: CanListDevices, params: Params) -> Page[DeviceRead]:
    return await device_service.list_devices(db, params)


@router.post(
    "/attendance/devices",
    response_model=DeviceWithSecret,
    status_code=status.HTTP_201_CREATED,
    summary="Register a device (the secret is returned once)",
)
async def create_device(db: DbSession, actor: CanEdit, body: DeviceCreate) -> DeviceWithSecret:
    return await device_service.create_device(db, actor, body)


@router.patch(
    "/attendance/devices/{device_id}", response_model=DeviceRead, summary="Update a device"
)
async def update_device(
    db: DbSession, actor: CanEdit, device_id: int, body: DeviceUpdate
) -> DeviceRead:
    return await device_service.update_device(db, actor, device_id, body)


@router.post(
    "/attendance/devices/{device_id}/rotate-secret",
    response_model=DeviceWithSecret,
    summary="Issue a new device secret (the old one stops working)",
)
async def rotate_secret(db: DbSession, actor: CanEdit, device_id: int) -> DeviceWithSecret:
    return await device_service.rotate_secret(db, actor, device_id)


@router.delete(
    "/attendance/devices/{device_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Remove a device",
)
async def delete_device(db: DbSession, actor: CanEdit, device_id: int) -> None:
    await device_service.delete_device(db, actor, device_id)


@router.get(
    "/attendance/biometric-log",
    response_model=Page[PunchLogRead],
    summary="Biometric punch log",
)
async def biometric_log(
    db: DbSession,
    _: CanBiometricLog,
    params: Params,
    device_id: Annotated[int | None, Query(ge=1)] = None,
    status_filter: Annotated[PunchStatus | None, Query(alias="status")] = None,
    date_from: Annotated[datetime | None, Query()] = None,
    date_to: Annotated[datetime | None, Query()] = None,
) -> Page[PunchLogRead]:
    return await device_service.list_punches(
        db, params, device_id, status_filter, date_from, date_to
    )


# --- Portal --------------------------------------------------------------------------------


@router.get(
    "/portal/students/{student_id}/attendance",
    response_model=PortalAttendanceMonth,
    tags=["portal"],
    summary="A student's attendance for a month (own / linked child only)",
)
async def portal_attendance(
    db: DbSession,
    current: Portal,
    year: AcademicYearDep,
    student_id: int,
    year_number: Annotated[int, Query(alias="year", ge=2000, le=2100)],
    month: Annotated[int, Query(ge=1, le=12)],
) -> PortalAttendanceMonth:
    return await reports.portal_month(db, current, student_id, year, year_number, month)


@router.get(
    "/portal/students/{student_id}/leave-requests",
    response_model=Page[LeaveRead],
    tags=["portal"],
    summary="A student's leave requests",
)
async def portal_leaves(
    db: DbSession, current: Portal, student_id: int, params: Params
) -> Page[LeaveRead]:
    return await leave_service.portal_list(db, current, student_id, params)


@router.post(
    "/portal/students/{student_id}/leave-requests",
    response_model=LeaveRead,
    status_code=status.HTTP_201_CREATED,
    tags=["portal"],
    summary="Apply for leave (student or parent)",
)
async def portal_apply_leave(
    db: DbSession,
    current: Portal,
    year: AcademicYearDep,
    student_id: int,
    body: PortalLeaveCreate,
) -> LeaveRead:
    return await leave_service.portal_create(db, current, student_id, year, body)


@router.post(
    "/portal/students/{student_id}/leave-requests/{leave_id}/cancel",
    response_model=LeaveRead,
    tags=["portal"],
    summary="Cancel a pending leave request",
)
async def portal_cancel_leave(
    db: DbSession, current: Portal, student_id: int, leave_id: int
) -> LeaveRead:
    return await leave_service.portal_cancel(db, current, student_id, leave_id)
