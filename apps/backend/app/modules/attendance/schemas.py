"""Request/response models for student attendance, leave, devices and reports."""

from __future__ import annotations

from datetime import date, datetime, time
from decimal import Decimal
from typing import Annotated

from pydantic import Field, field_validator, model_validator

from app.core.schemas import InputModel, ORMModel
from app.modules.attendance.models import (
    AttendanceSource,
    LeaveStatus,
    PunchDirection,
    PunchStatus,
)
from app.modules.settings.models import AttendanceMode

CODE_PATTERN = r"^[a-z][a-z0-9_]{1,31}$"
Weight = Annotated[Decimal, Field(gt=0, le=1, max_digits=3, decimal_places=2)]

# --- Settings ------------------------------------------------------------------------------


class AttendanceSettingsRead(ORMModel):
    attendance_mode: AttendanceMode
    # Marking is allowed for dates in [today - edit_window_days, today]; None = unlimited.
    edit_window_days: int | None
    # 0 = Monday ... 6 = Sunday (Python weekday numbers).
    weekly_off_days: list[int]
    auto_absent_enabled: bool


class AttendanceSettingsUpdate(InputModel):
    edit_window_days: int | None = Field(default=None, ge=0, le=366)
    weekly_off_days: list[int] | None = Field(default=None, max_length=7)
    auto_absent_enabled: bool | None = None

    @field_validator("weekly_off_days")
    @classmethod
    def _weekdays(cls, value: list[int] | None) -> list[int] | None:
        if value is None:
            return None
        if any(d < 0 or d > 6 for d in value):
            raise ValueError("weekday numbers must be 0 (Monday) .. 6 (Sunday)")
        return sorted(set(value))


class ClassSectionSettingRead(ORMModel):
    class_section_id: int
    class_section_label: str
    cutoff_time: time | None
    late_after: time | None


class ClassSectionSettingUpdate(InputModel):
    cutoff_time: time | None = None
    late_after: time | None = None


class ClassSectionOption(ORMModel):
    id: int
    label: str


# --- Types and holidays --------------------------------------------------------------------


class AttendanceTypeRead(ORMModel):
    id: int
    code: str
    name: str
    short_code: str
    counts_as_present: bool
    present_weight: Decimal
    is_holiday: bool
    is_system: bool
    is_active: bool
    sort_order: int


class AttendanceTypeCreate(InputModel):
    code: str = Field(pattern=CODE_PATTERN)
    name: str = Field(min_length=1, max_length=100)
    short_code: str = Field(min_length=1, max_length=4)
    counts_as_present: bool = False
    present_weight: Weight = Decimal("1.00")
    is_holiday: bool = False
    is_active: bool = True
    sort_order: int = Field(default=0, ge=0, le=1000)

    @model_validator(mode="after")
    def _holiday_is_not_present(self) -> AttendanceTypeCreate:
        if self.is_holiday and self.counts_as_present:
            raise ValueError("a holiday type cannot count as present")
        return self


class AttendanceTypeUpdate(InputModel):
    name: str | None = Field(default=None, min_length=1, max_length=100)
    short_code: str | None = Field(default=None, min_length=1, max_length=4)
    counts_as_present: bool | None = None
    present_weight: Weight | None = None
    is_holiday: bool | None = None
    is_active: bool | None = None
    sort_order: int | None = Field(default=None, ge=0, le=1000)


class HolidayRead(ORMModel):
    id: int
    date: date
    name: str
    class_section_id: int | None
    class_section_label: str | None = None


class HolidayCreate(InputModel):
    date: date
    name: str = Field(min_length=1, max_length=150)
    class_section_id: int | None = Field(default=None, ge=1)


# --- Attendance sheet ----------------------------------------------------------------------


class SheetRow(ORMModel):
    enrollment_id: int
    student_id: int
    admission_no: str
    full_name: str
    roll_no: str | None
    attendance_id: int | None
    attendance_type_id: int | None
    remark: str | None
    in_time: time | None
    out_time: time | None
    source: AttendanceSource | None
    on_leave: bool
    leave_request_id: int | None


class SheetRead(ORMModel):
    class_section_id: int
    class_section_label: str
    date: date
    period_id: int | None
    subject_id: int | None
    period_label: str | None
    attendance_mode: AttendanceMode
    is_holiday: bool
    holiday_name: str | None
    is_weekly_off: bool
    can_mark: bool
    # future_date | holiday | weekly_off | edit_window_closed | outside_academic_year
    lock_reason: str | None
    rows: list[SheetRow]


class SheetRecordIn(InputModel):
    enrollment_id: int = Field(ge=1)
    attendance_type_id: int = Field(ge=1)
    remark: str | None = Field(default=None, max_length=255)
    in_time: time | None = None
    out_time: time | None = None


class SheetSave(InputModel):
    class_section_id: int = Field(ge=1)
    date: date
    # Period attendance (settings.attendance_mode == "period"): the academics timetable
    # period id; must be omitted for daily attendance.
    period_id: int | None = Field(default=None, ge=1)
    subject_id: int | None = Field(default=None, ge=1)
    period_label: str | None = Field(default=None, max_length=50)
    # "Mark all": applied to every listed student without an explicit record.
    mark_all_type_id: int | None = Field(default=None, ge=1)
    records: list[SheetRecordIn] = Field(default_factory=list, max_length=1000)

    @model_validator(mode="after")
    def _unique_rows(self) -> SheetSave:
        ids = [r.enrollment_id for r in self.records]
        if len(ids) != len(set(ids)):
            raise ValueError("each enrollment may appear only once")
        if not self.records and self.mark_all_type_id is None:
            raise ValueError("records or mark_all_type_id is required")
        return self


class SheetSaveResult(ORMModel):
    created: int
    updated: int
    unchanged: int
    sheet: SheetRead


# --- Leave ---------------------------------------------------------------------------------


class LeaveRead(ORMModel):
    id: int
    enrollment_id: int
    student_id: int
    student_name: str
    admission_no: str
    class_section_id: int
    class_section_label: str
    from_date: date
    to_date: date
    days: int
    reason: str
    document_file_id: int | None
    status: LeaveStatus
    applied_by_user_id: int | None
    reviewed_by_user_id: int | None
    reviewed_at: datetime | None
    review_note: str | None
    created_at: datetime


class LeaveCreate(InputModel):
    enrollment_id: int = Field(ge=1)
    from_date: date
    to_date: date
    reason: str = Field(min_length=1, max_length=2000)
    document_file_id: int | None = Field(default=None, ge=1)


class PortalLeaveCreate(InputModel):
    from_date: date
    to_date: date
    reason: str = Field(min_length=1, max_length=2000)
    document_file_id: int | None = Field(default=None, ge=1)


class LeaveUpdate(InputModel):
    from_date: date | None = None
    to_date: date | None = None
    reason: str | None = Field(default=None, min_length=1, max_length=2000)


class LeaveReview(InputModel):
    note: str | None = Field(default=None, max_length=1000)


# --- Devices and punches -------------------------------------------------------------------


class DeviceRead(ORMModel):
    id: int
    name: str
    serial_number: str
    location: str | None
    is_active: bool
    last_seen_at: datetime | None
    created_at: datetime


class DeviceWithSecret(DeviceRead):
    # Shown once (create / rotate). Sign requests with it; it is not stored.
    secret: str


class DeviceCreate(InputModel):
    name: str = Field(min_length=1, max_length=100)
    serial_number: str = Field(min_length=1, max_length=100, pattern=r"^[A-Za-z0-9._:-]+$")
    location: str | None = Field(default=None, max_length=150)
    is_active: bool = True


class DeviceUpdate(InputModel):
    name: str | None = Field(default=None, min_length=1, max_length=100)
    location: str | None = Field(default=None, max_length=150)
    is_active: bool | None = None


class PunchIn(InputModel):
    punch_id: str = Field(min_length=1, max_length=100)
    # The student's admission number (as enrolled on the device).
    user_code: str = Field(min_length=1, max_length=100)
    # ISO 8601; a naive value is interpreted in the school's timezone.
    punched_at: datetime
    direction: PunchDirection = PunchDirection.UNKNOWN


class PunchBatch(InputModel):
    punches: list[PunchIn] = Field(min_length=1, max_length=500)


class PunchResult(ORMModel):
    punch_id: str
    status: PunchStatus
    duplicate: bool


class PunchBatchResult(ORMModel):
    results: list[PunchResult]


class PunchLogRead(ORMModel):
    id: int
    device_id: int
    device_name: str
    punch_id: str
    user_code: str
    punched_at: datetime
    direction: PunchDirection
    status: PunchStatus
    enrollment_id: int | None
    attendance_id: int | None
    created_at: datetime


# --- Reports -------------------------------------------------------------------------------


class TypeBrief(ORMModel):
    id: int
    code: str
    name: str
    short_code: str


class DayInfo(ORMModel):
    date: date
    is_holiday: bool
    is_weekly_off: bool
    holiday_name: str | None


class RegisterRow(ORMModel):
    enrollment_id: int
    student_id: int
    admission_no: str
    full_name: str
    roll_no: str | None
    # Aligned with MonthlyRegister.days: the type short code, or None when not marked.
    marks: list[str | None]
    counts: dict[str, int]
    working_days: int
    present_days: Decimal
    percentage: Decimal | None


class MonthlyRegister(ORMModel):
    class_section_id: int
    class_section_label: str
    year: int
    month: int
    days: list[DayInfo]
    types: list[TypeBrief]
    rows: list[RegisterRow]


class SummaryRow(ORMModel):
    enrollment_id: int
    student_id: int
    admission_no: str
    full_name: str
    roll_no: str | None
    counts: dict[str, int]
    working_days: int
    present_days: Decimal
    percentage: Decimal | None


class StudentSummaryReport(ORMModel):
    class_section_id: int
    class_section_label: str
    date_from: date
    date_to: date
    types: list[TypeBrief]
    rows: list[SummaryRow]


class DailySummaryRow(ORMModel):
    class_section_id: int
    class_section_label: str
    enrolled: int
    marked: int
    not_marked: int
    present: int
    absent: int
    counts: dict[str, int]
    percentage: Decimal | None


class DailySummaryReport(ORMModel):
    date: date
    types: list[TypeBrief]
    rows: list[DailySummaryRow]
    total_enrolled: int
    total_present: int
    total_absent: int
    percentage: Decimal | None


class PeriodSummaryRow(ORMModel):
    enrollment_id: int
    student_id: int
    admission_no: str
    full_name: str
    roll_no: str | None
    subject_id: int | None
    subject_name: str | None
    counts: dict[str, int]
    working_periods: int
    present_periods: Decimal
    percentage: Decimal | None


class PeriodSummaryReport(ORMModel):
    class_section_id: int
    class_section_label: str
    date_from: date
    date_to: date
    types: list[TypeBrief]
    rows: list[PeriodSummaryRow]


class PortalAttendanceMonth(ORMModel):
    student_id: int
    year: int
    month: int
    days: list[DayInfo]
    marks: list[str | None]
    types: list[TypeBrief]
    counts: dict[str, int]
    working_days: int
    present_days: Decimal
    percentage: Decimal | None
