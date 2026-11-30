from __future__ import annotations

from datetime import datetime
from decimal import Decimal

from pydantic import BaseModel, Field

from app.core.schemas import InputModel
from app.modules.teacher_ratings.models import TeacherRaterType, TeacherRatingStatus


class TeacherRatingCreate(InputModel):
    staff_id: int = Field(ge=1)
    rating: int = Field(ge=1, le=5)
    comment: str | None = Field(default=None, max_length=1000)


class TeacherRatingMine(BaseModel):
    id: int
    rating: int
    comment: str | None
    status: TeacherRatingStatus
    created_at: datetime


class TeacherRatingTeacher(BaseModel):
    staff_id: int
    full_name: str
    designation: str | None
    is_class_teacher: bool
    subjects: list[str]
    my_rating: TeacherRatingMine | None = None


class TeacherRatingPortalList(BaseModel):
    academic_year_id: int
    teachers: list[TeacherRatingTeacher]


class TeacherRatingRead(BaseModel):
    id: int
    staff_id: int
    staff_name: str
    academic_year_id: int
    rater_type: TeacherRaterType
    rater_name: str
    student_id: int
    student_name: str
    rating: int
    comment: str | None
    status: TeacherRatingStatus
    moderated_by: str | None
    moderated_at: datetime | None
    created_at: datetime


class TeacherRatingSummary(BaseModel):
    staff_id: int
    staff_name: str
    employee_id: str
    approved_count: int
    average: Decimal | None = Field(description="Average of approved ratings, 2 decimals")
    pending_count: int
    hidden_count: int
    distribution: dict[str, int] = Field(description="Approved ratings per star (1-5)")
