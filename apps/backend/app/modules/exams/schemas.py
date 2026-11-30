"""Request/response models for the exams module."""

from __future__ import annotations

from datetime import date, datetime, time
from decimal import Decimal
from typing import Annotated

from pydantic import Field, model_validator

from app.core.schemas import InputModel, ORMModel
from app.modules.exams.models import (
    AbsentPolicy,
    ExamType,
    MarkStatus,
    RankMethod,
    TemplateKind,
)

Percent = Annotated[Decimal, Field(ge=0, le=100, max_digits=5, decimal_places=2)]
MarksValue = Annotated[Decimal, Field(ge=0, max_digits=6, decimal_places=2)]
PositiveMarks = Annotated[Decimal, Field(gt=0, max_digits=6, decimal_places=2)]
Credit = Annotated[Decimal, Field(ge=0, max_digits=4, decimal_places=2)]


class Option(ORMModel):
    id: int
    label: str


# --- Grading scales / divisions ------------------------------------------------------------


class BandIn(InputModel):
    min_percent: Percent
    max_percent: Percent
    grade: str = Field(min_length=1, max_length=10)
    grade_point: Annotated[Decimal, Field(ge=0, max_digits=4, decimal_places=2)] | None = None
    remark: str | None = Field(default=None, max_length=100)


class BandRead(ORMModel):
    id: int
    min_percent: Decimal
    max_percent: Decimal
    grade: str
    grade_point: Decimal | None
    remark: str | None


class GradingScaleRead(ORMModel):
    id: int
    name: str
    description: str | None
    is_active: bool
    bands: list[BandRead]
    in_use: bool = False


class GradingScaleCreate(InputModel):
    name: str = Field(min_length=1, max_length=100)
    description: str | None = Field(default=None, max_length=1000)
    is_active: bool = True
    bands: list[BandIn] = Field(min_length=1, max_length=50)


class GradingScaleUpdate(InputModel):
    name: str | None = Field(default=None, min_length=1, max_length=100)
    description: str | None = Field(default=None, max_length=1000)
    is_active: bool | None = None
    bands: list[BandIn] | None = Field(default=None, min_length=1, max_length=50)


class DivisionRead(ORMModel):
    id: int
    name: str
    min_percent: Decimal
    max_percent: Decimal


class DivisionCreate(InputModel):
    name: str = Field(min_length=1, max_length=50)
    min_percent: Percent
    max_percent: Percent

    @model_validator(mode="after")
    def _ordered(self) -> DivisionCreate:
        if self.min_percent > self.max_percent:
            raise ValueError("min_percent must not exceed max_percent")
        return self


class DivisionUpdate(InputModel):
    name: str | None = Field(default=None, min_length=1, max_length=50)
    min_percent: Percent | None = None
    max_percent: Percent | None = None


# --- Groups / exams / links ----------------------------------------------------------------


class ExamGroupRead(ORMModel):
    id: int
    name: str
    exam_type: ExamType
    grading_scale_id: int | None
    grading_scale_name: str | None = None
    rank_method: RankMethod
    absent_policy: AbsentPolicy
    consolidated_pass_percent: Decimal | None
    description: str | None
    is_active: bool
    exam_count: int = 0


class ExamGroupCreate(InputModel):
    name: str = Field(min_length=1, max_length=100)
    exam_type: ExamType
    grading_scale_id: int | None = Field(default=None, ge=1)
    rank_method: RankMethod = RankMethod.COMPETITION
    absent_policy: AbsentPolicy = AbsentPolicy.FAIL
    consolidated_pass_percent: Percent | None = None
    description: str | None = Field(default=None, max_length=1000)
    is_active: bool = True


class ExamGroupUpdate(InputModel):
    name: str | None = Field(default=None, min_length=1, max_length=100)
    exam_type: ExamType | None = None
    grading_scale_id: int | None = Field(default=None, ge=1)
    rank_method: RankMethod | None = None
    absent_policy: AbsentPolicy | None = None
    consolidated_pass_percent: Percent | None = None
    description: str | None = Field(default=None, max_length=1000)
    is_active: bool | None = None


class ExamRead(ORMModel):
    id: int
    exam_group_id: int
    exam_group_name: str | None = None
    exam_type: ExamType | None = None
    academic_year_id: int
    name: str
    description: str | None
    overall_pass_percent: Decimal | None
    use_exam_roll_no: bool
    is_published: bool
    published_at: datetime | None
    ranks_generated_at: datetime | None
    is_active: bool
    subject_count: int = 0
    student_count: int = 0


class ExamCreate(InputModel):
    exam_group_id: int = Field(ge=1)
    name: str = Field(min_length=1, max_length=100)
    description: str | None = Field(default=None, max_length=1000)
    overall_pass_percent: Percent | None = None
    use_exam_roll_no: bool = False
    is_active: bool = True


class ExamUpdate(InputModel):
    name: str | None = Field(default=None, min_length=1, max_length=100)
    description: str | None = Field(default=None, max_length=1000)
    overall_pass_percent: Percent | None = None
    use_exam_roll_no: bool | None = None
    is_active: bool | None = None


class LinkIn(InputModel):
    exam_id: int = Field(ge=1)
    weightage: Annotated[Decimal, Field(gt=0, le=100, max_digits=5, decimal_places=2)]


class LinksUpdate(InputModel):
    # Empty list removes the links (for the selected academic year).
    links: list[LinkIn] = Field(default_factory=list, max_length=20)


class LinkRead(ORMModel):
    exam_id: int
    exam_name: str
    weightage: Decimal


# --- Schedule ------------------------------------------------------------------------------


class ExamSubjectRead(ORMModel):
    id: int
    exam_id: int
    class_section_id: int
    class_section_label: str | None = None
    subject_id: int
    subject_name: str | None = None
    subject_code: str | None = None
    exam_date: date | None
    start_time: time | None
    duration_minutes: int | None
    room: str | None
    max_marks: Decimal
    pass_marks: Decimal
    credit_hours: Decimal
    sort_order: int
    marks_entered: int = 0


class ExamSubjectCreate(InputModel):
    class_section_id: int = Field(ge=1)
    subject_id: int = Field(ge=1)
    exam_date: date | None = None
    start_time: time | None = None
    duration_minutes: int | None = Field(default=None, gt=0, le=24 * 60)
    room: str | None = Field(default=None, max_length=50)
    max_marks: PositiveMarks
    pass_marks: MarksValue
    credit_hours: Credit = Decimal("0")
    sort_order: int = Field(default=0, ge=0, le=1000)

    @model_validator(mode="after")
    def _pass_within_max(self) -> ExamSubjectCreate:
        if self.pass_marks > self.max_marks:
            raise ValueError("pass_marks must not exceed max_marks")
        return self


class ExamSubjectUpdate(InputModel):
    exam_date: date | None = None
    start_time: time | None = None
    duration_minutes: int | None = Field(default=None, gt=0, le=24 * 60)
    room: str | None = Field(default=None, max_length=50)
    max_marks: PositiveMarks | None = None
    pass_marks: MarksValue | None = None
    credit_hours: Credit | None = None
    sort_order: int | None = Field(default=None, ge=0, le=1000)


class ScheduleRow(ExamSubjectRead):
    exam_name: str
    exam_group_name: str


# --- Students ------------------------------------------------------------------------------


class ExamStudentRead(ORMModel):
    id: int
    exam_id: int
    enrollment_id: int
    student_id: int
    admission_no: str
    full_name: str
    class_section_id: int
    class_section_label: str
    roll_no: str | None
    exam_roll_no: str | None
    teacher_remark: str | None
    rank: int | None


class ExamStudentsAssign(InputModel):
    class_section_id: int = Field(ge=1)
    # None = every active enrollment of the class-section in the exam's academic year.
    enrollment_ids: list[int] | None = Field(default=None, max_length=1000)


class AssignResult(ORMModel):
    added: int
    total: int


class ExamStudentUpdate(InputModel):
    exam_roll_no: str | None = Field(default=None, max_length=20)
    teacher_remark: str | None = Field(default=None, max_length=2000)


# --- Marks ---------------------------------------------------------------------------------


class MarkRow(ORMModel):
    exam_student_id: int
    enrollment_id: int
    student_id: int
    admission_no: str
    full_name: str
    roll_no: str | None
    status: MarkStatus | None
    marks: Decimal | None
    note: str | None


class MarksGrid(ORMModel):
    exam_id: int
    exam_subject: ExamSubjectRead
    locked: bool
    rows: list[MarkRow]


class MarkIn(InputModel):
    exam_student_id: int = Field(ge=1)
    status: MarkStatus = MarkStatus.PRESENT
    marks: MarksValue | None = None
    note: str | None = Field(default=None, max_length=255)


class MarksSave(InputModel):
    entries: list[MarkIn] = Field(min_length=1, max_length=1000)


class MarksSaveResult(ORMModel):
    saved: int
    grid: MarksGrid


class ImportRow(ORMModel):
    line: int
    admission_no: str
    exam_student_id: int | None
    status: MarkStatus | None
    marks: Decimal | None
    note: str | None


class ImportIssue(ORMModel):
    line: int
    message: str


class ImportResult(ORMModel):
    dry_run: bool
    saved: int
    rows: list[ImportRow]
    errors: list[ImportIssue]


# --- Results -------------------------------------------------------------------------------


class SubjectResultRead(ORMModel):
    exam_subject_id: int
    subject_id: int
    name: str
    status: str
    marks: Decimal | None
    max_marks: Decimal
    pass_marks: Decimal
    credit_hours: Decimal
    counted: bool
    percentage: Decimal | None
    grade: str | None
    grade_point: Decimal | None
    passed: bool | None


class ResultRow(ORMModel):
    exam_student_id: int
    enrollment_id: int
    student_id: int
    admission_no: str
    full_name: str
    roll_no: str | None
    subjects: list[SubjectResultRead]
    total_obtained: Decimal
    total_max: Decimal
    percentage: Decimal | None
    grade: str | None
    grade_point: Decimal | None
    gpa: Decimal | None
    division: str | None
    status: str
    rank: int | None
    stored_rank: int | None
    teacher_remark: str | None


class ResultSubjectColumn(ORMModel):
    exam_subject_id: int
    subject_id: int
    name: str
    max_marks: Decimal
    pass_marks: Decimal
    credit_hours: Decimal


class ExamResults(ORMModel):
    exam: ExamRead
    class_section_id: int
    class_section_label: str
    exam_type: ExamType
    rank_method: RankMethod
    subjects: list[ResultSubjectColumn]
    rows: list[ResultRow]
    passed: int
    failed: int
    incomplete: int


class ConsolidatedSubjectRead(ORMModel):
    subject_id: int
    name: str
    percentage: Decimal | None
    grade: str | None


class ConsolidatedComponent(ORMModel):
    exam_id: int
    percentage: Decimal | None
    gpa: Decimal | None
    status: str | None


class ConsolidatedRow(ORMModel):
    enrollment_id: int
    student_id: int
    admission_no: str
    full_name: str
    roll_no: str | None
    components: list[ConsolidatedComponent]
    subjects: list[ConsolidatedSubjectRead]
    percentage: Decimal | None
    gpa: Decimal | None
    grade: str | None
    division: str | None
    status: str
    rank: int | None


class ConsolidatedResults(ORMModel):
    exam_group_id: int
    class_section_id: int
    class_section_label: str
    exam_type: ExamType
    links: list[LinkRead]
    rows: list[ConsolidatedRow]


class RankReportRow(ORMModel):
    exam_student_id: int
    admission_no: str
    full_name: str
    roll_no: str | None
    rank: int | None
    percentage: Decimal | None
    gpa: Decimal | None
    status: str


class RankReport(ORMModel):
    exam_id: int
    class_section_id: int
    ranks_generated_at: datetime | None
    rows: list[RankReportRow]


class GenerateRanks(InputModel):
    class_section_id: int = Field(ge=1)


# --- Print templates -----------------------------------------------------------------------


class TemplateRead(ORMModel):
    id: int
    kind: TemplateKind
    name: str
    heading: str | None
    subheading: str | None
    footer_text: str | None
    signature_left: str | None
    signature_middle: str | None
    signature_right: str | None
    show_logo: bool
    show_rank: bool
    show_grade: bool
    show_division: bool
    show_teacher_remark: bool
    is_default: bool


class TemplateCreate(InputModel):
    kind: TemplateKind
    name: str = Field(min_length=1, max_length=100)
    heading: str | None = Field(default=None, max_length=200)
    subheading: str | None = Field(default=None, max_length=200)
    footer_text: str | None = Field(default=None, max_length=2000)
    signature_left: str | None = Field(default=None, max_length=100)
    signature_middle: str | None = Field(default=None, max_length=100)
    signature_right: str | None = Field(default=None, max_length=100)
    show_logo: bool = True
    show_rank: bool = True
    show_grade: bool = True
    show_division: bool = False
    show_teacher_remark: bool = True
    is_default: bool = False


class TemplateUpdate(InputModel):
    name: str | None = Field(default=None, min_length=1, max_length=100)
    heading: str | None = Field(default=None, max_length=200)
    subheading: str | None = Field(default=None, max_length=200)
    footer_text: str | None = Field(default=None, max_length=2000)
    signature_left: str | None = Field(default=None, max_length=100)
    signature_middle: str | None = Field(default=None, max_length=100)
    signature_right: str | None = Field(default=None, max_length=100)
    show_logo: bool | None = None
    show_rank: bool | None = None
    show_grade: bool | None = None
    show_division: bool | None = None
    show_teacher_remark: bool | None = None
    is_default: bool | None = None


# --- Portal --------------------------------------------------------------------------------


class PortalExamSummary(ORMModel):
    exam_id: int
    exam_name: str
    exam_group_name: str
    exam_type: ExamType
    published_at: datetime | None
    percentage: Decimal | None
    grade: str | None
    gpa: Decimal | None
    status: str
    rank: int | None


class PortalExamResult(ORMModel):
    exam: PortalExamSummary
    subjects: list[SubjectResultRead]
    total_obtained: Decimal
    total_max: Decimal
    division: str | None
    teacher_remark: str | None
