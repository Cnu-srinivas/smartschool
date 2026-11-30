"""Annual calendar (holiday types + holiday/vacation/activity entries) and the personal
calendar (events with an audience, to-dos).

Design notes (vs legacy ``holiday_type`` / ``annual_calendar`` / ``events``, docs/44):

- **Days off are single-sourced in attendance.** An annual-calendar entry whose type
  ``counts_as_holiday`` creates the matching ``attendance_holidays`` rows through
  ``app.modules.attendance.service.sync_owned_holidays`` (one per date, school-wide or per
  class-section). ``calendar_annual_entry_holidays`` only remembers which of those rows an
  entry created, so editing or deleting the entry updates/removes exactly them. It holds the
  attendance ids without a FK: the attendance module owns those rows (legacy holidays never
  reached attendance at all, docs/44 §2.6).
- Entries belong to an academic year and stay inside it (legacy staff calendars showed every
  past session's holidays).
- Event visibility is an explicit audience (private, public, all staff, some roles, all
  students/parents, some class-sections) with link tables, not a polymorphic
  ``event_for`` varchar; to-dos are their own table, owned by a user (legacy IDORs: any
  student could delete any event, docs/44 §1.7).
"""

from __future__ import annotations

from datetime import date, datetime, time
from enum import StrEnum

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    Time,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base, IdMixin, SoftDeleteMixin, TimestampMixin, str_enum


class EntryAudience(StrEnum):
    SCHOOL = "school"
    CLASS_SECTIONS = "class_sections"


class EventAudience(StrEnum):
    PRIVATE = "private"
    PUBLIC = "public"
    STAFF = "staff"
    ROLES = "roles"
    STUDENTS = "students"
    CLASS_SECTIONS = "class_sections"


# --- Annual calendar -------------------------------------------------------------------------


class CalendarHolidayType(IdMixin, TimestampMixin, SoftDeleteMixin, Base):
    __tablename__ = "calendar_holiday_types"
    __table_args__ = (
        Index(
            "uq_calendar_holiday_types_name_lower",
            func.lower(text("name")),
            unique=True,
            postgresql_where=text("deleted_at IS NULL"),
        ),
    )

    name: Mapped[str] = mapped_column(String(100))
    color: Mapped[str] = mapped_column(String(7), default="#16a34a")
    # Entries of this type are school days off: they create attendance holidays.
    counts_as_holiday: Mapped[bool] = mapped_column(
        Boolean, default=False, server_default=text("false")
    )
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, server_default=text("true"))
    sort_order: Mapped[int] = mapped_column(Integer, default=0, server_default=text("0"))


class CalendarAnnualEntry(IdMixin, TimestampMixin, SoftDeleteMixin, Base):
    __tablename__ = "calendar_annual_entries"
    __table_args__ = (
        CheckConstraint("start_date <= end_date", name="dates_ordered"),
        Index("ix_calendar_annual_entries_range", "start_date", "end_date"),
    )

    academic_year_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("academic_years.id", ondelete="RESTRICT"), index=True
    )
    holiday_type_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("calendar_holiday_types.id", ondelete="RESTRICT"), index=True
    )
    title: Mapped[str] = mapped_column(String(150))
    description: Mapped[str | None] = mapped_column(Text)
    start_date: Mapped[date] = mapped_column(Date)
    end_date: Mapped[date] = mapped_column(Date)
    audience: Mapped[EntryAudience] = mapped_column(
        str_enum(EntryAudience, "calendar_entry_audience"), default=EntryAudience.SCHOOL
    )
    # Shown on the public website's annual calendar (front CMS).
    is_public: Mapped[bool] = mapped_column(Boolean, default=False, server_default=text("false"))
    created_by_user_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("users.id", ondelete="RESTRICT")
    )


class CalendarAnnualEntryClassSection(IdMixin, TimestampMixin, Base):
    __tablename__ = "calendar_annual_entry_class_sections"
    __table_args__ = (UniqueConstraint("entry_id", "class_section_id"),)

    entry_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("calendar_annual_entries.id", ondelete="RESTRICT"), index=True
    )
    class_section_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("class_sections.id", ondelete="RESTRICT"), index=True
    )


class CalendarAnnualEntryHoliday(IdMixin, TimestampMixin, Base):
    """An ``attendance_holidays`` row created (owned) by an annual-calendar entry."""

    __tablename__ = "calendar_annual_entry_holidays"

    entry_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("calendar_annual_entries.id", ondelete="RESTRICT"), index=True
    )
    # No FK on purpose: the attendance module owns the row (see the module docstring).
    attendance_holiday_id: Mapped[int] = mapped_column(BigInteger, unique=True)
    date: Mapped[date] = mapped_column(Date)
    class_section_id: Mapped[int | None] = mapped_column(BigInteger)


# --- Calendar & to-do ------------------------------------------------------------------------


class CalendarEvent(IdMixin, TimestampMixin, SoftDeleteMixin, Base):
    __tablename__ = "calendar_events"
    __table_args__ = (
        CheckConstraint("start_date <= end_date", name="dates_ordered"),
        CheckConstraint("(start_time IS NULL) = (end_time IS NULL)", name="times_paired"),
        CheckConstraint(
            "start_time IS NULL OR start_date < end_date OR start_time <= end_time",
            name="times_ordered",
        ),
        Index("ix_calendar_events_range", "start_date", "end_date"),
    )

    title: Mapped[str] = mapped_column(String(200))
    description: Mapped[str | None] = mapped_column(Text)
    start_date: Mapped[date] = mapped_column(Date)
    end_date: Mapped[date] = mapped_column(Date)
    # Both NULL = all-day event.
    start_time: Mapped[time | None] = mapped_column(Time)
    end_time: Mapped[time | None] = mapped_column(Time)
    color: Mapped[str] = mapped_column(String(7), default="#2563eb")
    audience: Mapped[EventAudience] = mapped_column(
        str_enum(EventAudience, "calendar_event_audience"), default=EventAudience.PRIVATE
    )
    created_by_user_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("users.id", ondelete="RESTRICT"), index=True
    )


class CalendarEventRole(IdMixin, TimestampMixin, Base):
    __tablename__ = "calendar_event_roles"
    __table_args__ = (UniqueConstraint("event_id", "role_id"),)

    event_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("calendar_events.id", ondelete="RESTRICT"), index=True
    )
    role_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("roles.id", ondelete="RESTRICT"), index=True
    )


class CalendarEventClassSection(IdMixin, TimestampMixin, Base):
    __tablename__ = "calendar_event_class_sections"
    __table_args__ = (UniqueConstraint("event_id", "class_section_id"),)

    event_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("calendar_events.id", ondelete="RESTRICT"), index=True
    )
    class_section_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("class_sections.id", ondelete="RESTRICT"), index=True
    )


class CalendarTodo(IdMixin, TimestampMixin, Base):
    """A personal to-do (staff, student or parent account); only its owner sees it."""

    __tablename__ = "calendar_todos"
    __table_args__ = (Index("ix_calendar_todos_user_due", "user_id", "due_date"),)

    user_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("users.id", ondelete="RESTRICT"), index=True
    )
    title: Mapped[str] = mapped_column(String(200))
    due_date: Mapped[date] = mapped_column(Date)
    is_done: Mapped[bool] = mapped_column(Boolean, default=False, server_default=text("false"))
    done_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
