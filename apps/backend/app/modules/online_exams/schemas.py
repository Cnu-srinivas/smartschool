"""Request/response models for the online examinations module."""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from enum import StrEnum
from typing import Annotated

from pydantic import AwareDatetime, BaseModel, Field, model_validator

from app.core.schemas import InputModel, ORMModel
from app.modules.online_exams.models import (
    OnlineAttemptStatus,
    OnlineQuestionLevel,
    OnlineQuestionType,
)

MAX_OPTIONS = 6
Marks = Annotated[Decimal, Field(ge=0, le=1000, max_digits=6, decimal_places=2)]


class OnlineExamStatus(StrEnum):
    DRAFT = "draft"
    SCHEDULED = "scheduled"
    OPEN = "open"
    CLOSED = "closed"
    RESULTS_PUBLISHED = "results_published"


class OnlineStudentResultStatus(StrEnum):
    NOT_ATTEMPTED = "not_attempted"
    IN_PROGRESS = "in_progress"
    PENDING_EVALUATION = "pending_evaluation"
    PASS = "pass"
    FAIL = "fail"


class PortalOnlineExamState(StrEnum):
    UPCOMING = "upcoming"
    OPEN = "open"
    IN_PROGRESS = "in_progress"
    COMPLETED = "completed"
    MISSED = "missed"


# --- Lookups ------------------------------------------------------------------------------------


class OnlineExamLookup(BaseModel):
    id: int
    name: str


class OnlineExamLookups(BaseModel):
    subjects: list[OnlineExamLookup]
    classes: list[OnlineExamLookup]


class OnlineExamFileRef(BaseModel):
    file_id: int
    original_name: str
    content_type: str
    size_bytes: int
    url: str | None = None


# --- Question bank ------------------------------------------------------------------------------


class OnlineQuestionOptionInput(InputModel):
    text: str = Field(min_length=1, max_length=1000)
    is_correct: bool = False


class OnlineQuestionCreate(InputModel):
    subject_id: int = Field(ge=1)
    class_id: int | None = Field(default=None, ge=1)
    question_type: OnlineQuestionType
    level: OnlineQuestionLevel = OnlineQuestionLevel.MEDIUM
    question_html: str = Field(min_length=1, max_length=20000)
    image_file_id: int | None = Field(default=None, ge=1)
    explanation_html: str | None = Field(default=None, max_length=20000)
    word_limit: int | None = Field(default=None, ge=1, le=5000)
    options: list[OnlineQuestionOptionInput] = Field(default_factory=list, max_length=MAX_OPTIONS)
    true_false_answer: bool | None = None

    @model_validator(mode="after")
    def _check_answer_shape(self) -> OnlineQuestionCreate:
        kind = self.question_type
        correct = sum(1 for o in self.options if o.is_correct)
        if kind in (OnlineQuestionType.SINGLE_CHOICE, OnlineQuestionType.MULTIPLE_CHOICE):
            if len(self.options) < 2:
                raise ValueError("A choice question needs at least two options")
            texts = [o.text.casefold() for o in self.options]
            if len(set(texts)) != len(texts):
                raise ValueError("Options must be different")
            if kind is OnlineQuestionType.SINGLE_CHOICE and correct != 1:
                raise ValueError("A single-choice question needs exactly one correct option")
            if kind is OnlineQuestionType.MULTIPLE_CHOICE and correct < 1:
                raise ValueError("A multiple-choice question needs at least one correct option")
        elif self.options:
            raise ValueError("Options are only allowed for choice questions")
        if kind is OnlineQuestionType.TRUE_FALSE and self.true_false_answer is None:
            raise ValueError("A true/false question needs the correct answer")
        if kind is not OnlineQuestionType.TRUE_FALSE and self.true_false_answer is not None:
            raise ValueError("true_false_answer is only allowed for true/false questions")
        if kind is not OnlineQuestionType.DESCRIPTIVE and self.word_limit is not None:
            raise ValueError("A word limit is only allowed for descriptive questions")
        return self


class OnlineQuestionUpdate(InputModel):
    """Partial update; the merged result is validated like a create."""

    subject_id: int | None = Field(default=None, ge=1)
    class_id: int | None = Field(default=None, ge=1)
    question_type: OnlineQuestionType | None = None
    level: OnlineQuestionLevel | None = None
    question_html: str | None = Field(default=None, min_length=1, max_length=20000)
    image_file_id: int | None = Field(default=None, ge=1)
    explanation_html: str | None = Field(default=None, max_length=20000)
    word_limit: int | None = Field(default=None, ge=1, le=5000)
    options: list[OnlineQuestionOptionInput] | None = Field(default=None, max_length=MAX_OPTIONS)
    true_false_answer: bool | None = None


class OnlineQuestionOptionRead(ORMModel):
    id: int
    text: str
    is_correct: bool
    sort_order: int


class OnlineQuestionRead(BaseModel):
    id: int
    subject_id: int
    subject_name: str | None
    class_id: int | None
    class_name: str | None
    question_type: OnlineQuestionType
    level: OnlineQuestionLevel
    question_html: str
    image_file_id: int | None
    image_url: str | None
    explanation_html: str | None
    word_limit: int | None
    options: list[OnlineQuestionOptionRead]
    true_false_answer: bool | None
    exam_count: int = Field(description="Exams that use this question")
    is_locked: bool = Field(
        description="Used in an exam that has attempts: type and options can no longer change"
    )
    created_at: datetime
    updated_at: datetime


class OnlineQuestionImportRowError(BaseModel):
    row: int = Field(description="1-based line number in the file (header = 1)")
    column: str | None
    message: str


class OnlineQuestionImportReport(BaseModel):
    total_rows: int
    valid_rows: int
    errors: list[OnlineQuestionImportRowError]
    created: int = 0
    committed: bool = False
    dry_run: bool = False


# --- Exams --------------------------------------------------------------------------------------


class _ExamFields(InputModel):
    title: str = Field(min_length=1, max_length=200)
    instructions_html: str | None = Field(default=None, max_length=20000)
    starts_at: AwareDatetime
    ends_at: AwareDatetime
    duration_minutes: int = Field(ge=1, le=1440)
    attempts_allowed: int = Field(default=1, ge=1, le=20)
    passing_percent: Decimal = Field(ge=0, le=100, max_digits=5, decimal_places=2)
    negative_marking: bool = False
    shuffle_questions: bool = False
    shuffle_options: bool = False


class OnlineExamCreate(_ExamFields):
    pass


class OnlineExamUpdate(InputModel):
    title: str | None = Field(default=None, min_length=1, max_length=200)
    instructions_html: str | None = Field(default=None, max_length=20000)
    starts_at: AwareDatetime | None = None
    ends_at: AwareDatetime | None = None
    duration_minutes: int | None = Field(default=None, ge=1, le=1440)
    attempts_allowed: int | None = Field(default=None, ge=1, le=20)
    passing_percent: Decimal | None = Field(
        default=None, ge=0, le=100, max_digits=5, decimal_places=2
    )
    negative_marking: bool | None = None
    shuffle_questions: bool | None = None
    shuffle_options: bool | None = None


class OnlineExamRead(BaseModel):
    id: int
    academic_year_id: int
    title: str
    instructions_html: str | None
    starts_at: datetime
    ends_at: datetime
    duration_minutes: int
    attempts_allowed: int
    passing_percent: Decimal
    negative_marking: bool
    shuffle_questions: bool
    shuffle_options: bool
    is_published: bool
    results_published: bool
    results_published_at: datetime | None
    status: OnlineExamStatus
    question_count: int
    total_marks: Decimal
    student_count: int
    attempt_count: int
    created_at: datetime
    updated_at: datetime


class OnlineExamItemsAdd(InputModel):
    question_ids: list[int] = Field(min_length=1, max_length=200)
    marks: Marks = Decimal("1.00")
    negative_marks: Marks = Decimal("0.00")

    @model_validator(mode="after")
    def _check(self) -> OnlineExamItemsAdd:
        if self.marks <= 0:
            raise ValueError("Marks must be greater than zero")
        if self.negative_marks > self.marks:
            raise ValueError("Negative marks cannot exceed the question's marks")
        return self


class OnlineExamItemUpdate(InputModel):
    marks: Marks | None = None
    negative_marks: Marks | None = None
    sort_order: int | None = Field(default=None, ge=0, le=10000)


class OnlineQuestionBrief(BaseModel):
    id: int
    question_type: OnlineQuestionType
    level: OnlineQuestionLevel
    question_html: str
    subject_name: str | None


class OnlineExamItemRead(BaseModel):
    id: int
    question_id: int
    marks: Decimal
    negative_marks: Decimal
    sort_order: int
    question: OnlineQuestionBrief


class OnlineExamStudentsAssign(InputModel):
    class_section_ids: list[int] = Field(default_factory=list, max_length=100)
    enrollment_ids: list[int] = Field(default_factory=list, max_length=2000)

    @model_validator(mode="after")
    def _check(self) -> OnlineExamStudentsAssign:
        if not self.class_section_ids and not self.enrollment_ids:
            raise ValueError("Choose class-sections or students to assign")
        return self


class OnlineExamAssignResult(BaseModel):
    added: int
    already_assigned: int


class OnlineExamStudentRead(BaseModel):
    id: int
    enrollment_id: int
    student_id: int
    student_name: str
    admission_no: str
    class_section_id: int
    class_section_label: str
    roll_no: str | None
    attempts_used: int
    status: OnlineStudentResultStatus
    best_score: Decimal | None
    best_percentage: Decimal | None


# --- Attempts & evaluation (staff) --------------------------------------------------------------


class OnlineAttemptRead(BaseModel):
    id: int
    exam_id: int
    exam_title: str
    attempt_no: int
    exam_student_id: int
    student_id: int
    student_name: str
    admission_no: str
    class_section_label: str
    status: OnlineAttemptStatus
    started_at: datetime
    deadline_at: datetime
    submitted_at: datetime | None
    auto_submitted: bool
    score: Decimal | None
    max_score: Decimal | None
    percentage: Decimal | None
    pending_evaluation: bool


class OnlineReviewOption(BaseModel):
    id: int
    text: str
    is_correct: bool
    selected: bool


class OnlineReviewItem(BaseModel):
    item_id: int
    answer_id: int | None
    position: int
    question_type: OnlineQuestionType
    question_html: str
    image_url: str | None
    explanation_html: str | None
    marks: Decimal
    negative_marks: Decimal
    word_limit: int | None
    options: list[OnlineReviewOption]
    answered: bool
    answer_text: str | None
    attachment: OnlineExamFileRef | None
    marks_awarded: Decimal | None
    is_correct: bool | None
    remark: str | None
    evaluated_at: datetime | None
    needs_evaluation: bool


class OnlineAttemptDetail(OnlineAttemptRead):
    items: list[OnlineReviewItem]


class OnlineEvaluationInput(InputModel):
    marks: Marks
    remark: str | None = Field(default=None, max_length=2000)


# --- Results & reports --------------------------------------------------------------------------


class OnlineResultRow(BaseModel):
    exam_student_id: int
    student_id: int
    student_name: str
    admission_no: str
    class_section_id: int
    class_section_label: str
    roll_no: str | None
    attempts_used: int
    attempt_id: int | None
    status: OnlineStudentResultStatus
    score: Decimal | None
    max_score: Decimal
    percentage: Decimal | None
    rank: int | None


class OnlineResultSummary(BaseModel):
    assigned: int
    attempted: int
    passed: int
    failed: int
    pending_evaluation: int
    in_progress: int
    average_percentage: Decimal | None
    highest_score: Decimal | None


class OnlineExamResults(BaseModel):
    exam: OnlineExamRead
    summary: OnlineResultSummary
    rows: list[OnlineResultRow]


class OnlineExamsReportRow(BaseModel):
    exam_id: int
    title: str
    starts_at: datetime
    ends_at: datetime
    status: OnlineExamStatus
    question_count: int
    total_marks: Decimal
    assigned: int
    attempted: int
    passed: int
    failed: int
    pending_evaluation: int
    average_percentage: Decimal | None


class OnlineExamsReport(BaseModel):
    rows: list[OnlineExamsReportRow]


class OnlineAttemptsReport(BaseModel):
    rows: list[OnlineAttemptRead]
    truncated: bool


# --- Portal -------------------------------------------------------------------------------------


class PortalOnlineResultBrief(BaseModel):
    score: Decimal | None
    max_score: Decimal
    percentage: Decimal | None
    passed: bool | None
    rank: int | None
    status: OnlineStudentResultStatus


class PortalOnlineExam(BaseModel):
    id: int
    title: str
    starts_at: datetime
    ends_at: datetime
    duration_minutes: int
    attempts_allowed: int
    attempts_used: int
    question_count: int
    total_marks: Decimal
    passing_percent: Decimal
    negative_marking: bool
    state: PortalOnlineExamState
    can_start: bool
    active_attempt_id: int | None
    results_published: bool
    result: PortalOnlineResultBrief | None


class PortalOnlineAttemptBrief(BaseModel):
    id: int
    attempt_no: int
    status: OnlineAttemptStatus
    started_at: datetime
    deadline_at: datetime
    submitted_at: datetime | None
    auto_submitted: bool


class PortalOnlineExamDetail(PortalOnlineExam):
    instructions_html: str | None
    attempts: list[PortalOnlineAttemptBrief]


class PortalOnlinePaperOption(BaseModel):
    id: int
    text: str


class PortalOnlineSavedAnswer(BaseModel):
    selected_option_ids: list[int]
    answer_text: str | None
    attachment: OnlineExamFileRef | None
    saved_at: datetime


class PortalOnlinePaperQuestion(BaseModel):
    item_id: int
    position: int
    question_type: OnlineQuestionType
    question_html: str
    image_url: str | None
    marks: Decimal
    negative_marks: Decimal
    word_limit: int | None
    options: list[PortalOnlinePaperOption]
    answer: PortalOnlineSavedAnswer | None


class PortalOnlineAttemptPaper(BaseModel):
    attempt_id: int
    exam_id: int
    exam_title: str
    attempt_no: int
    status: OnlineAttemptStatus
    started_at: datetime
    deadline_at: datetime
    server_now: datetime
    remaining_seconds: int
    negative_marking: bool
    questions: list[PortalOnlinePaperQuestion]


class PortalOnlineAnswerSave(InputModel):
    selected_option_ids: list[int] = Field(default_factory=list, max_length=MAX_OPTIONS)
    answer_text: str | None = Field(default=None, max_length=50000)
    attachment_file_id: int | None = Field(default=None, ge=1)


class PortalOnlineAnswerSaved(BaseModel):
    item_id: int
    answer: PortalOnlineSavedAnswer
    remaining_seconds: int


class PortalOnlineAttemptSubmitted(BaseModel):
    attempt_id: int
    status: OnlineAttemptStatus
    submitted_at: datetime | None
    auto_submitted: bool
    answered_count: int
    question_count: int


class PortalOnlineExamResult(BaseModel):
    exam_id: int
    title: str
    passing_percent: Decimal
    attempt_id: int | None
    result: PortalOnlineResultBrief
    items: list[OnlineReviewItem]
