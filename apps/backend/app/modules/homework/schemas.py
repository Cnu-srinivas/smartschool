"""Homework request/response schemas (staff API, portal API and reports)."""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, Field, field_validator

from app.core.schemas import InputModel
from app.modules.homework.models import DailyAssignmentStatus, HomeworkEvaluationStatus

HomeworkState = Literal["open", "closed"]
# Per-student state of one homework: nothing yet, handed in (on time / late), evaluated.
StudentHomeworkState = Literal["pending", "submitted", "late", "evaluated"]

MAX_ATTACHMENTS = 10
MAX_SUBMISSION_FILES = 5


# --- References ---------------------------------------------------------------------------


class HomeworkClassSectionRef(BaseModel):
    id: int
    label: str


class HomeworkSubjectRef(BaseModel):
    id: int
    name: str
    code: str | None


class HomeworkStaffRef(BaseModel):
    id: int
    name: str


class HomeworkStudentRef(BaseModel):
    id: int
    full_name: str
    admission_no: str
    roll_no: str | None


class HomeworkFileRead(BaseModel):
    file_id: int
    original_name: str
    content_type: str
    size_bytes: int


class HomeworkSubjectOption(BaseModel):
    id: int
    name: str
    code: str | None


# --- Homework -------------------------------------------------------------------------------


class HomeworkStats(BaseModel):
    students: int
    submitted: int
    late: int
    pending: int
    evaluated: int


class HomeworkRead(BaseModel):
    id: int
    academic_year_id: int
    class_section: HomeworkClassSectionRef
    subject: HomeworkSubjectRef
    subject_group_id: int | None
    staff: HomeworkStaffRef | None
    title: str
    description: str
    assign_date: date
    due_date: date
    max_marks: Decimal | None
    allow_resubmission: bool
    allow_late_submission: bool
    is_closed: bool
    attachments: list[HomeworkFileRead]
    stats: HomeworkStats
    created_at: datetime
    updated_at: datetime


class HomeworkCreate(InputModel):
    class_section_id: int = Field(ge=1)
    subject_id: int = Field(ge=1)
    staff_id: int | None = Field(default=None, ge=1)
    title: str = Field(min_length=1, max_length=200)
    description: str = Field(min_length=1, max_length=20_000)
    assign_date: date
    due_date: date
    max_marks: Decimal | None = Field(default=None, gt=0, le=1000, max_digits=6, decimal_places=2)
    allow_resubmission: bool = True
    allow_late_submission: bool = False
    attachment_file_ids: list[int] = Field(default_factory=list, max_length=MAX_ATTACHMENTS)


class HomeworkUpdate(InputModel):
    class_section_id: int | None = Field(default=None, ge=1)
    subject_id: int | None = Field(default=None, ge=1)
    staff_id: int | None = Field(default=None, ge=1)
    title: str | None = Field(default=None, min_length=1, max_length=200)
    description: str | None = Field(default=None, min_length=1, max_length=20_000)
    assign_date: date | None = None
    due_date: date | None = None
    max_marks: Decimal | None = Field(default=None, gt=0, le=1000, max_digits=6, decimal_places=2)
    allow_resubmission: bool | None = None
    allow_late_submission: bool | None = None
    attachment_file_ids: list[int] | None = Field(default=None, max_length=MAX_ATTACHMENTS)


# --- Submissions and evaluations -----------------------------------------------------------


class HomeworkSubmissionRead(BaseModel):
    id: int
    message: str
    submitted_at: datetime
    is_late: bool
    revision: int
    files: list[HomeworkFileRead]


class HomeworkEvaluationRead(BaseModel):
    id: int
    status: HomeworkEvaluationStatus
    marks: Decimal | None
    grade: str | None
    remarks: str | None
    evaluated_on: date


class HomeworkRosterRow(BaseModel):
    student: HomeworkStudentRef
    enrollment_id: int
    state: StudentHomeworkState
    submission: HomeworkSubmissionRead | None
    evaluation: HomeworkEvaluationRead | None


class HomeworkEvaluationItem(InputModel):
    student_id: int = Field(ge=1)
    status: HomeworkEvaluationStatus = HomeworkEvaluationStatus.COMPLETED
    marks: Decimal | None = Field(default=None, ge=0, le=1000, max_digits=6, decimal_places=2)
    grade: str | None = Field(default=None, max_length=20)
    remarks: str | None = Field(default=None, max_length=2000)


class HomeworkEvaluationSave(InputModel):
    evaluated_on: date
    items: list[HomeworkEvaluationItem] = Field(min_length=1, max_length=200)


class HomeworkEvaluationResult(BaseModel):
    homework_id: int
    created: int
    updated: int


class HomeworkUploadRead(BaseModel):
    file_id: int
    original_name: str
    content_type: str
    size_bytes: int


# --- Daily assignments ---------------------------------------------------------------------


class DailyAssignmentRead(BaseModel):
    id: int
    academic_year_id: int
    class_section: HomeworkClassSectionRef
    student: HomeworkStudentRef
    subject: HomeworkSubjectRef
    title: str
    description: str | None
    assignment_date: date
    attachment: HomeworkFileRead | None
    status: DailyAssignmentStatus
    remark: str | None
    evaluated_by_name: str | None
    evaluated_at: datetime | None
    created_at: datetime
    updated_at: datetime


class DailyAssignmentEvaluate(InputModel):
    remark: str = Field(min_length=1, max_length=2000)


# --- Portal ----------------------------------------------------------------------------------


class PortalHomeworkRead(BaseModel):
    id: int
    subject: HomeworkSubjectRef
    staff_name: str | None
    title: str
    description: str
    assign_date: date
    due_date: date
    max_marks: Decimal | None
    allow_resubmission: bool
    allow_late_submission: bool
    is_closed: bool
    can_submit: bool
    state: StudentHomeworkState
    attachments: list[HomeworkFileRead]
    submission: HomeworkSubmissionRead | None
    evaluation: HomeworkEvaluationRead | None


class PortalSubmissionSave(InputModel):
    message: str = Field(default="", max_length=5000)
    file_ids: list[int] = Field(default_factory=list, max_length=MAX_SUBMISSION_FILES)

    @field_validator("file_ids")
    @classmethod
    def _unique_files(cls, value: list[int]) -> list[int]:
        return list(dict.fromkeys(value))


class PortalDailyAssignmentCreate(InputModel):
    subject_id: int = Field(ge=1)
    title: str = Field(min_length=1, max_length=200)
    description: str | None = Field(default=None, max_length=5000)
    assignment_date: date | None = None
    attachment_file_id: int | None = Field(default=None, ge=1)


class PortalDailyAssignmentUpdate(InputModel):
    subject_id: int | None = Field(default=None, ge=1)
    title: str | None = Field(default=None, min_length=1, max_length=200)
    description: str | None = Field(default=None, max_length=5000)
    assignment_date: date | None = None
    attachment_file_id: int | None = Field(default=None, ge=1)


# --- Reports ---------------------------------------------------------------------------------


class HomeworkReportRow(BaseModel):
    homework_id: int
    title: str
    class_section: str
    subject: str
    staff_name: str | None
    assign_date: date
    due_date: date
    students: int
    submitted: int
    late: int
    pending: int
    evaluated: int
    submission_rate: Decimal
    evaluation_rate: Decimal


class HomeworkReportTotals(BaseModel):
    homework: int
    students: int
    submitted: int
    late: int
    pending: int
    evaluated: int
    submission_rate: Decimal


class HomeworkEvaluationReport(BaseModel):
    rows: list[HomeworkReportRow]
    totals: HomeworkReportTotals


class HomeworkStudentReportRow(BaseModel):
    student_id: int
    admission_no: str
    full_name: str
    roll_no: str | None
    state: StudentHomeworkState
    submitted_at: datetime | None
    is_late: bool
    status: HomeworkEvaluationStatus | None
    marks: Decimal | None
    grade: str | None
    remarks: str | None


class HomeworkStudentReport(BaseModel):
    homework: HomeworkReportRow
    rows: list[HomeworkStudentReportRow]
