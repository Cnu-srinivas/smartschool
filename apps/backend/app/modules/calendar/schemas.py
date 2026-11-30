"""Calendar request/response schemas (prefixed names: the OpenAPI registry is global)."""

from __future__ import annotations

from datetime import date, datetime, time
from enum import StrEnum
from typing import Any

from pydantic import BaseModel, Field, field_validator, model_validator

from app.core.schemas import InputModel, ORMModel
from app.modules.calendar.models import EntryAudience, EventAudience

COLOR_RE = r"^#[0-9a-fA-F]{6}$"
MAX_SPAN_DAYS = 366
LONG_TEXT = 5000


class _Blankable(InputModel):
    @field_validator("*", mode="before")
    @classmethod
    def _blank(cls, value: Any) -> Any:
        return None if value == "" else value


def _unique_ids(values: list[int] | None) -> list[int] | None:
    return None if values is None else sorted(set(values))


class CalendarRef(BaseModel):
    id: int
    name: str


# --- Holiday types ----------------------------------------------------------------------------


class CalendarHolidayTypeRead(ORMModel):
    id: int
    name: str
    color: str
    counts_as_holiday: bool
    is_active: bool
    sort_order: int
    entry_count: int = 0


class CalendarHolidayTypeCreate(_Blankable):
    name: str = Field(min_length=1, max_length=100)
    color: str = Field(default="#16a34a", pattern=COLOR_RE)
    counts_as_holiday: bool = False
    is_active: bool = True
    sort_order: int = Field(default=0, ge=0, le=1000)


class CalendarHolidayTypeUpdate(_Blankable):
    name: str | None = Field(default=None, min_length=1, max_length=100)
    color: str | None = Field(default=None, pattern=COLOR_RE)
    counts_as_holiday: bool | None = None
    is_active: bool | None = None
    sort_order: int | None = Field(default=None, ge=0, le=1000)


class CalendarHolidayTypeBrief(BaseModel):
    id: int
    name: str
    color: str
    counts_as_holiday: bool


# --- Annual calendar entries ------------------------------------------------------------------


class CalendarAnnualEntryCreate(_Blankable):
    holiday_type_id: int = Field(ge=1)
    title: str = Field(min_length=1, max_length=150)
    description: str | None = Field(default=None, max_length=LONG_TEXT)
    start_date: date
    end_date: date | None = Field(default=None, description="Defaults to start_date")
    audience: EntryAudience = EntryAudience.SCHOOL
    class_section_ids: list[int] = Field(default_factory=list, max_length=500)
    is_public: bool = False

    @model_validator(mode="after")
    def _consistent(self) -> CalendarAnnualEntryCreate:
        self.end_date = self.end_date or self.start_date
        self.class_section_ids = _unique_ids(self.class_section_ids) or []
        _check_span(self.start_date, self.end_date)
        _check_entry_audience(self.audience, self.class_section_ids)
        return self


class CalendarAnnualEntryUpdate(_Blankable):
    holiday_type_id: int | None = Field(default=None, ge=1)
    title: str | None = Field(default=None, min_length=1, max_length=150)
    description: str | None = Field(default=None, max_length=LONG_TEXT)
    start_date: date | None = None
    end_date: date | None = None
    audience: EntryAudience | None = None
    class_section_ids: list[int] | None = Field(default=None, max_length=500)
    is_public: bool | None = None


class CalendarClassSectionRef(BaseModel):
    id: int
    label: str


class CalendarAnnualEntryRead(BaseModel):
    id: int
    academic_year: CalendarRef
    holiday_type: CalendarHolidayTypeBrief
    title: str
    description: str | None
    start_date: date
    end_date: date
    days: int
    audience: EntryAudience
    class_sections: list[CalendarClassSectionRef]
    is_public: bool
    # Attendance holidays this entry created (0 when its type does not count as a holiday or
    # the dates were already holidays).
    holiday_days: int
    created_by: str | None
    created_at: datetime
    updated_at: datetime


def _check_span(start: date, end: date) -> None:
    if end < start:
        raise ValueError("end_date cannot be before start_date")
    if (end - start).days + 1 > MAX_SPAN_DAYS:
        raise ValueError(f"an entry can span at most {MAX_SPAN_DAYS} days")


def _check_entry_audience(audience: EntryAudience, class_section_ids: list[int]) -> None:
    if audience is EntryAudience.CLASS_SECTIONS and not class_section_ids:
        raise ValueError("choose at least one class-section")
    if audience is EntryAudience.SCHOOL and class_section_ids:
        raise ValueError("class_section_ids must be empty for a school-wide entry")


def check_entry(
    start: date, end: date, audience: EntryAudience, class_section_ids: list[int]
) -> None:
    """Shared by create (validator) and update (service, on the merged values)."""
    _check_span(start, end)
    _check_entry_audience(audience, class_section_ids)


# --- Events -----------------------------------------------------------------------------------


class CalendarEventCreate(_Blankable):
    title: str = Field(min_length=1, max_length=200)
    description: str | None = Field(default=None, max_length=LONG_TEXT)
    start_date: date
    end_date: date | None = Field(default=None, description="Defaults to start_date")
    start_time: time | None = Field(default=None, description="Both times empty = all day")
    end_time: time | None = None
    color: str = Field(default="#2563eb", pattern=COLOR_RE)
    audience: EventAudience = EventAudience.PRIVATE
    role_ids: list[int] = Field(default_factory=list, max_length=100)
    class_section_ids: list[int] = Field(default_factory=list, max_length=500)

    @model_validator(mode="after")
    def _consistent(self) -> CalendarEventCreate:
        self.end_date = self.end_date or self.start_date
        self.role_ids = _unique_ids(self.role_ids) or []
        self.class_section_ids = _unique_ids(self.class_section_ids) or []
        check_event(
            self.start_date,
            self.end_date,
            self.start_time,
            self.end_time,
            self.audience,
            self.role_ids,
            self.class_section_ids,
        )
        return self


class CalendarEventUpdate(_Blankable):
    title: str | None = Field(default=None, min_length=1, max_length=200)
    description: str | None = Field(default=None, max_length=LONG_TEXT)
    start_date: date | None = None
    end_date: date | None = None
    start_time: time | None = None
    end_time: time | None = None
    color: str | None = Field(default=None, pattern=COLOR_RE)
    audience: EventAudience | None = None
    role_ids: list[int] | None = Field(default=None, max_length=100)
    class_section_ids: list[int] | None = Field(default=None, max_length=500)


def check_event(
    start_date: date,
    end_date: date,
    start_time: time | None,
    end_time: time | None,
    audience: EventAudience,
    role_ids: list[int],
    class_section_ids: list[int],
) -> None:
    _check_span(start_date, end_date)
    if (start_time is None) != (end_time is None):
        raise ValueError("give both start_time and end_time, or neither for an all-day event")
    if start_time and end_time and start_date == end_date and end_time < start_time:
        raise ValueError("end_time cannot be before start_time")
    if audience is EventAudience.ROLES and not role_ids:
        raise ValueError("choose at least one role")
    if audience is not EventAudience.ROLES and role_ids:
        raise ValueError("role_ids are only used with the 'roles' audience")
    if audience is EventAudience.CLASS_SECTIONS and not class_section_ids:
        raise ValueError("choose at least one class-section")
    if audience is not EventAudience.CLASS_SECTIONS and class_section_ids:
        raise ValueError("class_section_ids are only used with the 'class_sections' audience")


class CalendarEventRead(BaseModel):
    id: int
    title: str
    description: str | None
    start_date: date
    end_date: date
    start_time: time | None
    end_time: time | None
    color: str
    audience: EventAudience
    roles: list[CalendarRef]
    class_sections: list[CalendarClassSectionRef]
    created_by: str | None
    is_mine: bool
    can_edit: bool
    created_at: datetime
    updated_at: datetime


# --- To-dos -----------------------------------------------------------------------------------


class CalendarTodoStatus(StrEnum):
    OPEN = "open"
    DONE = "done"
    ALL = "all"


class CalendarTodoCreate(_Blankable):
    title: str = Field(min_length=1, max_length=200)
    due_date: date
    is_done: bool = False


class CalendarTodoUpdate(_Blankable):
    title: str | None = Field(default=None, min_length=1, max_length=200)
    due_date: date | None = None
    is_done: bool | None = None


class CalendarTodoRead(ORMModel):
    id: int
    title: str
    due_date: date
    is_done: bool
    done_at: datetime | None
    is_overdue: bool = False
    created_at: datetime


# --- Feed -------------------------------------------------------------------------------------


class CalendarItemKind(StrEnum):
    EVENT = "event"
    HOLIDAY = "holiday"
    TODO = "todo"


class CalendarFeedItem(BaseModel):
    """One thing to draw on the calendar: an event, an annual-calendar entry or a to-do."""

    kind: CalendarItemKind
    id: int
    title: str
    description: str | None = None
    start_date: date
    end_date: date
    start_time: time | None = None
    end_time: time | None = None
    color: str
    audience: str | None = None
    holiday_type: str | None = None
    counts_as_holiday: bool = False
    is_done: bool | None = None
    can_edit: bool = False


class CalendarFeed(BaseModel):
    start: date
    end: date
    items: list[CalendarFeedItem]
