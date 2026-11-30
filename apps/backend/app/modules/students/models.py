"""Tables owned by the students module.

The student profile, guardians, links and enrollments are shared models (``core_students``);
this module adds the lookups (categories, houses, disable reasons), documents, timeline
entries and the module settings row (admission-number generator).
"""

from __future__ import annotations

from datetime import date

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    Date,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    func,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base, IdMixin, SoftDeleteMixin, TimestampMixin


def _unique_name(table: str) -> Index:
    return Index(
        f"uq_{table}_name_lower",
        func.lower(text("name")),
        unique=True,
        postgresql_where=text("deleted_at IS NULL"),
    )


class StudentCategory(IdMixin, TimestampMixin, SoftDeleteMixin, Base):
    """Legacy ``categories`` (e.g. General / OBC)."""

    __tablename__ = "student_categories"
    __table_args__ = (_unique_name("student_categories"),)

    name: Mapped[str] = mapped_column(String(100))
    description: Mapped[str | None] = mapped_column(Text)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, server_default=text("true"))


class StudentHouse(IdMixin, TimestampMixin, SoftDeleteMixin, Base):
    """Legacy ``school_houses``."""

    __tablename__ = "student_houses"
    __table_args__ = (_unique_name("student_houses"),)

    name: Mapped[str] = mapped_column(String(100))
    description: Mapped[str | None] = mapped_column(Text)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, server_default=text("true"))


class DisableReason(IdMixin, TimestampMixin, SoftDeleteMixin, Base):
    """Legacy ``disable_reason``: master list used when disabling a student."""

    __tablename__ = "disable_reasons"
    __table_args__ = (_unique_name("disable_reasons"),)

    name: Mapped[str] = mapped_column(String(150))
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, server_default=text("true"))


class StudentDocument(IdMixin, TimestampMixin, SoftDeleteMixin, Base):
    """Legacy ``student_doc``; bytes live in ``files`` (never served by path)."""

    __tablename__ = "student_documents"

    student_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("students.id", ondelete="RESTRICT"), index=True
    )
    title: Mapped[str] = mapped_column(String(200))
    file_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("files.id", ondelete="RESTRICT"))
    uploaded_by_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("users.id", ondelete="RESTRICT")
    )


class StudentTimelineEntry(IdMixin, TimestampMixin, SoftDeleteMixin, Base):
    """Legacy ``student_timeline``. ``is_visible_to_student`` replaces ``status='yes'``."""

    __tablename__ = "student_timeline_entries"

    student_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("students.id", ondelete="RESTRICT"), index=True
    )
    title: Mapped[str] = mapped_column(String(200))
    entry_date: Mapped[date] = mapped_column(Date)
    description: Mapped[str | None] = mapped_column(Text)
    file_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("files.id", ondelete="RESTRICT")
    )
    is_visible_to_student: Mapped[bool] = mapped_column(
        Boolean, default=False, server_default=text("false")
    )
    created_by_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("users.id", ondelete="RESTRICT")
    )


class StudentModuleSettings(IdMixin, TimestampMixin, Base):
    """Single row: admission-number generator (legacy ``adm_auto_insert`` & co).

    ``admission_no_next`` is read under ``SELECT ... FOR UPDATE`` so concurrent admissions
    never compute the same number (legacy quirk #4).
    """

    __tablename__ = "student_module_settings"
    __table_args__ = (
        CheckConstraint("singleton", name="singleton_true"),
        CheckConstraint("admission_no_digits BETWEEN 1 AND 12", name="digits_range"),
        CheckConstraint("admission_no_next >= 1", name="next_positive"),
    )

    singleton: Mapped[bool] = mapped_column(
        Boolean, default=True, server_default=text("true"), unique=True
    )
    auto_admission_no: Mapped[bool] = mapped_column(
        Boolean, default=False, server_default=text("false")
    )
    admission_no_prefix: Mapped[str] = mapped_column(String(20), default="", server_default="")
    admission_no_digits: Mapped[int] = mapped_column(Integer, default=5, server_default=text("5"))
    admission_no_next: Mapped[int] = mapped_column(Integer, default=1, server_default=text("1"))
