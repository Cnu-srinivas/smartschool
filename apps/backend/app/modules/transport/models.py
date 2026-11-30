"""Transport: vehicles (+ documents), routes, pickup points, route stops, vehicles per route and
academic year, the transport fee master (month schedule + fee per pickup point and year),
student assignments per academic year (history kept, never deleted) and the fee lines billed
through the fees module.

Design notes (vs legacy ``transport_route`` / ``route_pickup_point`` / ``student_session``):
- Assignments are rows of their own (``transport_assignments``) with a start and an end date.
  A change of route, stop or vehicle closes the current row (status ``changed``) and opens a
  new one, so the history is kept; cancelling sets the end date (status ``cancelled``).
- The monthly fee is set per pickup point and academic year (``transport_pickup_point_fees``);
  the months billed and their due dates / fine rules are the year's schedule
  (``transport_fee_months``). Lines are **snapshots** on a fees invoice: editing the master
  never re-prices a line by itself, "Generate" re-syncs the untouched ones explicitly.
- ``transport_fee_lines`` maps (enrollment, month) to the fees line it billed. Lines with money
  on them (payments, discounts, fines) are never changed or deleted.
- Every FK is ``ON DELETE RESTRICT``; masters are soft deleted and deletes are refused while the
  record is referenced.
"""

from __future__ import annotations

from datetime import date, datetime, time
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
    SmallInteger,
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

MONEY = Numeric(12, 2)


class TransportAssignmentStatus(StrEnum):
    """``active`` while open; otherwise why the row was closed."""

    ACTIVE = "active"
    CHANGED = "changed"
    CANCELLED = "cancelled"


# --- Masters -----------------------------------------------------------------------------------


class TransportVehicle(IdMixin, TimestampMixin, SoftDeleteMixin, Base):
    __tablename__ = "transport_vehicles"
    __table_args__ = (
        Index(
            "uq_transport_vehicles_vehicle_no_lower",
            func.lower(text("vehicle_no")),
            unique=True,
            postgresql_where=text("deleted_at IS NULL"),
        ),
        CheckConstraint("capacity > 0", name="capacity_positive"),
    )

    vehicle_no: Mapped[str] = mapped_column(String(30))
    model: Mapped[str | None] = mapped_column(String(100))
    manufacture_year: Mapped[int | None] = mapped_column(SmallInteger)
    registration_no: Mapped[str | None] = mapped_column(String(50))
    chassis_no: Mapped[str | None] = mapped_column(String(50))
    capacity: Mapped[int] = mapped_column(Integer)
    driver_name: Mapped[str | None] = mapped_column(String(150))
    driver_licence: Mapped[str | None] = mapped_column(String(50))
    driver_phone: Mapped[str | None] = mapped_column(String(30))
    note: Mapped[str | None] = mapped_column(Text)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, server_default=text("true"))


class TransportVehicleDocument(IdMixin, TimestampMixin, SoftDeleteMixin, Base):
    """Registration, insurance, permits... stored through ``files`` (validated uploads)."""

    __tablename__ = "transport_vehicle_documents"

    vehicle_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("transport_vehicles.id", ondelete="RESTRICT"), index=True
    )
    title: Mapped[str] = mapped_column(String(150))
    file_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("files.id", ondelete="RESTRICT"))
    uploaded_by_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("users.id", ondelete="RESTRICT")
    )


class TransportRoute(IdMixin, TimestampMixin, SoftDeleteMixin, Base):
    __tablename__ = "transport_routes"
    __table_args__ = (
        Index(
            "uq_transport_routes_title_lower",
            func.lower(text("title")),
            unique=True,
            postgresql_where=text("deleted_at IS NULL"),
        ),
    )

    title: Mapped[str] = mapped_column(String(100))
    description: Mapped[str | None] = mapped_column(Text)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, server_default=text("true"))


class TransportPickupPoint(IdMixin, TimestampMixin, SoftDeleteMixin, Base):
    __tablename__ = "transport_pickup_points"
    __table_args__ = (
        Index(
            "uq_transport_pickup_points_name_lower",
            func.lower(text("name")),
            unique=True,
            postgresql_where=text("deleted_at IS NULL"),
        ),
        CheckConstraint("latitude IS NULL OR latitude BETWEEN -90 AND 90", name="latitude_range"),
        CheckConstraint(
            "longitude IS NULL OR longitude BETWEEN -180 AND 180", name="longitude_range"
        ),
    )

    name: Mapped[str] = mapped_column(String(150))
    address: Mapped[str | None] = mapped_column(Text)
    latitude: Mapped[Decimal | None] = mapped_column(Numeric(9, 6))
    longitude: Mapped[Decimal | None] = mapped_column(Numeric(9, 6))


class TransportRouteStop(IdMixin, TimestampMixin, Base):
    """A pickup point on a route (legacy ``route_pickup_point``), in stop order."""

    __tablename__ = "transport_route_stops"
    __table_args__ = (
        UniqueConstraint("route_id", "pickup_point_id"),
        CheckConstraint("stop_order > 0", name="stop_order_positive"),
        CheckConstraint("distance_km IS NULL OR distance_km >= 0", name="distance_non_negative"),
    )

    route_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("transport_routes.id", ondelete="RESTRICT"), index=True
    )
    pickup_point_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("transport_pickup_points.id", ondelete="RESTRICT"), index=True
    )
    stop_order: Mapped[int] = mapped_column(Integer)
    pickup_time: Mapped[time | None] = mapped_column(Time)
    drop_time: Mapped[time | None] = mapped_column(Time)
    distance_km: Mapped[Decimal | None] = mapped_column(Numeric(7, 2))


class TransportRouteVehicle(IdMixin, TimestampMixin, Base):
    """A vehicle serving a route in an academic year (legacy ``vehicle_routes``)."""

    __tablename__ = "transport_route_vehicles"
    __table_args__ = (UniqueConstraint("academic_year_id", "route_id", "vehicle_id"),)

    academic_year_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("academic_years.id", ondelete="RESTRICT"), index=True
    )
    route_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("transport_routes.id", ondelete="RESTRICT"), index=True
    )
    vehicle_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("transport_vehicles.id", ondelete="RESTRICT"), index=True
    )


# --- Fee master --------------------------------------------------------------------------------


class TransportFeeMonth(IdMixin, TimestampMixin, Base):
    """A billed month of an academic year with its due date and fine rule."""

    __tablename__ = "transport_fee_months"
    __table_args__ = (
        UniqueConstraint("academic_year_id", "month"),
        CheckConstraint("EXTRACT(DAY FROM month) = 1", name="month_first_day"),
    )

    academic_year_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("academic_years.id", ondelete="RESTRICT"), index=True
    )
    # First day of the month billed.
    month: Mapped[date] = mapped_column(Date)
    due_date: Mapped[date] = mapped_column(Date)
    # fees.schemas.FineRule: {"kind": "none"|"fixed"|"percentage"|"per_day", ...}
    fine_rule: Mapped[dict[str, Any]] = mapped_column(JSONB, default=lambda: {"kind": "none"})


class TransportPickupPointFee(IdMixin, TimestampMixin, Base):
    """Monthly transport fee of a pickup point for an academic year."""

    __tablename__ = "transport_pickup_point_fees"
    __table_args__ = (
        UniqueConstraint("academic_year_id", "pickup_point_id"),
        CheckConstraint("amount > 0", name="amount_positive"),
    )

    academic_year_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("academic_years.id", ondelete="RESTRICT"), index=True
    )
    pickup_point_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("transport_pickup_points.id", ondelete="RESTRICT"), index=True
    )
    amount: Mapped[Decimal] = mapped_column(MONEY)


# --- Students ----------------------------------------------------------------------------------


class TransportAssignment(IdMixin, TimestampMixin, Base):
    """A student's transport for a period of an academic year. Never deleted.

    Active on day D when ``start_date <= D`` and (``end_date`` is null or ``D <= end_date``).
    A row closed on or before its start (``end_date = start_date - 1``) was never active.
    """

    __tablename__ = "transport_assignments"
    __table_args__ = (
        Index(
            "uq_transport_assignments_open",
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
    route_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("transport_routes.id", ondelete="RESTRICT"), index=True
    )
    pickup_point_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("transport_pickup_points.id", ondelete="RESTRICT"), index=True
    )
    vehicle_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("transport_vehicles.id", ondelete="RESTRICT"), index=True
    )
    start_date: Mapped[date] = mapped_column(Date)
    end_date: Mapped[date | None] = mapped_column(Date)
    status: Mapped[TransportAssignmentStatus] = mapped_column(
        str_enum(TransportAssignmentStatus, "transport_assignment_status"),
        default=TransportAssignmentStatus.ACTIVE,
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


class TransportFeeLine(IdMixin, TimestampMixin, Base):
    """Which fees invoice line bills a student's transport for one month."""

    __tablename__ = "transport_fee_lines"
    __table_args__ = (
        UniqueConstraint("enrollment_id", "month"),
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
    month: Mapped[date] = mapped_column(Date)
    assignment_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("transport_assignments.id", ondelete="RESTRICT"), index=True
    )
    pickup_point_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("transport_pickup_points.id", ondelete="RESTRICT")
    )
    # Snapshot of what was billed (the fees line is the source of truth for money).
    amount: Mapped[Decimal] = mapped_column(MONEY)
    fee_invoice_line_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("fee_invoice_lines.id", ondelete="RESTRICT"), unique=True
    )
