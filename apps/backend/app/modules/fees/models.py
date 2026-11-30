"""Fees: setup (types, groups, structures, discounts), invoices, payments and allocations.

Design notes (vs legacy ``fee_groups_feetype`` / ``student_fees_deposite.amount_detail``):
- A fee structure is a fee group priced for one academic year and one class (or one
  class-section). Its lines hold the amount, due date and a typed fine rule (JSONB validated
  by ``FineRule`` in ``schemas.py``).
- Assigning a structure to an enrolled student creates a ``fee_invoice`` whose lines are a
  **snapshot** of the structure lines. Editing the structure later never changes what a
  student owes; ``POST /fee-invoices/{id}/resync`` explicitly refreshes unpaid lines.
- Every payment is one ``fee_payments`` row with a gap-free receipt number per academic year,
  and ``fee_payment_allocations`` rows that say which invoice lines it settles. Payments are
  never deleted: they are reversed with a reason.
- ``fee_invoice_lines.paid_amount`` / ``discount_amount`` / ``carried_forward_amount`` are
  denormalised running totals maintained in the same transaction as the allocation /
  discount rows, under ``SELECT ... FOR UPDATE`` on the lines.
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
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.db import Base, IdMixin, SoftDeleteMixin, TimestampMixin, str_enum

MONEY = Numeric(12, 2)
ZERO = Decimal("0.00")


class DiscountKind(StrEnum):
    FIXED = "fixed"
    PERCENTAGE = "percentage"


class InvoiceKind(StrEnum):
    REGULAR = "regular"
    OPENING_BALANCE = "opening_balance"


class InvoiceStatus(StrEnum):
    ACTIVE = "active"
    CANCELLED = "cancelled"


class LineKind(StrEnum):
    FEE = "fee"
    FINE = "fine"
    OPENING_BALANCE = "opening_balance"


class PaymentMethod(StrEnum):
    CASH = "cash"
    CHEQUE = "cheque"
    BANK_TRANSFER = "bank_transfer"
    CARD = "card"
    ONLINE = "online"
    UPI = "upi"


class PaymentStatus(StrEnum):
    COMPLETED = "completed"
    REVERSED = "reversed"


class PaymentSource(StrEnum):
    COUNTER = "counter"
    ONLINE = "online"
    OFFLINE = "offline"


class OfflineStatus(StrEnum):
    PENDING = "pending"
    APPROVED = "approved"
    REJECTED = "rejected"


class ReminderKind(StrEnum):
    BEFORE = "before"
    AFTER = "after"


# --- Setup -----------------------------------------------------------------------------------


class FeeType(IdMixin, TimestampMixin, SoftDeleteMixin, Base):
    __tablename__ = "fee_types"
    __table_args__ = (
        Index(
            "uq_fee_types_code_lower",
            func.lower(text("code")),
            unique=True,
            postgresql_where=text("deleted_at IS NULL"),
        ),
    )

    name: Mapped[str] = mapped_column(String(100))
    code: Mapped[str] = mapped_column(String(30))
    description: Mapped[str | None] = mapped_column(Text)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, server_default=text("true"))


class FeeGroup(IdMixin, TimestampMixin, SoftDeleteMixin, Base):
    __tablename__ = "fee_groups"
    __table_args__ = (
        Index(
            "uq_fee_groups_name_lower",
            func.lower(text("name")),
            unique=True,
            postgresql_where=text("deleted_at IS NULL"),
        ),
    )

    name: Mapped[str] = mapped_column(String(100))
    description: Mapped[str | None] = mapped_column(Text)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, server_default=text("true"))


class FeeStructure(IdMixin, TimestampMixin, SoftDeleteMixin, Base):
    """A fee group priced for one academic year and one class or class-section."""

    __tablename__ = "fee_structures"
    __table_args__ = (
        CheckConstraint(
            "(class_id IS NOT NULL) <> (class_section_id IS NOT NULL)", name="one_target"
        ),
        Index(
            "uq_fee_structures_class",
            "fee_group_id",
            "academic_year_id",
            "class_id",
            unique=True,
            postgresql_where=text("deleted_at IS NULL AND class_id IS NOT NULL"),
        ),
        Index(
            "uq_fee_structures_class_section",
            "fee_group_id",
            "academic_year_id",
            "class_section_id",
            unique=True,
            postgresql_where=text("deleted_at IS NULL AND class_section_id IS NOT NULL"),
        ),
    )

    fee_group_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("fee_groups.id", ondelete="RESTRICT"), index=True
    )
    academic_year_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("academic_years.id", ondelete="RESTRICT"), index=True
    )
    class_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("classes.id", ondelete="RESTRICT"), index=True
    )
    class_section_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("class_sections.id", ondelete="RESTRICT"), index=True
    )
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, server_default=text("true"))

    lines: Mapped[list[FeeStructureLine]] = relationship(
        lazy="selectin", order_by="FeeStructureLine.due_date, FeeStructureLine.id"
    )


class FeeStructureLine(IdMixin, TimestampMixin, Base):
    __tablename__ = "fee_structure_lines"
    __table_args__ = (
        UniqueConstraint("fee_structure_id", "fee_type_id"),
        CheckConstraint("amount > 0", name="amount_positive"),
    )

    fee_structure_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("fee_structures.id", ondelete="CASCADE"), index=True
    )
    fee_type_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("fee_types.id", ondelete="RESTRICT"), index=True
    )
    amount: Mapped[Decimal] = mapped_column(MONEY)
    due_date: Mapped[date] = mapped_column(Date)
    # FineRule (schemas.py): {"kind": "none"|"fixed"|"percentage"|"per_day", ...}
    fine_rule: Mapped[dict[str, Any]] = mapped_column(JSONB, default=lambda: {"kind": "none"})


class FeeDiscount(IdMixin, TimestampMixin, SoftDeleteMixin, Base):
    __tablename__ = "fee_discounts"
    __table_args__ = (
        Index(
            "uq_fee_discounts_code_lower",
            func.lower(text("code")),
            unique=True,
            postgresql_where=text("deleted_at IS NULL"),
        ),
        CheckConstraint("value > 0", name="value_positive"),
        CheckConstraint("kind <> 'percentage' OR value <= 100", name="percent_max"),
        CheckConstraint(
            "valid_from IS NULL OR valid_until IS NULL OR valid_from <= valid_until",
            name="valid_range",
        ),
        CheckConstraint("max_uses IS NULL OR max_uses > 0", name="max_uses_positive"),
    )

    name: Mapped[str] = mapped_column(String(100))
    code: Mapped[str] = mapped_column(String(30))
    description: Mapped[str | None] = mapped_column(Text)
    kind: Mapped[DiscountKind] = mapped_column(str_enum(DiscountKind, "fee_discount_kind"))
    value: Mapped[Decimal] = mapped_column(MONEY)
    valid_from: Mapped[date | None] = mapped_column(Date)
    valid_until: Mapped[date | None] = mapped_column(Date)
    # Maximum number of invoice lines this discount may be applied to (null = unlimited).
    max_uses: Mapped[int | None] = mapped_column(Integer)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, server_default=text("true"))

    fee_type_links: Mapped[list[FeeDiscountFeeType]] = relationship(
        lazy="selectin", cascade="all, delete-orphan"
    )

    @property
    def fee_type_ids(self) -> list[int]:
        return sorted(link.fee_type_id for link in self.fee_type_links)


class FeeDiscountFeeType(Base):
    """Fee types a discount applies to. No rows = applies to every fee type."""

    __tablename__ = "fee_discount_fee_types"

    fee_discount_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("fee_discounts.id", ondelete="CASCADE"), primary_key=True
    )
    fee_type_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("fee_types.id", ondelete="RESTRICT"), primary_key=True
    )


# --- Invoices --------------------------------------------------------------------------------


class FeeInvoice(IdMixin, TimestampMixin, Base):
    __tablename__ = "fee_invoices"
    __table_args__ = (
        Index(
            "uq_fee_invoices_enrollment_structure",
            "enrollment_id",
            "fee_structure_id",
            unique=True,
            postgresql_where=text("fee_structure_id IS NOT NULL AND status = 'active'"),
        ),
        Index(
            "uq_fee_invoices_opening_balance",
            "enrollment_id",
            "carried_from_year_id",
            unique=True,
            postgresql_where=text("carried_from_year_id IS NOT NULL AND status = 'active'"),
        ),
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
    kind: Mapped[InvoiceKind] = mapped_column(
        str_enum(InvoiceKind, "fee_invoice_kind"), default=InvoiceKind.REGULAR
    )
    status: Mapped[InvoiceStatus] = mapped_column(
        str_enum(InvoiceStatus, "fee_invoice_status"), default=InvoiceStatus.ACTIVE, index=True
    )
    fee_structure_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("fee_structures.id", ondelete="RESTRICT"), index=True
    )
    fee_group_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("fee_groups.id", ondelete="RESTRICT"), index=True
    )
    carried_from_year_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("academic_years.id", ondelete="RESTRICT")
    )
    title: Mapped[str] = mapped_column(String(200))
    cancelled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_by_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("users.id", ondelete="RESTRICT")
    )

    lines: Mapped[list[FeeInvoiceLine]] = relationship(
        lazy="selectin", order_by="FeeInvoiceLine.due_date, FeeInvoiceLine.id"
    )

    @property
    def invoice_no(self) -> str:
        return f"INV-{self.id:06d}"


class FeeInvoiceLine(IdMixin, TimestampMixin, Base):
    __tablename__ = "fee_invoice_lines"
    __table_args__ = (
        CheckConstraint("amount > 0", name="amount_positive"),
        CheckConstraint("discount_amount >= 0", name="discount_non_negative"),
        CheckConstraint("paid_amount >= 0", name="paid_non_negative"),
        CheckConstraint("carried_forward_amount >= 0", name="carried_non_negative"),
        CheckConstraint(
            "discount_amount + paid_amount + carried_forward_amount <= amount",
            name="not_overpaid",
        ),
        CheckConstraint("kind <> 'fine' OR parent_line_id IS NOT NULL", name="fine_has_parent"),
    )

    invoice_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("fee_invoices.id", ondelete="RESTRICT"), index=True
    )
    kind: Mapped[LineKind] = mapped_column(
        str_enum(LineKind, "fee_invoice_line_kind"), default=LineKind.FEE
    )
    fee_type_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("fee_types.id", ondelete="RESTRICT"), index=True
    )
    structure_line_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("fee_structure_lines.id", ondelete="SET NULL"), index=True
    )
    parent_line_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("fee_invoice_lines.id", ondelete="RESTRICT"), index=True
    )
    description: Mapped[str] = mapped_column(String(200))
    amount: Mapped[Decimal] = mapped_column(MONEY)
    discount_amount: Mapped[Decimal] = mapped_column(MONEY, default=ZERO, server_default="0")
    paid_amount: Mapped[Decimal] = mapped_column(MONEY, default=ZERO, server_default="0")
    carried_forward_amount: Mapped[Decimal] = mapped_column(MONEY, default=ZERO, server_default="0")
    due_date: Mapped[date] = mapped_column(Date, index=True)
    fine_rule: Mapped[dict[str, Any]] = mapped_column(JSONB, default=lambda: {"kind": "none"})
    # Fine lines: the as-of date the fine was computed for.
    fine_as_of: Mapped[date | None] = mapped_column(Date)

    @property
    def balance(self) -> Decimal:
        return self.amount - self.discount_amount - self.paid_amount - self.carried_forward_amount


class FeeDiscountApplication(IdMixin, TimestampMixin, Base):
    """A discount applied to one invoice line; ``amount`` is computed by the server."""

    __tablename__ = "fee_discount_applications"
    __table_args__ = (
        UniqueConstraint("invoice_line_id", "fee_discount_id"),
        CheckConstraint("amount > 0", name="amount_positive"),
    )

    invoice_line_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("fee_invoice_lines.id", ondelete="RESTRICT"), index=True
    )
    fee_discount_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("fee_discounts.id", ondelete="RESTRICT"), index=True
    )
    amount: Mapped[Decimal] = mapped_column(MONEY)
    applied_by_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("users.id", ondelete="RESTRICT")
    )


# --- Payments --------------------------------------------------------------------------------


class FeeReceiptSequence(IdMixin, TimestampMixin, Base):
    """Gap-free receipt counter per academic year (incremented under a row lock)."""

    __tablename__ = "fee_receipt_sequences"

    academic_year_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("academic_years.id", ondelete="RESTRICT"), unique=True
    )
    last_value: Mapped[int] = mapped_column(Integer, default=0, server_default="0")


class FeePayment(IdMixin, TimestampMixin, Base):
    __tablename__ = "fee_payments"
    __table_args__ = (
        UniqueConstraint("academic_year_id", "receipt_seq"),
        UniqueConstraint("provider", "provider_payment_id"),
        CheckConstraint("amount > 0", name="amount_positive"),
        CheckConstraint("(provider IS NULL) = (provider_payment_id IS NULL)", name="provider_pair"),
        CheckConstraint(
            "status <> 'reversed' OR (reversed_at IS NOT NULL AND reversal_reason IS NOT NULL)",
            name="reversal_complete",
        ),
    )

    receipt_no: Mapped[str] = mapped_column(String(40), unique=True)
    receipt_seq: Mapped[int] = mapped_column(Integer)
    academic_year_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("academic_years.id", ondelete="RESTRICT"), index=True
    )
    student_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("students.id", ondelete="RESTRICT"), index=True
    )
    amount: Mapped[Decimal] = mapped_column(MONEY)
    currency: Mapped[str] = mapped_column(String(3))
    method: Mapped[PaymentMethod] = mapped_column(
        str_enum(PaymentMethod, "fee_payment_method"), index=True
    )
    source: Mapped[PaymentSource] = mapped_column(
        str_enum(PaymentSource, "fee_payment_source"), default=PaymentSource.COUNTER, index=True
    )
    status: Mapped[PaymentStatus] = mapped_column(
        str_enum(PaymentStatus, "fee_payment_status"), default=PaymentStatus.COMPLETED, index=True
    )
    reference: Mapped[str | None] = mapped_column(String(100))
    note: Mapped[str | None] = mapped_column(Text)
    paid_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    collected_by_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("users.id", ondelete="RESTRICT"), index=True
    )
    provider: Mapped[str | None] = mapped_column(String(20))
    provider_payment_id: Mapped[str | None] = mapped_column(String(100))
    reversed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    reversed_by_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("users.id", ondelete="RESTRICT")
    )
    reversal_reason: Mapped[str | None] = mapped_column(Text)

    allocations: Mapped[list[FeePaymentAllocation]] = relationship(
        lazy="selectin", order_by="FeePaymentAllocation.id"
    )

    @property
    def allocated_amount(self) -> Decimal:
        return sum((a.amount for a in self.allocations), ZERO)

    @property
    def unallocated_amount(self) -> Decimal:
        return self.amount - self.allocated_amount


class FeePaymentAllocation(IdMixin, TimestampMixin, Base):
    __tablename__ = "fee_payment_allocations"
    __table_args__ = (
        UniqueConstraint("payment_id", "invoice_line_id"),
        CheckConstraint("amount > 0", name="amount_positive"),
    )

    payment_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("fee_payments.id", ondelete="RESTRICT"), index=True
    )
    invoice_line_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("fee_invoice_lines.id", ondelete="RESTRICT"), index=True
    )
    amount: Mapped[Decimal] = mapped_column(MONEY)


# --- Offline (bank slip) submissions -----------------------------------------------------------


class OfflinePaymentSubmission(IdMixin, TimestampMixin, Base):
    __tablename__ = "fee_offline_submissions"
    __table_args__ = (
        CheckConstraint("amount > 0", name="amount_positive"),
        CheckConstraint(
            "status <> 'approved' OR payment_id IS NOT NULL", name="approved_has_payment"
        ),
    )

    student_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("students.id", ondelete="RESTRICT"), index=True
    )
    submitted_by_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("users.id", ondelete="RESTRICT"), index=True
    )
    amount: Mapped[Decimal] = mapped_column(MONEY)
    # [{"line_id": int, "amount": "123.00"}]: what the payer says the money is for.
    requested_lines: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, default=list)
    paid_on: Mapped[date] = mapped_column(Date)
    bank_from: Mapped[str | None] = mapped_column(String(150))
    bank_account_to: Mapped[str | None] = mapped_column(String(150))
    reference: Mapped[str] = mapped_column(String(100))
    note: Mapped[str | None] = mapped_column(Text)
    slip_file_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("files.id", ondelete="RESTRICT")
    )
    status: Mapped[OfflineStatus] = mapped_column(
        str_enum(OfflineStatus, "fee_offline_status"), default=OfflineStatus.PENDING, index=True
    )
    reviewed_by_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("users.id", ondelete="RESTRICT")
    )
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    review_note: Mapped[str | None] = mapped_column(Text)
    payment_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("fee_payments.id", ondelete="RESTRICT"), unique=True
    )


# --- Reminders -------------------------------------------------------------------------------


class FeeReminderRule(IdMixin, TimestampMixin, Base):
    __tablename__ = "fee_reminder_rules"
    __table_args__ = (
        UniqueConstraint("kind", "days"),
        CheckConstraint("days >= 0 AND days <= 365", name="days_range"),
    )

    kind: Mapped[ReminderKind] = mapped_column(str_enum(ReminderKind, "fee_reminder_kind"))
    days: Mapped[int] = mapped_column(Integer)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, server_default=text("true"))
    send_email: Mapped[bool] = mapped_column(Boolean, default=True, server_default=text("true"))
    send_sms: Mapped[bool] = mapped_column(Boolean, default=False, server_default=text("false"))


class FeeReminderLog(IdMixin, TimestampMixin, Base):
    """One row per (rule, invoice line): a rule never reminds about the same line twice."""

    __tablename__ = "fee_reminder_logs"
    __table_args__ = (UniqueConstraint("rule_id", "invoice_line_id"),)

    rule_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("fee_reminder_rules.id", ondelete="CASCADE"), index=True
    )
    invoice_line_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("fee_invoice_lines.id", ondelete="RESTRICT"), index=True
    )
    student_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("students.id", ondelete="RESTRICT"), index=True
    )
    sent_on: Mapped[date] = mapped_column(Date)
    channels: Mapped[str] = mapped_column(String(50))
