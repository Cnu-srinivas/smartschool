from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, Field

from app.core.schemas import InputModel


class MultiClassSectionRef(BaseModel):
    id: int = Field(description="multi_class_enrollments.id")
    class_section_id: int
    class_section_label: str
    note: str | None = None
    created_at: datetime


class MultiClassPrimary(BaseModel):
    enrollment_id: int
    class_section_id: int
    class_section_label: str
    roll_no: str | None
    status: str


class MultiClassStudentRead(BaseModel):
    student_id: int
    admission_no: str
    full_name: str
    is_active: bool
    primary: MultiClassPrimary | None
    extra: list[MultiClassSectionRef]


class MultiClassEnrollmentCreate(InputModel):
    student_id: int = Field(ge=1)
    class_section_id: int = Field(ge=1)
    note: str | None = Field(default=None, max_length=255)


class MultiClassEnrollmentRead(BaseModel):
    id: int
    student_id: int
    academic_year_id: int
    class_section_id: int
    class_section_label: str
    note: str | None
    created_at: datetime


class MultiClassSetSections(InputModel):
    """Replace the student's additional class-sections for the academic year."""

    class_section_ids: list[int] = Field(max_length=20)


class MultiClassSetResult(MultiClassStudentRead):
    added: int = 0
    removed: int = 0
