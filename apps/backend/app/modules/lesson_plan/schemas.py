"""Lesson plan request/response schemas."""

from __future__ import annotations

from datetime import date, datetime, time
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, Field, field_validator

from app.core.schemas import InputModel
from app.modules.lesson_plan.models import LessonPlanCommentAuthor

MAX_NAMES = 50
MAX_ATTACHMENTS = 10
RICH_TEXT_MAX = 20_000


def _clean_names(values: list[str]) -> list[str]:
    cleaned: list[str] = []
    seen: set[str] = set()
    for value in values:
        name = value.strip()
        if not name:
            raise ValueError("Names cannot be empty")
        if len(name) > 200:
            raise ValueError("Names are at most 200 characters")
        if name.lower() in seen:
            raise ValueError(f"'{name}' is listed twice")
        seen.add(name.lower())
        cleaned.append(name)
    return cleaned


# --- References -------------------------------------------------------------------------------


class LessonPlanClassSectionRef(BaseModel):
    id: int
    label: str


class LessonPlanSubjectRef(BaseModel):
    id: int
    name: str
    code: str | None


class LessonPlanStaffRef(BaseModel):
    id: int
    name: str


class LessonPlanFileRead(BaseModel):
    file_id: int
    original_name: str
    content_type: str
    size_bytes: int


class LessonPlanSubjectOption(BaseModel):
    id: int
    name: str
    code: str | None


class LessonPlanPeriod(BaseModel):
    """A timetable period a plan can be attached to."""

    id: int
    class_section: LessonPlanClassSectionRef
    day_of_week: int
    start_time: time
    end_time: time
    subject: LessonPlanSubjectRef
    staff: LessonPlanStaffRef | None
    room: str | None


# --- Lessons & topics -----------------------------------------------------------------------


class LessonRead(BaseModel):
    id: int
    academic_year_id: int
    class_section: LessonPlanClassSectionRef
    subject: LessonPlanSubjectRef
    subject_group_id: int | None
    name: str
    sort_order: int
    topics_total: int
    topics_completed: int
    created_at: datetime
    updated_at: datetime


class LessonCreate(InputModel):
    class_section_id: int = Field(ge=1)
    subject_id: int = Field(ge=1)
    names: list[str] = Field(min_length=1, max_length=MAX_NAMES)

    check_names = field_validator("names")(_clean_names)


class LessonUpdate(InputModel):
    name: str | None = Field(default=None, min_length=1, max_length=200)
    sort_order: int | None = Field(default=None, ge=0, le=10_000)


class TopicRead(BaseModel):
    id: int
    lesson_id: int
    lesson_name: str
    class_section: LessonPlanClassSectionRef
    subject: LessonPlanSubjectRef
    name: str
    sort_order: int
    is_completed: bool
    completed_on: date | None
    created_at: datetime
    updated_at: datetime


class TopicCreate(InputModel):
    lesson_id: int = Field(ge=1)
    names: list[str] = Field(min_length=1, max_length=MAX_NAMES)

    check_names = field_validator("names")(_clean_names)


class TopicUpdate(InputModel):
    name: str | None = Field(default=None, min_length=1, max_length=200)
    sort_order: int | None = Field(default=None, ge=0, le=10_000)


class TopicStatusUpdate(InputModel):
    """``completed_on`` = the completion date; ``null`` marks the topic as not completed."""

    completed_on: date | None


# --- Syllabus status ------------------------------------------------------------------------


class SyllabusTopic(BaseModel):
    id: int
    name: str
    is_completed: bool
    completed_on: date | None


class SyllabusLesson(BaseModel):
    id: int
    name: str
    topics_total: int
    topics_completed: int
    percentage: Decimal
    topics: list[SyllabusTopic]


class SyllabusSubject(BaseModel):
    subject: LessonPlanSubjectRef
    lessons_total: int
    topics_total: int
    topics_completed: int
    percentage: Decimal
    lessons: list[SyllabusLesson]


class SyllabusStatus(BaseModel):
    academic_year_id: int
    class_section: LessonPlanClassSectionRef
    subjects: list[SyllabusSubject]


# --- Plan entries ---------------------------------------------------------------------------


class LessonPlanEntryRead(BaseModel):
    id: int
    academic_year_id: int
    class_section: LessonPlanClassSectionRef
    subject: LessonPlanSubjectRef
    lesson_id: int
    lesson_name: str
    topic_id: int
    topic_name: str
    topic_completed_on: date | None
    staff: LessonPlanStaffRef | None
    timetable_entry_id: int | None
    plan_date: date
    time_from: time
    time_to: time
    sub_topic: str | None
    teaching_method: str | None
    general_objectives: str | None
    previous_knowledge: str | None
    comprehensive_questions: str | None
    presentation: str | None
    lecture_video_url: str | None
    lecture_video_embed_url: str | None
    attachments: list[LessonPlanFileRead]
    comments_count: int
    created_at: datetime
    updated_at: datetime


class LessonPlanEntryCreate(InputModel):
    topic_id: int = Field(ge=1)
    plan_date: date
    timetable_entry_id: int | None = Field(default=None, ge=1)
    time_from: time | None = None
    time_to: time | None = None
    staff_id: int | None = Field(default=None, ge=1)
    sub_topic: str | None = Field(default=None, max_length=500)
    teaching_method: str | None = Field(default=None, max_length=RICH_TEXT_MAX)
    general_objectives: str | None = Field(default=None, max_length=RICH_TEXT_MAX)
    previous_knowledge: str | None = Field(default=None, max_length=RICH_TEXT_MAX)
    comprehensive_questions: str | None = Field(default=None, max_length=RICH_TEXT_MAX)
    presentation: str | None = Field(default=None, max_length=RICH_TEXT_MAX)
    lecture_video_url: str | None = Field(default=None, max_length=500)
    attachment_file_ids: list[int] = Field(default_factory=list, max_length=MAX_ATTACHMENTS)


class LessonPlanEntryUpdate(InputModel):
    topic_id: int | None = Field(default=None, ge=1)
    plan_date: date | None = None
    timetable_entry_id: int | None = Field(default=None, ge=1)
    time_from: time | None = None
    time_to: time | None = None
    staff_id: int | None = Field(default=None, ge=1)
    sub_topic: str | None = Field(default=None, max_length=500)
    teaching_method: str | None = Field(default=None, max_length=RICH_TEXT_MAX)
    general_objectives: str | None = Field(default=None, max_length=RICH_TEXT_MAX)
    previous_knowledge: str | None = Field(default=None, max_length=RICH_TEXT_MAX)
    comprehensive_questions: str | None = Field(default=None, max_length=RICH_TEXT_MAX)
    presentation: str | None = Field(default=None, max_length=RICH_TEXT_MAX)
    lecture_video_url: str | None = Field(default=None, max_length=500)
    attachment_file_ids: list[int] | None = Field(default=None, max_length=MAX_ATTACHMENTS)


class LessonPlanUploadRead(BaseModel):
    file_id: int
    original_name: str
    content_type: str
    size_bytes: int


# --- Comments -------------------------------------------------------------------------------


class LessonPlanCommentRead(BaseModel):
    id: int
    entry_id: int
    author_kind: LessonPlanCommentAuthor
    author_name: str
    message: str
    is_mine: bool
    created_at: datetime


class LessonPlanCommentCreate(InputModel):
    message: str = Field(min_length=1, max_length=2000)


# --- Copy old lessons -----------------------------------------------------------------------


CopyAction = Literal["create", "merge", "skip"]


class LessonCopyYear(BaseModel):
    id: int
    name: str
    start_date: date
    end_date: date


class LessonCopyRequest(InputModel):
    source_academic_year_id: int = Field(ge=1)
    source_class_section_id: int = Field(ge=1)
    source_subject_id: int = Field(ge=1)
    target_class_section_id: int = Field(ge=1)
    target_subject_id: int = Field(ge=1)
    # Only these source lessons (default: every lesson of the source).
    lesson_ids: list[int] | None = Field(default=None, max_length=500)


class LessonCopyTopic(BaseModel):
    name: str
    action: Literal["create", "skip"]


class LessonCopyLesson(BaseModel):
    source_lesson_id: int
    name: str
    action: CopyAction
    topics: list[LessonCopyTopic]


class LessonCopyResult(BaseModel):
    applied: bool
    target_academic_year_id: int
    lessons: list[LessonCopyLesson]
    lessons_to_create: int
    topics_to_create: int


# --- Reports --------------------------------------------------------------------------------


class SyllabusReportRow(BaseModel):
    subject_id: int
    subject_name: str
    lessons: int
    topics: int
    completed: int
    percentage: Decimal


class SyllabusReport(BaseModel):
    academic_year_id: int
    class_section: LessonPlanClassSectionRef
    rows: list[SyllabusReportRow]
    detail: list[SyllabusSubject]


class TeacherSyllabusRow(BaseModel):
    staff_id: int | None
    staff_name: str | None
    class_section_id: int
    class_section: str
    subject_id: int
    subject_name: str
    plans: int
    topics_planned: int
    topics_total: int
    topics_completed: int
    percentage: Decimal
    last_plan_date: date | None


class TeacherSyllabusReport(BaseModel):
    academic_year_id: int
    rows: list[TeacherSyllabusRow]


# --- Portal ---------------------------------------------------------------------------------


class PortalLessonPlanEntry(BaseModel):
    id: int
    subject: LessonPlanSubjectRef
    lesson_name: str
    topic_name: str
    topic_completed_on: date | None
    staff_name: str | None
    plan_date: date
    time_from: time
    time_to: time
    sub_topic: str | None
    teaching_method: str | None
    general_objectives: str | None
    previous_knowledge: str | None
    comprehensive_questions: str | None
    presentation: str | None
    lecture_video_url: str | None
    lecture_video_embed_url: str | None
    attachments: list[LessonPlanFileRead]
    comments_count: int


class PortalLessonPlanDetail(PortalLessonPlanEntry):
    comments: list[LessonPlanCommentRead]
