"""Student information report rows. Passwords are never part of any report."""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from typing import Any

from pydantic import BaseModel

from app.core.pagination import Page
from app.modules.admissions.schemas import AdmissionListItem


class StudentReportColumn(BaseModel):
    key: str
    label: str
    field_type: str


class StudentReportRow(BaseModel):
    student_id: int
    admission_no: str
    full_name: str
    admission_date: date | None
    class_section_id: int | None
    class_section_label: str | None
    roll_no: str | None
    gender: str | None
    date_of_birth: date | None
    category: str | None
    house: str | None
    mobile_no: str | None
    email: str | None
    guardian_name: str | None
    guardian_phone: str | None
    is_rte: bool
    is_active: bool
    custom_fields: dict[str, Any] = {}


class StudentReportPage(Page[StudentReportRow]):
    """Rows plus the custom-field columns flagged "visible on tables"."""

    custom_columns: list[StudentReportColumn] = []


class StudentGuardianReportRow(BaseModel):
    student_id: int
    admission_no: str
    full_name: str
    class_section_label: str | None
    roll_no: str | None
    mobile_no: str | None
    guardian_id: int | None
    guardian_is: str | None
    guardian_name: str | None
    guardian_relation: str | None
    guardian_phone: str | None
    guardian_email: str | None
    guardian_occupation: str | None
    father_name: str | None
    father_phone: str | None
    mother_name: str | None
    mother_phone: str | None


class StudentHistoryEnrollment(BaseModel):
    academic_year_id: int
    academic_year_name: str
    class_section_label: str
    roll_no: str | None
    status: str
    enrolled_on: date | None
    left_on: date | None


class StudentHistoryRow(BaseModel):
    student_id: int
    admission_no: str
    full_name: str
    admission_date: date | None
    is_active: bool
    current_class_section_label: str | None
    enrollments: list[StudentHistoryEnrollment]


class StudentLoginInfo(BaseModel):
    username: str
    is_active: bool
    last_login_at: datetime | None
    must_change_password: bool


class StudentLoginReportRow(BaseModel):
    student_id: int
    admission_no: str
    full_name: str
    class_section_label: str | None
    roll_no: str | None
    student_login: StudentLoginInfo | None
    parent_login: StudentLoginInfo | None


class StudentClassSubjectRow(BaseModel):
    class_section_id: int
    class_section_label: str
    subject_id: int
    subject_name: str
    subject_code: str | None
    subject_type: str
    teachers: list[str]
    periods_per_week: int


class StudentSiblingChild(BaseModel):
    student_id: int
    admission_no: str
    full_name: str
    class_section_label: str | None
    is_active: bool


class StudentSiblingRow(BaseModel):
    guardian_id: int
    guardian_name: str
    guardian_phone: str | None
    father_name: str | None
    mother_name: str | None
    child_count: int
    children: list[StudentSiblingChild]


class StudentProfileRow(BaseModel):
    student_id: int
    admission_no: str
    full_name: str
    photo_url: str | None
    class_section_label: str | None
    roll_no: str | None
    values: dict[str, Any]


class StudentProfilePage(Page[StudentProfileRow]):
    """Printable profiles; ``fields`` lists the visible built-in fields (System Fields) and
    ``custom_columns`` the active custom fields, in display order."""

    fields: list[str] = []
    custom_columns: list[StudentReportColumn] = []


class StudentGenderRatioRow(BaseModel):
    class_section_id: int
    class_section_label: str
    male: int
    female: int
    other: int
    unspecified: int
    total: int
    boys_to_girls: str | None


class StudentGenderRatioReport(BaseModel):
    academic_year_id: int
    rows: list[StudentGenderRatioRow]
    totals: StudentGenderRatioRow


class StudentTeacherRatioRow(BaseModel):
    class_section_id: int
    class_section_label: str
    students: int
    teachers: int
    students_per_teacher: Decimal | None
    ratio: str | None


class StudentTeacherRatioReport(BaseModel):
    academic_year_id: int
    rows: list[StudentTeacherRatioRow]
    totals: StudentTeacherRatioRow


class StudentOnlineAdmissionPage(Page[AdmissionListItem]):
    status_counts: dict[str, int] = {}
