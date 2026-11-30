"""HR tables. The staff master itself (``staff``, ``departments``, ``designations``) is the
shared model in ``app.modules.core_staff``; everything here hangs off it.

Deletes: business rows are soft deleted or refused while referenced (``ON DELETE RESTRICT``).
The only ``CASCADE`` is ``payslip_lines -> payslips`` (lines are owned by their payslip and
only draft payslips can be deleted).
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
    Numeric,
    SmallInteger,
    String,
    Text,
    Time,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.db import Base, IdMixin, SoftDeleteMixin, TimestampMixin, str_enum

# --- Staff directory extras -------------------------------------------------------------------


class StaffStatusAction(StrEnum):
    DISABLED = "disabled"
    ENABLED = "enabled"


class StaffDocument(IdMixin, TimestampMixin, SoftDeleteMixin, Base):
    __tablename__ = "staff_documents"

    staff_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("staff.id", ondelete="RESTRICT"), index=True
    )
    title: Mapped[str] = mapped_column(String(150))
    file_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("files.id", ondelete="RESTRICT"))
    uploaded_by_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("users.id", ondelete="RESTRICT")
    )


class StaffTimelineEntry(IdMixin, TimestampMixin, SoftDeleteMixin, Base):
    __tablename__ = "staff_timeline_entries"

    staff_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("staff.id", ondelete="RESTRICT"), index=True
    )
    title: Mapped[str] = mapped_column(String(200))
    entry_date: Mapped[date] = mapped_column(Date)
    description: Mapped[str | None] = mapped_column(Text)
    file_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("files.id", ondelete="RESTRICT")
    )
    # Legacy staff_timeline.status = 'yes': the staff member can see the entry.
    visible_to_staff: Mapped[bool] = mapped_column(
        Boolean, default=False, server_default=text("false")
    )
    created_by_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("users.id", ondelete="RESTRICT")
    )


class StaffStatusChange(IdMixin, TimestampMixin, Base):
    """History of disable/enable actions (reason + effective date), newest last."""

    __tablename__ = "staff_status_changes"

    staff_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("staff.id", ondelete="RESTRICT"), index=True
    )
    action: Mapped[StaffStatusAction] = mapped_column(
        str_enum(StaffStatusAction, "staff_status_action")
    )
    effective_date: Mapped[date] = mapped_column(Date)
    reason: Mapped[str | None] = mapped_column(Text)
    actor_user_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("users.id", ondelete="RESTRICT")
    )


# --- Staff attendance -------------------------------------------------------------------------


class AttendanceCategory(StrEnum):
    """How an attendance type counts in reports."""

    PRESENT = "present"
    LATE = "late"
    ABSENT = "absent"
    HALF_DAY = "half_day"
    HOLIDAY = "holiday"
    LEAVE = "leave"


class StaffAttendanceType(IdMixin, TimestampMixin, Base):
    __tablename__ = "staff_attendance_types"
    __table_args__ = (
        Index("uq_staff_attendance_types_code", "code", unique=True),
        Index("uq_staff_attendance_types_name_lower", func.lower(text("name")), unique=True),
    )

    name: Mapped[str] = mapped_column(String(50))
    code: Mapped[str] = mapped_column(String(10))
    category: Mapped[AttendanceCategory] = mapped_column(
        str_enum(AttendanceCategory, "staff_attendance_category")
    )
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, server_default=text("true"))
    sort_order: Mapped[int] = mapped_column(SmallInteger, default=0, server_default=text("0"))


class StaffAttendance(IdMixin, TimestampMixin, Base):
    __tablename__ = "staff_attendance"
    __table_args__ = (UniqueConstraint("staff_id", "attendance_date"),)

    staff_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("staff.id", ondelete="RESTRICT"), index=True
    )
    attendance_date: Mapped[date] = mapped_column(Date, index=True)
    attendance_type_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("staff_attendance_types.id", ondelete="RESTRICT"), index=True
    )
    in_time: Mapped[time | None] = mapped_column(Time)
    out_time: Mapped[time | None] = mapped_column(Time)
    remark: Mapped[str | None] = mapped_column(String(255))
    marked_by_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("users.id", ondelete="RESTRICT")
    )


# --- Leave ------------------------------------------------------------------------------------


class LeaveStatus(StrEnum):
    PENDING = "pending"
    APPROVED = "approved"
    REJECTED = "rejected"
    CANCELLED = "cancelled"


class LeaveType(IdMixin, TimestampMixin, SoftDeleteMixin, Base):
    __tablename__ = "staff_leave_types"
    __table_args__ = (
        Index(
            "uq_staff_leave_types_name_lower",
            func.lower(text("name")),
            unique=True,
            postgresql_where=text("deleted_at IS NULL"),
        ),
    )

    name: Mapped[str] = mapped_column(String(100))
    # Unpaid leave (leave without pay) is deducted in payroll and needs no allocation.
    is_paid: Mapped[bool] = mapped_column(Boolean, default=True, server_default=text("true"))
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, server_default=text("true"))


class LeaveAllocation(IdMixin, TimestampMixin, Base):
    """Days of a leave type per academic year, for one staff member or as a role default.

    A staff-specific row overrides the default of the staff member's login role.
    """

    __tablename__ = "staff_leave_allocations"
    __table_args__ = (
        CheckConstraint("(staff_id IS NULL) <> (role_id IS NULL)", name="staff_xor_role"),
        CheckConstraint("days >= 0", name="days_non_negative"),
        Index(
            "uq_staff_leave_allocations_staff",
            "academic_year_id",
            "leave_type_id",
            "staff_id",
            unique=True,
            postgresql_where=text("staff_id IS NOT NULL"),
        ),
        Index(
            "uq_staff_leave_allocations_role",
            "academic_year_id",
            "leave_type_id",
            "role_id",
            unique=True,
            postgresql_where=text("role_id IS NOT NULL"),
        ),
    )

    academic_year_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("academic_years.id", ondelete="RESTRICT"), index=True
    )
    leave_type_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("staff_leave_types.id", ondelete="RESTRICT"), index=True
    )
    staff_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("staff.id", ondelete="RESTRICT"), index=True
    )
    role_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("roles.id", ondelete="RESTRICT"), index=True
    )
    days: Mapped[Decimal] = mapped_column(Numeric(5, 1))

    leave_type: Mapped[LeaveType] = relationship(lazy="selectin")


class LeaveRequest(IdMixin, TimestampMixin, Base):
    __tablename__ = "staff_leave_requests"
    __table_args__ = (
        CheckConstraint("end_date >= start_date", name="dates_ordered"),
        CheckConstraint("days > 0", name="days_positive"),
        Index("ix_staff_leave_requests_staff_dates", "staff_id", "start_date", "end_date"),
    )

    staff_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("staff.id", ondelete="RESTRICT"), index=True
    )
    leave_type_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("staff_leave_types.id", ondelete="RESTRICT"), index=True
    )
    academic_year_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("academic_years.id", ondelete="RESTRICT"), index=True
    )
    start_date: Mapped[date] = mapped_column(Date)
    end_date: Mapped[date] = mapped_column(Date)
    # Working days (weekends from HR settings excluded), computed by the server.
    days: Mapped[Decimal] = mapped_column(Numeric(5, 1))
    reason: Mapped[str | None] = mapped_column(Text)
    status: Mapped[LeaveStatus] = mapped_column(
        str_enum(LeaveStatus, "staff_leave_status"), default=LeaveStatus.PENDING, index=True
    )
    decision_note: Mapped[str | None] = mapped_column(Text)
    decided_by_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("users.id", ondelete="RESTRICT")
    )
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    applied_by_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("users.id", ondelete="RESTRICT")
    )
    attachment_file_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("files.id", ondelete="RESTRICT")
    )

    leave_type: Mapped[LeaveType] = relationship(lazy="selectin")


# --- Payroll ----------------------------------------------------------------------------------


class ComponentKind(StrEnum):
    EARNING = "earning"
    DEDUCTION = "deduction"


class CalcType(StrEnum):
    FIXED = "fixed"
    PERCENT_OF_BASIC = "percent_of_basic"


class PayslipStatus(StrEnum):
    DRAFT = "draft"
    FINALIZED = "finalized"
    PAID = "paid"


class PaymentMethod(StrEnum):
    CASH = "cash"
    CHEQUE = "cheque"
    BANK_TRANSFER = "bank_transfer"
    ONLINE = "online"


class SalaryComponent(IdMixin, TimestampMixin, Base):
    """One earning/deduction line of a staff member's salary structure."""

    __tablename__ = "salary_components"
    __table_args__ = (CheckConstraint("value >= 0", name="value_non_negative"),)

    staff_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("staff.id", ondelete="RESTRICT"), index=True
    )
    name: Mapped[str] = mapped_column(String(100))
    kind: Mapped[ComponentKind] = mapped_column(str_enum(ComponentKind, "salary_component_kind"))
    calc_type: Mapped[CalcType] = mapped_column(str_enum(CalcType, "salary_calc_type"))
    # Amount for FIXED, percentage (e.g. 12.50) for PERCENT_OF_BASIC.
    value: Mapped[Decimal] = mapped_column(Numeric(12, 2))
    sort_order: Mapped[int] = mapped_column(SmallInteger, default=0, server_default=text("0"))


class Payslip(IdMixin, TimestampMixin, Base):
    __tablename__ = "payslips"
    __table_args__ = (
        UniqueConstraint("staff_id", "year", "month"),
        CheckConstraint("month BETWEEN 1 AND 12", name="month_range"),
        Index("ix_payslips_period", "year", "month"),
    )

    staff_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("staff.id", ondelete="RESTRICT"), index=True
    )
    year: Mapped[int] = mapped_column(SmallInteger)
    month: Mapped[int] = mapped_column(SmallInteger)
    status: Mapped[PayslipStatus] = mapped_column(
        str_enum(PayslipStatus, "payslip_status"), default=PayslipStatus.DRAFT, index=True
    )

    # Snapshot of the staff record at generation time (payslips must not change later).
    staff_name: Mapped[str] = mapped_column(String(210))
    employee_id: Mapped[str] = mapped_column(String(50))
    department_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("departments.id", ondelete="RESTRICT"), index=True
    )
    department_name: Mapped[str | None] = mapped_column(String(100))
    designation_name: Mapped[str | None] = mapped_column(String(100))

    # All amounts computed on the server (payroll_calc.compute_payslip).
    basic: Mapped[Decimal] = mapped_column(Numeric(12, 2))
    total_earnings: Mapped[Decimal] = mapped_column(Numeric(12, 2))
    gross: Mapped[Decimal] = mapped_column(Numeric(12, 2))
    working_days: Mapped[int] = mapped_column(SmallInteger)
    lwp_days: Mapped[Decimal] = mapped_column(Numeric(5, 1))
    lwp_deduction: Mapped[Decimal] = mapped_column(Numeric(12, 2))
    total_other_deductions: Mapped[Decimal] = mapped_column(Numeric(12, 2))
    tax_percent: Mapped[Decimal] = mapped_column(Numeric(5, 2))
    tax: Mapped[Decimal] = mapped_column(Numeric(12, 2))
    total_deductions: Mapped[Decimal] = mapped_column(Numeric(12, 2))
    net: Mapped[Decimal] = mapped_column(Numeric(12, 2))

    generated_by_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("users.id", ondelete="RESTRICT")
    )
    finalized_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    finalized_by_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("users.id", ondelete="RESTRICT")
    )
    paid_on: Mapped[date | None] = mapped_column(Date)
    payment_method: Mapped[PaymentMethod | None] = mapped_column(
        str_enum(PaymentMethod, "payslip_payment_method")
    )
    payment_reference: Mapped[str | None] = mapped_column(String(100))
    payment_note: Mapped[str | None] = mapped_column(Text)
    paid_by_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("users.id", ondelete="RESTRICT")
    )
    # The salary expense posted to the finance ledger when the payslip was paid (cleared,
    # and the expense voided, when the payment is reverted). Unique: one expense per payslip.
    expense_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("expenses.id", ondelete="RESTRICT"), unique=True
    )

    lines: Mapped[list[PayslipLine]] = relationship(
        lazy="selectin",
        order_by="PayslipLine.sort_order, PayslipLine.id",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )


class PayslipLine(IdMixin, TimestampMixin, Base):
    __tablename__ = "payslip_lines"

    payslip_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("payslips.id", ondelete="CASCADE"), index=True
    )
    name: Mapped[str] = mapped_column(String(100))
    kind: Mapped[ComponentKind] = mapped_column(str_enum(ComponentKind, "payslip_line_kind"))
    calc_type: Mapped[CalcType] = mapped_column(str_enum(CalcType, "payslip_line_calc_type"))
    rate: Mapped[Decimal] = mapped_column(Numeric(12, 2))
    amount: Mapped[Decimal] = mapped_column(Numeric(12, 2))
    sort_order: Mapped[int] = mapped_column(SmallInteger, default=0, server_default=text("0"))
