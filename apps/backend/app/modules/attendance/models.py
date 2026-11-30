"""Student attendance: types, daily/period records, holidays, per-section settings,
biometric devices + punch log, and student leave requests.

Design notes (vs legacy ``attendence_type`` / ``student_attendences`` /
``student_subject_attendances`` / ``student_applyleave`` / ``biometric_device_data``):

- Attendance types are configurable rows. ``counts_as_present`` + ``present_weight`` decide how
  a type counts in percentages (half day = 0.5, not a full day as in legacy); ``is_holiday``
  types are excluded from working days. ``code`` of the system types (present, absent, leave,
  holiday) is fixed because the auto-absent job, leave approval and biometric punches use them.
- One record per (enrollment, date, period): ``period_id`` is NULL for daily attendance.
  The unique constraint is ``NULLS NOT DISTINCT`` so daily records are unique too (legacy only
  enforced this in PHP).
- ``period_id`` is the academics module's timetable period id (no FK: the timetable belongs to
  another module and deleting a period must never delete attendance history, legacy quirk #4).
"""

from __future__ import annotations

from datetime import date, datetime, time
from decimal import Decimal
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
    Numeric,
    String,
    Text,
    Time,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base, IdMixin, SoftDeleteMixin, TimestampMixin, str_enum


class AttendanceSource(StrEnum):
    MANUAL = "manual"
    AUTO_ABSENT = "auto_absent"
    BIOMETRIC = "biometric"
    LEAVE = "leave"


class LeaveStatus(StrEnum):
    PENDING = "pending"
    APPROVED = "approved"
    REJECTED = "rejected"
    CANCELLED = "cancelled"


class PunchStatus(StrEnum):
    APPLIED = "applied"
    UPDATED = "updated"
    IGNORED = "ignored"
    UNKNOWN_USER = "unknown_user"
    NOT_ENROLLED = "not_enrolled"
    NON_WORKING_DAY = "non_working_day"


class PunchDirection(StrEnum):
    IN = "in"
    OUT = "out"
    UNKNOWN = "unknown"


class AttendanceType(IdMixin, TimestampMixin, Base):
    __tablename__ = "attendance_types"
    __table_args__ = (
        CheckConstraint("present_weight > 0 AND present_weight <= 1", name="weight_range"),
        Index("uq_attendance_types_code_lower", func.lower(text("code")), unique=True),
    )

    code: Mapped[str] = mapped_column(String(32))
    name: Mapped[str] = mapped_column(String(100))
    short_code: Mapped[str] = mapped_column(String(4))
    counts_as_present: Mapped[bool] = mapped_column(Boolean, default=False)
    # Fraction of a present day (only used when counts_as_present), e.g. half day = 0.50.
    present_weight: Mapped[Decimal] = mapped_column(
        Numeric(3, 2), default=Decimal("1.00"), server_default=text("1.00")
    )
    # Holiday-like types are excluded from working days in percentages.
    is_holiday: Mapped[bool] = mapped_column(Boolean, default=False, server_default=text("false"))
    is_system: Mapped[bool] = mapped_column(Boolean, default=False, server_default=text("false"))
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, server_default=text("true"))
    sort_order: Mapped[int] = mapped_column(Integer, default=0, server_default=text("0"))


class AttendanceHoliday(IdMixin, TimestampMixin, Base):
    """A non-working day, school-wide (``class_section_id`` NULL) or for one class-section."""

    __tablename__ = "attendance_holidays"
    __table_args__ = (
        UniqueConstraint("date", "class_section_id", postgresql_nulls_not_distinct=True),
    )

    date: Mapped[date] = mapped_column(Date, index=True)
    name: Mapped[str] = mapped_column(String(150))
    class_section_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("class_sections.id", ondelete="RESTRICT"), index=True
    )


class AttendanceClassSectionSetting(IdMixin, TimestampMixin, Base):
    """Per class-section knobs: auto-absent cut-off and the biometric "late after" time."""

    __tablename__ = "attendance_class_section_settings"

    class_section_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("class_sections.id", ondelete="RESTRICT"), unique=True
    )
    # Auto-absent runs for this section once local time >= cutoff_time (NULL = disabled).
    cutoff_time: Mapped[time | None] = mapped_column(Time)
    # A biometric first punch after this local time is recorded as "late" (NULL = never).
    late_after: Mapped[time | None] = mapped_column(Time)


class StudentLeaveRequest(IdMixin, TimestampMixin, Base):
    __tablename__ = "student_leave_requests"
    __table_args__ = (CheckConstraint("from_date <= to_date", name="dates_ordered"),)

    enrollment_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("enrollments.id", ondelete="RESTRICT"), index=True
    )
    from_date: Mapped[date] = mapped_column(Date)
    to_date: Mapped[date] = mapped_column(Date)
    reason: Mapped[str] = mapped_column(Text)
    document_file_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("files.id", ondelete="RESTRICT")
    )
    status: Mapped[LeaveStatus] = mapped_column(
        str_enum(LeaveStatus, "student_leave_status"), default=LeaveStatus.PENDING, index=True
    )
    applied_by_user_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("users.id", ondelete="RESTRICT")
    )
    reviewed_by_user_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("users.id", ondelete="RESTRICT")
    )
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    review_note: Mapped[str | None] = mapped_column(Text)


class StudentAttendance(IdMixin, TimestampMixin, Base):
    __tablename__ = "student_attendances"
    __table_args__ = (
        UniqueConstraint("enrollment_id", "date", "period_id", postgresql_nulls_not_distinct=True),
        Index("ix_student_attendances_section_date", "class_section_id", "date"),
    )

    enrollment_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("enrollments.id", ondelete="RESTRICT"), index=True
    )
    # Class-section at the time of marking (reports stay correct after a section change).
    class_section_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("class_sections.id", ondelete="RESTRICT")
    )
    date: Mapped[date] = mapped_column(Date, index=True)
    period_id: Mapped[int | None] = mapped_column(BigInteger)
    subject_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("subjects.id", ondelete="RESTRICT"), index=True
    )
    period_label: Mapped[str | None] = mapped_column(String(50))
    attendance_type_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("attendance_types.id", ondelete="RESTRICT"), index=True
    )
    remark: Mapped[str | None] = mapped_column(String(255))
    in_time: Mapped[time | None] = mapped_column(Time)
    out_time: Mapped[time | None] = mapped_column(Time)
    source: Mapped[AttendanceSource] = mapped_column(
        str_enum(AttendanceSource, "attendance_source"), default=AttendanceSource.MANUAL
    )
    leave_request_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("student_leave_requests.id", ondelete="RESTRICT"), index=True
    )
    marked_by_user_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("users.id", ondelete="RESTRICT")
    )


class AttendanceDevice(IdMixin, TimestampMixin, SoftDeleteMixin, Base):
    """A biometric / RFID device allowed to push punches.

    The per-device secret is never stored: it is derived as
    ``HMAC(SECRET_KEY, "attendance-device:<id>:<secret_salt>")`` and shown once on create /
    rotate. Rotating replaces the salt, which invalidates the old secret.
    """

    __tablename__ = "attendance_devices"
    __table_args__ = (
        Index(
            "uq_attendance_devices_serial",
            func.lower(text("serial_number")),
            unique=True,
            postgresql_where=text("deleted_at IS NULL"),
        ),
    )

    name: Mapped[str] = mapped_column(String(100))
    serial_number: Mapped[str] = mapped_column(String(100))
    location: Mapped[str | None] = mapped_column(String(150))
    secret_salt: Mapped[str] = mapped_column(String(64))
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, server_default=text("true"))
    last_seen_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class AttendanceDevicePunch(IdMixin, TimestampMixin, Base):
    """Raw punch log (legacy ``biometric_device_data``). Idempotent on (device, punch_id)."""

    __tablename__ = "attendance_device_punches"
    __table_args__ = (UniqueConstraint("device_id", "punch_id"),)

    device_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("attendance_devices.id", ondelete="RESTRICT"), index=True
    )
    punch_id: Mapped[str] = mapped_column(String(100))
    user_code: Mapped[str] = mapped_column(String(100), index=True)
    punched_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    direction: Mapped[PunchDirection] = mapped_column(
        str_enum(PunchDirection, "punch_direction"), default=PunchDirection.UNKNOWN
    )
    status: Mapped[PunchStatus] = mapped_column(str_enum(PunchStatus, "punch_status"))
    enrollment_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("enrollments.id", ondelete="RESTRICT")
    )
    attendance_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("student_attendances.id", ondelete="RESTRICT")
    )
    payload: Mapped[dict[str, object]] = mapped_column(JSONB, default=dict)
