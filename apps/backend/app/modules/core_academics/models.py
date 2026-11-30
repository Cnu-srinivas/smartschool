"""Shared academic structure: classes, sections, class_sections, subjects.

Owned by the foundation; CRUD lives in the ``academics`` module.
"""

from __future__ import annotations

from enum import StrEnum

from sqlalchemy import (
    BigInteger,
    Boolean,
    ForeignKey,
    Index,
    Integer,
    String,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.db import Base, IdMixin, SoftDeleteMixin, TimestampMixin, str_enum


class SubjectType(StrEnum):
    THEORY = "theory"
    PRACTICAL = "practical"


class SchoolClass(IdMixin, TimestampMixin, SoftDeleteMixin, Base):
    __tablename__ = "classes"
    __table_args__ = (
        Index(
            "uq_classes_name_lower",
            func.lower(text("name")),
            unique=True,
            postgresql_where=text("deleted_at IS NULL"),
        ),
    )

    name: Mapped[str] = mapped_column(String(50))
    sort_order: Mapped[int] = mapped_column(Integer, default=0, server_default=text("0"))
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, server_default=text("true"))


class Section(IdMixin, TimestampMixin, SoftDeleteMixin, Base):
    __tablename__ = "sections"
    __table_args__ = (
        Index(
            "uq_sections_name_lower",
            func.lower(text("name")),
            unique=True,
            postgresql_where=text("deleted_at IS NULL"),
        ),
    )

    name: Mapped[str] = mapped_column(String(50))
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, server_default=text("true"))


class ClassSection(IdMixin, TimestampMixin, Base):
    """A section offered in a class (e.g. "Class 5 - A")."""

    __tablename__ = "class_sections"
    __table_args__ = (UniqueConstraint("class_id", "section_id"),)

    class_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("classes.id", ondelete="RESTRICT"), index=True
    )
    section_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("sections.id", ondelete="RESTRICT"), index=True
    )
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, server_default=text("true"))

    school_class: Mapped[SchoolClass] = relationship(lazy="selectin")
    section: Mapped[Section] = relationship(lazy="selectin")

    @property
    def label(self) -> str:
        return f"{self.school_class.name} - {self.section.name}"


class Subject(IdMixin, TimestampMixin, SoftDeleteMixin, Base):
    __tablename__ = "subjects"
    __table_args__ = (
        Index(
            "uq_subjects_name_lower",
            func.lower(text("name")),
            unique=True,
            postgresql_where=text("deleted_at IS NULL"),
        ),
        Index(
            "uq_subjects_code_lower",
            func.lower(text("code")),
            unique=True,
            postgresql_where=text("deleted_at IS NULL AND code IS NOT NULL"),
        ),
    )

    name: Mapped[str] = mapped_column(String(100))
    code: Mapped[str | None] = mapped_column(String(30))
    type: Mapped[SubjectType] = mapped_column(
        str_enum(SubjectType, "subject_type"), default=SubjectType.THEORY
    )
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, server_default=text("true"))
