"""Income and expense ledgers (manual entries) and their heads.

vs legacy: heads are soft-deleted and refuse deletion while entries use them (no cascade that
wipes transactions), amounts are ``Numeric(12, 2)``, attachments are ``files`` rows served
through an authorised endpoint, and every entry records who created it.
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    Date,
    ForeignKey,
    Index,
    Numeric,
    String,
    Text,
    func,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base, IdMixin, SoftDeleteMixin, TimestampMixin

MONEY = Numeric(12, 2)


class IncomeHead(IdMixin, TimestampMixin, SoftDeleteMixin, Base):
    __tablename__ = "income_heads"
    __table_args__ = (
        Index(
            "uq_income_heads_name_lower",
            func.lower(text("name")),
            unique=True,
            postgresql_where=text("deleted_at IS NULL"),
        ),
    )

    name: Mapped[str] = mapped_column(String(100))
    description: Mapped[str | None] = mapped_column(Text)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, server_default=text("true"))


class ExpenseHead(IdMixin, TimestampMixin, SoftDeleteMixin, Base):
    __tablename__ = "expense_heads"
    __table_args__ = (
        Index(
            "uq_expense_heads_name_lower",
            func.lower(text("name")),
            unique=True,
            postgresql_where=text("deleted_at IS NULL"),
        ),
    )

    name: Mapped[str] = mapped_column(String(100))
    description: Mapped[str | None] = mapped_column(Text)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, server_default=text("true"))


class Income(IdMixin, TimestampMixin, SoftDeleteMixin, Base):
    __tablename__ = "incomes"
    __table_args__ = (CheckConstraint("amount > 0", name="amount_positive"),)

    head_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("income_heads.id", ondelete="RESTRICT"), index=True
    )
    name: Mapped[str] = mapped_column(String(150))
    invoice_no: Mapped[str | None] = mapped_column(String(50))
    entry_date: Mapped[date] = mapped_column(Date, index=True)
    amount: Mapped[Decimal] = mapped_column(MONEY)
    note: Mapped[str | None] = mapped_column(Text)
    attachment_file_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("files.id", ondelete="RESTRICT")
    )
    created_by_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("users.id", ondelete="RESTRICT")
    )


class Expense(IdMixin, TimestampMixin, SoftDeleteMixin, Base):
    __tablename__ = "expenses"
    __table_args__ = (CheckConstraint("amount > 0", name="amount_positive"),)

    head_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("expense_heads.id", ondelete="RESTRICT"), index=True
    )
    name: Mapped[str] = mapped_column(String(150))
    invoice_no: Mapped[str | None] = mapped_column(String(50))
    entry_date: Mapped[date] = mapped_column(Date, index=True)
    amount: Mapped[Decimal] = mapped_column(MONEY)
    note: Mapped[str | None] = mapped_column(Text)
    attachment_file_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("files.id", ondelete="RESTRICT")
    )
    created_by_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("users.id", ondelete="RESTRICT")
    )
