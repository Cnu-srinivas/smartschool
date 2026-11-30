"""Response models of the portal aggregation endpoints."""

from __future__ import annotations

from datetime import date, datetime, time
from decimal import Decimal

from pydantic import BaseModel


class PortalYear(BaseModel):
    id: int
    name: str


class PortalStudentBrief(BaseModel):
    id: int
    full_name: str
    admission_no: str
    class_section_label: str | None
    roll_no: str | None
    photo_url: str | None


# --- Dashboard ---------------------------------------------------------------------------------


class DashboardAttendance(BaseModel):
    """Year-to-date attendance (same percentage rule as the attendance reports)."""

    working_days: int
    present_days: Decimal
    percentage: Decimal | None
    today_status: str | None  # attendance type code marked today, if any


class DashboardFees(BaseModel):
    currency: str
    total_balance: Decimal
    total_accrued_fine: Decimal
    overdue_amount: Decimal
    next_due_date: date | None
    next_due_amount: Decimal | None


class DashboardExam(BaseModel):
    exam_id: int
    exam_name: str
    subject_name: str | None
    exam_date: date
    start_time: time | None
    room: str | None


class DashboardResult(BaseModel):
    exam_id: int
    exam_name: str
    percentage: Decimal | None
    grade: str | None
    status: str
    published_at: datetime | None


class DashboardNotice(BaseModel):
    id: int
    title: str
    publish_date: date
    is_read: bool | None


class PortalDashboard(BaseModel):
    """Child summary. A section is ``null`` when its module or portal feature is off."""

    student: PortalStudentBrief
    academic_year: PortalYear | None
    today: date
    attendance: DashboardAttendance | None
    fees: DashboardFees | None
    upcoming_exams: list[DashboardExam] | None
    latest_result: DashboardResult | None
    latest_notices: list[DashboardNotice] | None
    pending_leave_requests: int | None
    unread_notifications: int


# --- Profile -----------------------------------------------------------------------------------


class ProfileEnrollment(BaseModel):
    academic_year: PortalYear
    class_section_label: str
    roll_no: str | None
    status: str


class ProfileGuardian(BaseModel):
    father_name: str | None
    father_phone: str | None
    father_occupation: str | None
    mother_name: str | None
    mother_phone: str | None
    mother_occupation: str | None
    guardian_is: str
    guardian_name: str | None
    guardian_relation: str | None
    guardian_phone: str | None
    guardian_email: str | None
    guardian_address: str | None


class ProfileDocument(BaseModel):
    id: int
    title: str
    file_name: str
    content_type: str
    size_bytes: int
    created_at: datetime


class ProfileTimelineEntry(BaseModel):
    id: int
    title: str
    entry_date: date
    description: str | None
    has_file: bool


class PortalProfile(BaseModel):
    id: int
    admission_no: str
    admission_date: date | None
    full_name: str
    first_name: str
    middle_name: str | None
    last_name: str | None
    gender: str | None
    date_of_birth: date | None
    blood_group: str | None
    religion: str | None
    category_name: str | None
    house_name: str | None
    mobile_no: str | None
    email: str | None
    current_address: str | None
    permanent_address: str | None
    city: str | None
    state: str | None
    postal_code: str | None
    photo_url: str | None
    enrollment: ProfileEnrollment | None
    guardians: list[ProfileGuardian]
    documents: list[ProfileDocument]
    # None when the ``student_timeline`` portal feature is off.
    timeline: list[ProfileTimelineEntry] | None
    # Self-service edits are not supported yet (no admin setting for editable fields).
    can_edit: bool = False


# --- Timetable ---------------------------------------------------------------------------------


class PortalTimetableEntry(BaseModel):
    id: int
    day_of_week: int  # 0 = Monday ... 6 = Sunday
    start_time: time
    end_time: time
    subject_name: str
    subject_code: str | None
    teacher_name: str | None
    room: str | None


class PortalTimetable(BaseModel):
    academic_year_id: int
    class_section_label: str | None
    week_start_day: int
    entries: list[PortalTimetableEntry]


# --- Admit cards -------------------------------------------------------------------------------


class PortalAdmitCard(BaseModel):
    exam_id: int
    exam_name: str
    exam_group_name: str
    first_date: date | None
    last_date: date | None
    papers: int


# --- Uploads -----------------------------------------------------------------------------------


class PortalUploadRead(BaseModel):
    id: int
    original_name: str
    content_type: str
    size_bytes: int
