"""Library tables.

A *book* is a title in the catalogue; every physical *copy* is its own row with a unique
accession number (and optional barcode), so availability is simply the number of copies in
the ``available`` state. A *loan* is one copy lent to one member; a partial unique index
guarantees a copy can only be on one open loan. Fines are recorded per loan and settled
(paid / waived) inside the library module: they are never posted into fees.

Deletes: books and members are soft deleted (refused while copies are out); copies are hard
deleted only when they have no loan history (``ON DELETE RESTRICT`` everywhere).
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
    Numeric,
    SmallInteger,
    String,
    Text,
    func,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base, IdMixin, SoftDeleteMixin, TimestampMixin, str_enum


class LibraryMemberType(StrEnum):
    STUDENT = "student"
    STAFF = "staff"


class LibraryCopyStatus(StrEnum):
    AVAILABLE = "available"
    ISSUED = "issued"
    LOST = "lost"
    DAMAGED = "damaged"
    WITHDRAWN = "withdrawn"


class LibraryLoanStatus(StrEnum):
    ISSUED = "issued"
    RETURNED = "returned"
    LOST = "lost"


class LibraryFineReason(StrEnum):
    OVERDUE = "overdue"
    LOST = "lost"
    DAMAGED = "damaged"


class LibraryFineStatus(StrEnum):
    UNPAID = "unpaid"
    PAID = "paid"
    WAIVED = "waived"


class LibraryBook(IdMixin, TimestampMixin, SoftDeleteMixin, Base):
    __tablename__ = "library_books"
    __table_args__ = (
        Index(
            "uq_library_books_isbn_lower",
            func.lower(text("isbn")),
            unique=True,
            postgresql_where=text("deleted_at IS NULL AND isbn IS NOT NULL"),
        ),
        Index("ix_library_books_title_lower", func.lower(text("title"))),
        CheckConstraint("price IS NULL OR price >= 0", name="price_non_negative"),
    )

    title: Mapped[str] = mapped_column(String(255))
    author: Mapped[str | None] = mapped_column(String(255))
    publisher: Mapped[str | None] = mapped_column(String(255))
    isbn: Mapped[str | None] = mapped_column(String(20))
    subject: Mapped[str | None] = mapped_column(String(100), index=True)
    rack_no: Mapped[str | None] = mapped_column(String(50))
    # Per-copy cost; also the default charge when a copy is reported lost.
    price: Mapped[Decimal | None] = mapped_column(Numeric(12, 2))
    # Legacy ``books.postdate``: when the title was acquired (inventory report filter).
    acquired_on: Mapped[date | None] = mapped_column(Date)
    description: Mapped[str | None] = mapped_column(Text)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, server_default=text("true"))


class LibraryBookCopy(IdMixin, TimestampMixin, Base):
    __tablename__ = "library_book_copies"
    __table_args__ = (
        Index("uq_library_book_copies_accession_lower", func.lower(text("accession_no")),
              unique=True),
        Index(
            "uq_library_book_copies_barcode_lower",
            func.lower(text("barcode")),
            unique=True,
            postgresql_where=text("barcode IS NOT NULL"),
        ),
        CheckConstraint("price IS NULL OR price >= 0", name="price_non_negative"),
    )  # fmt: skip

    book_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("library_books.id", ondelete="RESTRICT"), index=True
    )
    accession_no: Mapped[str] = mapped_column(String(50))
    barcode: Mapped[str | None] = mapped_column(String(64))
    status: Mapped[LibraryCopyStatus] = mapped_column(
        str_enum(LibraryCopyStatus, "library_copy_status"),
        default=LibraryCopyStatus.AVAILABLE,
        index=True,
    )
    acquired_on: Mapped[date | None] = mapped_column(Date)
    price: Mapped[Decimal | None] = mapped_column(Numeric(12, 2))
    note: Mapped[str | None] = mapped_column(String(500))


class LibraryPolicy(IdMixin, TimestampMixin, Base):
    """Borrowing rules per member type (one row each; defaults apply until saved)."""

    __tablename__ = "library_policies"
    __table_args__ = (
        CheckConstraint("max_books >= 0", name="max_books_non_negative"),
        CheckConstraint("loan_days > 0", name="loan_days_positive"),
        CheckConstraint("max_renewals >= 0", name="max_renewals_non_negative"),
        CheckConstraint("fine_per_day >= 0", name="fine_per_day_non_negative"),
        CheckConstraint("max_fine IS NULL OR max_fine >= 0", name="max_fine_non_negative"),
    )

    member_type: Mapped[LibraryMemberType] = mapped_column(
        str_enum(LibraryMemberType, "library_policy_member_type"), unique=True
    )
    max_books: Mapped[int] = mapped_column(SmallInteger)
    loan_days: Mapped[int] = mapped_column(SmallInteger)
    max_renewals: Mapped[int] = mapped_column(SmallInteger)
    fine_per_day: Mapped[Decimal] = mapped_column(Numeric(12, 2))
    # None = no cap.
    max_fine: Mapped[Decimal | None] = mapped_column(Numeric(12, 2))
    # Prefix of auto-generated member card numbers.
    card_prefix: Mapped[str] = mapped_column(String(20))


class LibraryMember(IdMixin, TimestampMixin, SoftDeleteMixin, Base):
    """A student or staff member who may borrow. Surrender = soft delete (history kept)."""

    __tablename__ = "library_members"
    __table_args__ = (
        CheckConstraint(
            "(member_type = 'student' AND student_id IS NOT NULL AND staff_id IS NULL) OR "
            "(member_type = 'staff' AND staff_id IS NOT NULL AND student_id IS NULL)",
            name="member_target",
        ),
        Index(
            "uq_library_members_card_no_lower",
            func.lower(text("card_no")),
            unique=True,
            postgresql_where=text("deleted_at IS NULL"),
        ),
        Index(
            "uq_library_members_student",
            "student_id",
            unique=True,
            postgresql_where=text("deleted_at IS NULL AND student_id IS NOT NULL"),
        ),
        Index(
            "uq_library_members_staff",
            "staff_id",
            unique=True,
            postgresql_where=text("deleted_at IS NULL AND staff_id IS NOT NULL"),
        ),
    )

    member_type: Mapped[LibraryMemberType] = mapped_column(
        str_enum(LibraryMemberType, "library_member_type"), index=True
    )
    student_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("students.id", ondelete="RESTRICT"), index=True
    )
    staff_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("staff.id", ondelete="RESTRICT"), index=True
    )
    card_no: Mapped[str] = mapped_column(String(50))
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, server_default=text("true"))
    joined_on: Mapped[date] = mapped_column(Date)
    note: Mapped[str | None] = mapped_column(String(500))


class LibraryLoan(IdMixin, TimestampMixin, Base):
    """One copy lent to one member. ``returned_on`` closes it (returned or reported lost)."""

    __tablename__ = "library_loans"
    __table_args__ = (
        CheckConstraint("due_on >= issued_on", name="due_after_issue"),
        CheckConstraint(
            "returned_on IS NULL OR returned_on >= issued_on", name="return_after_issue"
        ),
        CheckConstraint("(status = 'issued') = (returned_on IS NULL)", name="open_has_no_return"),
        CheckConstraint("renew_count >= 0", name="renew_count_non_negative"),
        # A copy can be on at most one open loan (backstop for the row lock on the copy).
        Index(
            "uq_library_loans_open_copy",
            "copy_id",
            unique=True,
            postgresql_where=text("status = 'issued'"),
        ),
    )

    copy_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("library_book_copies.id", ondelete="RESTRICT"), index=True
    )
    book_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("library_books.id", ondelete="RESTRICT"), index=True
    )
    member_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("library_members.id", ondelete="RESTRICT"), index=True
    )
    issued_on: Mapped[date] = mapped_column(Date, index=True)
    due_on: Mapped[date] = mapped_column(Date, index=True)
    returned_on: Mapped[date | None] = mapped_column(Date)
    status: Mapped[LibraryLoanStatus] = mapped_column(
        str_enum(LibraryLoanStatus, "library_loan_status"),
        default=LibraryLoanStatus.ISSUED,
        index=True,
    )
    renew_count: Mapped[int] = mapped_column(SmallInteger, default=0, server_default=text("0"))
    issued_by_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("users.id", ondelete="RESTRICT")
    )
    closed_by_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("users.id", ondelete="RESTRICT")
    )
    note: Mapped[str | None] = mapped_column(String(500))
    return_note: Mapped[str | None] = mapped_column(String(500))


class LibraryFine(IdMixin, TimestampMixin, Base):
    """A charge on a loan (overdue days, lost or damaged copy), settled in the library."""

    __tablename__ = "library_fines"
    __table_args__ = (
        CheckConstraint("amount > 0", name="amount_positive"),
        CheckConstraint("(status = 'unpaid') = (settled_on IS NULL)", name="settled_unless_unpaid"),
        # One fine per loan and reason: a retried return can never charge twice.
        Index("uq_library_fines_loan_reason", "loan_id", "reason", unique=True),
    )

    loan_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("library_loans.id", ondelete="RESTRICT"), index=True
    )
    member_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("library_members.id", ondelete="RESTRICT"), index=True
    )
    reason: Mapped[LibraryFineReason] = mapped_column(
        str_enum(LibraryFineReason, "library_fine_reason")
    )
    days_overdue: Mapped[int | None] = mapped_column(SmallInteger)
    amount: Mapped[Decimal] = mapped_column(Numeric(12, 2))
    status: Mapped[LibraryFineStatus] = mapped_column(
        str_enum(LibraryFineStatus, "library_fine_status"),
        default=LibraryFineStatus.UNPAID,
        index=True,
    )
    settled_on: Mapped[date | None] = mapped_column(Date)
    settled_by_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("users.id", ondelete="RESTRICT")
    )
    note: Mapped[str | None] = mapped_column(String(500))
