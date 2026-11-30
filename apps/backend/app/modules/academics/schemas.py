from __future__ import annotations

from datetime import time

from pydantic import BaseModel, Field, field_validator, model_validator

from app.core.schemas import InputModel, ORMModel
from app.modules.core_academics.models import SubjectType

NAME = Field(min_length=1, max_length=50)


def _unique_ids(values: list[int] | None) -> list[int] | None:
    if values is None:
        return None
    if any(v < 1 for v in values):
        raise ValueError("ids must be positive integers")
    return list(dict.fromkeys(values))


# --- Sections ------------------------------------------------------------------------------


class SectionCreate(InputModel):
    name: str = NAME
    is_active: bool = True


class SectionUpdate(InputModel):
    name: str | None = Field(default=None, min_length=1, max_length=50)
    is_active: bool | None = None


class SectionRead(ORMModel):
    id: int
    name: str
    is_active: bool


# --- Classes -------------------------------------------------------------------------------


class ClassSectionBrief(BaseModel):
    """A section offered in a class, as nested in ``ClassRead``."""

    class_section_id: int
    section_id: int
    name: str
    is_active: bool


class ClassCreate(InputModel):
    name: str = NAME
    sort_order: int = Field(default=0, ge=0, le=10000)
    is_active: bool = True
    section_ids: list[int] = Field(default_factory=list, max_length=100)

    @field_validator("section_ids")
    @classmethod
    def _ids(cls, value: list[int] | None) -> list[int] | None:
        return _unique_ids(value)


class ClassUpdate(InputModel):
    name: str | None = Field(default=None, min_length=1, max_length=50)
    sort_order: int | None = Field(default=None, ge=0, le=10000)
    is_active: bool | None = None
    section_ids: list[int] | None = Field(default=None, max_length=100)

    @field_validator("section_ids")
    @classmethod
    def _ids(cls, value: list[int] | None) -> list[int] | None:
        return _unique_ids(value)


class ClassRead(BaseModel):
    id: int
    name: str
    sort_order: int
    is_active: bool
    sections: list[ClassSectionBrief]


class ClassSectionOption(BaseModel):
    id: int
    class_id: int
    section_id: int
    class_name: str
    section_name: str
    label: str
    is_active: bool


# --- Subjects ------------------------------------------------------------------------------


class SubjectCreate(InputModel):
    name: str = Field(min_length=1, max_length=100)
    code: str | None = Field(default=None, max_length=30)
    type: SubjectType = SubjectType.THEORY
    is_active: bool = True

    @field_validator("code")
    @classmethod
    def _blank_code(cls, value: str | None) -> str | None:
        return value or None


class SubjectUpdate(InputModel):
    name: str | None = Field(default=None, min_length=1, max_length=100)
    code: str | None = Field(default=None, max_length=30)
    type: SubjectType | None = None
    is_active: bool | None = None

    @field_validator("code")
    @classmethod
    def _blank_code(cls, value: str | None) -> str | None:
        return value or None


class SubjectRead(ORMModel):
    id: int
    name: str
    code: str | None
    type: SubjectType
    is_active: bool


# --- Subject groups ------------------------------------------------------------------------


class SubjectGroupCreate(InputModel):
    name: str = Field(min_length=1, max_length=100)
    description: str | None = Field(default=None, max_length=2000)
    subject_ids: list[int] = Field(min_length=1, max_length=100)
    class_section_ids: list[int] = Field(min_length=1, max_length=200)

    @field_validator("subject_ids")
    @classmethod
    def _subjects(cls, value: list[int] | None) -> list[int] | None:
        return _unique_ids(value)

    @field_validator("class_section_ids")
    @classmethod
    def _sections(cls, value: list[int] | None) -> list[int] | None:
        return _unique_ids(value)


class SubjectGroupUpdate(InputModel):
    name: str | None = Field(default=None, min_length=1, max_length=100)
    description: str | None = Field(default=None, max_length=2000)
    subject_ids: list[int] | None = Field(default=None, min_length=1, max_length=100)
    class_section_ids: list[int] | None = Field(default=None, min_length=1, max_length=200)

    @field_validator("subject_ids")
    @classmethod
    def _subjects(cls, value: list[int] | None) -> list[int] | None:
        return _unique_ids(value)

    @field_validator("class_section_ids")
    @classmethod
    def _sections(cls, value: list[int] | None) -> list[int] | None:
        return _unique_ids(value)


class LabelRef(BaseModel):
    id: int
    label: str


class SubjectGroupRead(BaseModel):
    id: int
    name: str
    description: str | None
    academic_year_id: int
    subjects: list[SubjectRead]
    class_sections: list[LabelRef]


# --- Class teachers ------------------------------------------------------------------------


class StaffOption(ORMModel):
    id: int
    employee_id: str
    full_name: str
    is_active: bool


class ClassTeacherCreate(InputModel):
    class_section_id: int = Field(ge=1)
    staff_id: int = Field(ge=1)


class ClassTeacherRead(BaseModel):
    id: int
    academic_year_id: int
    class_section: LabelRef
    staff: StaffOption


# --- Timetable -----------------------------------------------------------------------------


class TimetableEntryInput(InputModel):
    id: int | None = Field(default=None, ge=1, description="Existing entry to keep/update")
    day_of_week: int = Field(ge=0, le=6, description="0 = Monday ... 6 = Sunday")
    start_time: time
    end_time: time
    subject_id: int = Field(ge=1)
    staff_id: int | None = Field(default=None, ge=1)
    room: str | None = Field(default=None, max_length=50)

    @model_validator(mode="after")
    def _ordered(self) -> TimetableEntryInput:
        if self.end_time <= self.start_time:
            raise ValueError("end_time must be after start_time")
        if self.room == "":
            self.room = None
        return self


class TimetableSave(InputModel):
    entries: list[TimetableEntryInput] = Field(max_length=300)


class TimetableEntryRead(BaseModel):
    id: int
    academic_year_id: int
    class_section: LabelRef
    day_of_week: int
    start_time: time
    end_time: time
    subject: SubjectRead
    staff: StaffOption | None
    room: str | None


class TimetableRead(BaseModel):
    academic_year_id: int
    class_section: LabelRef | None = None
    staff: StaffOption | None = None
    entries: list[TimetableEntryRead]
