"""Hostel: hostels, room types, rooms, student bed allocations per academic year (history kept,
never deleted) and optional hostel fees billed through the fees module.

Design notes (vs legacy ``hostel`` / ``hostel_rooms`` / ``students.hostel_room_id``):
- An allocation is a row of its own, per academic year (legacy stored one room on the student,
  across years, without a foreign key). Vacating sets the end date (status ``vacated``); a room
  transfer closes the row (status ``transferred``) and opens a new one.
- Beds are enforced: a room never holds more current allocations than ``beds``.
- Hostel fees are optional: the year's fee schedule lists periods (months or terms) with a due
  date and a fine rule; each period bills the room's ``cost_per_bed`` (a snapshot) on a fees
  invoice. ``hostel_fee_lines`` maps (enrollment, period) to the fees line.
- Every FK is ``ON DELETE RESTRICT``; masters are soft deleted and deletes are refused while the
  record is referenced.
"""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from enum import StrEnum
from typing import Any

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
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base, IdMixin, SoftDeleteMixin, TimestampMixin, str_enum

MONEY = Numeric(12, 2)


class HostelKind(StrEnum):
    BOYS = "boys"
    GIRLS = "girls"
    MIXED = "mixed"


class HostelAllocationStatus(StrEnum):
    """``active`` while open; otherwise why the row was closed."""

    ACTIVE = "active"
    VACATED = "vacated"
    TRANSFERRED = "transferred"


class Hostel(IdMixin, TimestampMixin, SoftDeleteMixin, Base):
    __tablename__ = "hostels"
    __table_args__ = (
        Index(
            "uq_hostels_name_lower",
            func.lower(text("name")),
            unique=True,
            postgresql_where=text("deleted_at IS NULL"),
        ),
        CheckConstraint("intake IS NULL OR intake >= 0", name="intake_non_negative"),
    )

    name: Mapped[str] = mapped_column(String(100))
    kind: Mapped[HostelKind] = mapped_column(str_enum(HostelKind, "hostel_kind"))
    address: Mapped[str | None] = mapped_column(Text)
    # Informational (legacy "intake"); beds per room are what is enforced.
    intake: Mapped[int | None] = mapped_column(Integer)
    warden_staff_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("staff.id", ondelete="RESTRICT"), index=True
    )
    phone: Mapped[str | None] = mapped_column(String(30))
    description: Mapped[str | None] = mapped_column(Text)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, server_default=text("true"))


class HostelRoomType(IdMixin, TimestampMixin, SoftDeleteMixin, Base):
    __tablename__ = "hostel_room_types"
    __table_args__ = (
        Index(
            "uq_hostel_room_types_name_lower",
            func.lower(text("name")),
            unique=True,
            postgresql_where=text("deleted_at IS NULL"),
        ),
    )

    name: Mapped[str] = mapped_column(String(100))
    description: Mapped[str | None] = mapped_column(Text)


class HostelRoom(IdMixin, TimestampMixin, SoftDeleteMixin, Base):
    __tablename__ = "hostel_rooms"
    __table_args__ = (
        Index(
            "uq_hostel_rooms_room_no_lower",
            "hostel_id",
            func.lower(text("room_no")),
            unique=True,
            postgresql_where=text("deleted_at IS NULL"),
        ),
        CheckConstraint("beds > 0", name="beds_positive"),
        CheckConstraint("cost_per_bed >= 0", name="cost_non_negative"),
    )

    hostel_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("hostels.id", ondelete="RESTRICT"), index=True
    )
    room_type_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("hostel_room_types.id", ondelete="RESTRICT"), index=True
    )
    room_no: Mapped[str] = mapped_column(String(30))
    floor: Mapped[str | None] = mapped_column(String(30))
    beds: Mapped[int] = mapped_column(Integer)
    # Charged per bed for each billing period of the year's hostel fee schedule.
    cost_per_bed: Mapped[Decimal] = mapped_column(MONEY, default=Decimal("0.00"))
    description: Mapped[str | None] = mapped_column(Text)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, server_default=text("true"))


class HostelAllocation(IdMixin, TimestampMixin, Base):
    """A student's bed in a room for a period of an academic year. Never deleted.

    Active on day D when ``start_date <= D`` and (``end_date`` is null or ``D <= end_date``).
    """

    __tablename__ = "hostel_allocations"
    __table_args__ = (
        Index(
            "uq_hostel_allocations_open",
            "enrollment_id",
            unique=True,
            postgresql_where=text("end_date IS NULL"),
        ),
        CheckConstraint("end_date IS NULL OR end_date >= start_date - 1", name="dates_ordered"),
        CheckConstraint("(status = 'active') = (end_date IS NULL)", name="status_matches_end_date"),
    )

    student_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("students.id", ondelete="RESTRICT"), index=True
    )
    enrollment_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("enrollments.id", ondelete="RESTRICT"), index=True
    )
    academic_year_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("academic_years.id", ondelete="RESTRICT"), index=True
    )
    room_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("hostel_rooms.id", ondelete="RESTRICT"), index=True
    )
    bed_label: Mapped[str | None] = mapped_column(String(20))
    start_date: Mapped[date] = mapped_column(Date)
    end_date: Mapped[date | None] = mapped_column(Date)
    status: Mapped[HostelAllocationStatus] = mapped_column(
        str_enum(HostelAllocationStatus, "hostel_allocation_status"),
        default=HostelAllocationStatus.ACTIVE,
        index=True,
    )
    note: Mapped[str | None] = mapped_column(Text)
    created_by_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("users.id", ondelete="RESTRICT")
    )
    ended_by_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("users.id", ondelete="RESTRICT")
    )
    ended_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class HostelFeePeriod(IdMixin, TimestampMixin, Base):
    """A billing period of the year's hostel fee schedule (a month or a term)."""

    __tablename__ = "hostel_fee_periods"
    __table_args__ = (UniqueConstraint("academic_year_id", "start_date"),)

    academic_year_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("academic_years.id", ondelete="RESTRICT"), index=True
    )
    label: Mapped[str] = mapped_column(String(50))
    # The period runs until the day before the next period starts (the last one to year end).
    start_date: Mapped[date] = mapped_column(Date)
    due_date: Mapped[date] = mapped_column(Date)
    fine_rule: Mapped[dict[str, Any]] = mapped_column(JSONB, default=lambda: {"kind": "none"})


class HostelFeeLine(IdMixin, TimestampMixin, Base):
    """Which fees invoice line bills a student's bed for one period."""

    __tablename__ = "hostel_fee_lines"
    __table_args__ = (
        UniqueConstraint("enrollment_id", "period_start"),
        CheckConstraint("amount > 0", name="amount_positive"),
    )

    enrollment_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("enrollments.id", ondelete="RESTRICT"), index=True
    )
    academic_year_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("academic_years.id", ondelete="RESTRICT"), index=True
    )
    student_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("students.id", ondelete="RESTRICT"), index=True
    )
    period_start: Mapped[date] = mapped_column(Date)
    allocation_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("hostel_allocations.id", ondelete="RESTRICT"), index=True
    )
    room_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("hostel_rooms.id", ondelete="RESTRICT")
    )
    amount: Mapped[Decimal] = mapped_column(MONEY)
    fee_invoice_line_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("fee_invoice_lines.id", ondelete="RESTRICT"), unique=True
    )
