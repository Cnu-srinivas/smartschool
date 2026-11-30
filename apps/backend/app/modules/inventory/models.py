"""Inventory tables.

Stock is a **ledger**: every change is one ``inventory_stock_movements`` row (``in``,
``issue``, ``return``, ``adjustment``) for an item in a store, and the current stock of an
item/store is the sum of its movements. ``inventory_stock_balances`` holds one row per
item/store; services lock it with ``SELECT ... FOR UPDATE`` before checking the ledger
and writing a movement (so two concurrent issues cannot both take the last units), and
keep its ``quantity`` equal to the ledger sum (``CHECK quantity >= 0`` is the backstop).

Stock-in entries (purchases) and issues are business documents that own their movements;
reversing one adds a counter-movement, nothing is deleted from the ledger. Masters
(categories, stores, suppliers, items) are soft deleted and refused while referenced.
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from enum import StrEnum

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    Date,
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
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base, IdMixin, SoftDeleteMixin, TimestampMixin, str_enum


class InventoryMovementType(StrEnum):
    IN = "in"
    ISSUE = "issue"
    RETURN = "return"
    ADJUSTMENT = "adjustment"


class InventoryRecipientType(StrEnum):
    STAFF = "staff"
    STUDENT = "student"
    DEPARTMENT = "department"


class InventoryIssueStatus(StrEnum):
    ISSUED = "issued"
    RETURNED = "returned"
    CANCELLED = "cancelled"


def _unique_name(table: str, *columns: str) -> Index:
    return Index(
        f"uq_{table}_name_lower",
        *columns,
        func.lower(text("name")),
        unique=True,
        postgresql_where=text("deleted_at IS NULL"),
    )


class InventoryCategory(IdMixin, TimestampMixin, SoftDeleteMixin, Base):
    __tablename__ = "inventory_categories"
    __table_args__ = (_unique_name("inventory_categories"),)

    name: Mapped[str] = mapped_column(String(100))
    description: Mapped[str | None] = mapped_column(Text)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, server_default=text("true"))


class InventoryStore(IdMixin, TimestampMixin, SoftDeleteMixin, Base):
    __tablename__ = "inventory_stores"
    __table_args__ = (
        _unique_name("inventory_stores"),
        Index(
            "uq_inventory_stores_code_lower",
            func.lower(text("code")),
            unique=True,
            postgresql_where=text("deleted_at IS NULL"),
        ),
    )

    name: Mapped[str] = mapped_column(String(100))
    code: Mapped[str] = mapped_column(String(50))
    description: Mapped[str | None] = mapped_column(Text)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, server_default=text("true"))


class InventorySupplier(IdMixin, TimestampMixin, SoftDeleteMixin, Base):
    __tablename__ = "inventory_suppliers"
    __table_args__ = (_unique_name("inventory_suppliers"),)

    name: Mapped[str] = mapped_column(String(150))
    phone: Mapped[str | None] = mapped_column(String(30))
    email: Mapped[str | None] = mapped_column(String(255))
    address: Mapped[str | None] = mapped_column(Text)
    contact_person_name: Mapped[str | None] = mapped_column(String(150))
    contact_person_phone: Mapped[str | None] = mapped_column(String(30))
    contact_person_email: Mapped[str | None] = mapped_column(String(255))
    description: Mapped[str | None] = mapped_column(Text)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, server_default=text("true"))


class InventoryItem(IdMixin, TimestampMixin, SoftDeleteMixin, Base):
    __tablename__ = "inventory_items"
    __table_args__ = (
        _unique_name("inventory_items", "category_id"),
        CheckConstraint("reorder_level >= 0", name="reorder_level_non_negative"),
    )

    category_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("inventory_categories.id", ondelete="RESTRICT"), index=True
    )
    name: Mapped[str] = mapped_column(String(150))
    unit: Mapped[str] = mapped_column(String(30))
    # Low-stock threshold: total stock at or below it is "low" (0 = not tracked).
    reorder_level: Mapped[int] = mapped_column(Integer, default=0, server_default=text("0"))
    description: Mapped[str | None] = mapped_column(Text)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, server_default=text("true"))


class InventoryStockEntry(IdMixin, TimestampMixin, SoftDeleteMixin, Base):
    """A stock-in (purchase/receipt). Soft delete = reversed (a counter-movement is added)."""

    __tablename__ = "inventory_stock_entries"
    __table_args__ = (
        CheckConstraint("quantity > 0", name="quantity_positive"),
        CheckConstraint("unit_price >= 0", name="unit_price_non_negative"),
        CheckConstraint("total_amount >= 0", name="total_non_negative"),
    )

    item_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("inventory_items.id", ondelete="RESTRICT"), index=True
    )
    store_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("inventory_stores.id", ondelete="RESTRICT"), index=True
    )
    supplier_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("inventory_suppliers.id", ondelete="RESTRICT"), index=True
    )
    quantity: Mapped[int] = mapped_column(Integer)
    unit_price: Mapped[Decimal] = mapped_column(Numeric(12, 2))
    # quantity x unit_price, computed on the server.
    total_amount: Mapped[Decimal] = mapped_column(Numeric(12, 2))
    entry_date: Mapped[date] = mapped_column(Date, index=True)
    reference: Mapped[str | None] = mapped_column(String(100))
    description: Mapped[str | None] = mapped_column(Text)
    attachment_file_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("files.id", ondelete="RESTRICT")
    )
    created_by_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("users.id", ondelete="RESTRICT")
    )


class InventoryIssue(IdMixin, TimestampMixin, Base):
    """Items handed to a staff member, a student or a department (partial returns allowed)."""

    __tablename__ = "inventory_issues"
    __table_args__ = (
        CheckConstraint("quantity > 0", name="quantity_positive"),
        CheckConstraint(
            "returned_quantity >= 0 AND returned_quantity <= quantity", name="returned_in_range"
        ),
        CheckConstraint(
            "(recipient_type = 'staff' AND staff_id IS NOT NULL AND student_id IS NULL "
            "AND department_id IS NULL) OR "
            "(recipient_type = 'student' AND student_id IS NOT NULL AND staff_id IS NULL "
            "AND department_id IS NULL) OR "
            "(recipient_type = 'department' AND department_id IS NOT NULL AND staff_id IS NULL "
            "AND student_id IS NULL)",
            name="recipient_target",
        ),
        CheckConstraint(
            "expected_return_on IS NULL OR expected_return_on >= issued_on",
            name="expected_after_issue",
        ),
        CheckConstraint(
            "returned_on IS NULL OR returned_on >= issued_on", name="returned_after_issue"
        ),
    )

    item_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("inventory_items.id", ondelete="RESTRICT"), index=True
    )
    store_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("inventory_stores.id", ondelete="RESTRICT"), index=True
    )
    quantity: Mapped[int] = mapped_column(Integer)
    returned_quantity: Mapped[int] = mapped_column(Integer, default=0, server_default=text("0"))
    recipient_type: Mapped[InventoryRecipientType] = mapped_column(
        str_enum(InventoryRecipientType, "inventory_recipient_type")
    )
    staff_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("staff.id", ondelete="RESTRICT"), index=True
    )
    student_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("students.id", ondelete="RESTRICT"), index=True
    )
    department_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("departments.id", ondelete="RESTRICT"), index=True
    )
    issued_on: Mapped[date] = mapped_column(Date, index=True)
    expected_return_on: Mapped[date | None] = mapped_column(Date)
    # Date of the last return (the full return when status is ``returned``).
    returned_on: Mapped[date | None] = mapped_column(Date)
    status: Mapped[InventoryIssueStatus] = mapped_column(
        str_enum(InventoryIssueStatus, "inventory_issue_status"),
        default=InventoryIssueStatus.ISSUED,
        index=True,
    )
    note: Mapped[str | None] = mapped_column(String(500))
    issued_by_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("users.id", ondelete="RESTRICT")
    )


class InventoryStockMovement(IdMixin, TimestampMixin, Base):
    """The stock ledger. Quantities are signed: in/return > 0, issue < 0, adjustment != 0."""

    __tablename__ = "inventory_stock_movements"
    __table_args__ = (
        CheckConstraint(
            "(movement_type IN ('in', 'return') AND quantity > 0) OR "
            "(movement_type = 'issue' AND quantity < 0) OR "
            "(movement_type = 'adjustment' AND quantity <> 0)",
            name="signed_quantity",
        ),
        Index("ix_inventory_stock_movements_item_store", "item_id", "store_id"),
    )

    item_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("inventory_items.id", ondelete="RESTRICT"), index=True
    )
    store_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("inventory_stores.id", ondelete="RESTRICT"), index=True
    )
    movement_type: Mapped[InventoryMovementType] = mapped_column(
        str_enum(InventoryMovementType, "inventory_movement_type"), index=True
    )
    quantity: Mapped[int] = mapped_column(Integer)
    movement_date: Mapped[date] = mapped_column(Date, index=True)
    stock_entry_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("inventory_stock_entries.id", ondelete="RESTRICT"), index=True
    )
    issue_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("inventory_issues.id", ondelete="RESTRICT"), index=True
    )
    note: Mapped[str | None] = mapped_column(String(500))
    created_by_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("users.id", ondelete="RESTRICT")
    )


class InventoryStockBalance(IdMixin, TimestampMixin, Base):
    """Lock row + cached ledger sum per item and store."""

    __tablename__ = "inventory_stock_balances"
    __table_args__ = (
        UniqueConstraint("item_id", "store_id"),
        CheckConstraint("quantity >= 0", name="quantity_non_negative"),
    )

    item_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("inventory_items.id", ondelete="RESTRICT"), index=True
    )
    store_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("inventory_stores.id", ondelete="RESTRICT"), index=True
    )
    quantity: Mapped[int] = mapped_column(Integer, default=0, server_default=text("0"))
