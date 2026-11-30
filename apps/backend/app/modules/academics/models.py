"""Academics tables owned by this module.

The shared structure (``classes``, ``sections``, ``class_sections``, ``subjects``) lives in
``core_academics``; this module adds the year-scoped pieces: subject groups, class teachers
and the timetable.
"""

from __future__ import annotations

from datetime import time

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    ForeignKey,
    Index,
    SmallInteger,
    String,
    Text,
    Time,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.db import Base, IdMixin, SoftDeleteMixin, TimestampMixin
from app.modules.core_academics.models import ClassSection, Subject
from app.modules.core_staff.models import Staff


class SubjectGroup(IdMixin, TimestampMixin, SoftDeleteMixin, Base):
    """A set of subjects taught to a set of class-sections in one academic year."""

    __tablename__ = "subject_groups"
    __table_args__ = (
        Index(
            "uq_subject_groups_year_name_lower",
            "academic_year_id",
            func.lower(text("name")),
            unique=True,
            postgresql_where=text("deleted_at IS NULL"),
        ),
    )

    name: Mapped[str] = mapped_column(String(100))
    description: Mapped[str | None] = mapped_column(Text)
    academic_year_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("academic_years.id", ondelete="RESTRICT"), index=True
    )

    subject_links: Mapped[list[SubjectGroupSubject]] = relationship(
        lazy="selectin", order_by="SubjectGroupSubject.id"
    )
    class_section_links: Mapped[list[SubjectGroupClassSection]] = relationship(
        lazy="selectin", order_by="SubjectGroupClassSection.id"
    )


class SubjectGroupSubject(IdMixin, TimestampMixin, Base):
    __tablename__ = "subject_group_subjects"
    __table_args__ = (UniqueConstraint("subject_group_id", "subject_id"),)

    subject_group_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("subject_groups.id", ondelete="RESTRICT"), index=True
    )
    subject_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("subjects.id", ondelete="RESTRICT"), index=True
    )

    subject: Mapped[Subject] = relationship(lazy="selectin")


class SubjectGroupClassSection(IdMixin, TimestampMixin, Base):
    """A class-section belongs to at most one subject group per academic year (legacy rule)."""

    __tablename__ = "subject_group_class_sections"
    __table_args__ = (UniqueConstraint("class_section_id", "academic_year_id"),)

    subject_group_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("subject_groups.id", ondelete="RESTRICT"), index=True
    )
    class_section_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("class_sections.id", ondelete="RESTRICT"), index=True
    )
    academic_year_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("academic_years.id", ondelete="RESTRICT"), index=True
    )

    class_section: Mapped[ClassSection] = relationship(lazy="selectin")


class ClassTeacher(IdMixin, TimestampMixin, Base):
    """Staff member assigned as class teacher of a class-section for one academic year."""

    __tablename__ = "class_teachers"
    __table_args__ = (UniqueConstraint("academic_year_id", "class_section_id", "staff_id"),)

    academic_year_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("academic_years.id", ondelete="RESTRICT"), index=True
    )
    class_section_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("class_sections.id", ondelete="RESTRICT"), index=True
    )
    staff_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("staff.id", ondelete="RESTRICT"), index=True
    )

    class_section: Mapped[ClassSection] = relationship(lazy="selectin")
    staff: Mapped[Staff] = relationship(lazy="selectin")


class TimetableEntry(IdMixin, TimestampMixin, Base):
    """One period of a class-section's weekly timetable (legacy ``subject_timetable``)."""

    __tablename__ = "timetable_entries"
    __table_args__ = (
        CheckConstraint("day_of_week BETWEEN 0 AND 6", name="day_of_week_range"),
        CheckConstraint("start_time < end_time", name="times_ordered"),
        Index(
            "ix_timetable_entries_class_day", "academic_year_id", "class_section_id", "day_of_week"
        ),
        Index("ix_timetable_entries_staff_day", "academic_year_id", "staff_id", "day_of_week"),
    )

    academic_year_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("academic_years.id", ondelete="RESTRICT")
    )
    class_section_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("class_sections.id", ondelete="RESTRICT")
    )
    # 0 = Monday ... 6 = Sunday (same convention as school_settings.week_start_day)
    day_of_week: Mapped[int] = mapped_column(SmallInteger)
    start_time: Mapped[time] = mapped_column(Time)
    end_time: Mapped[time] = mapped_column(Time)
    subject_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("subjects.id", ondelete="RESTRICT"), index=True
    )
    staff_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("staff.id", ondelete="RESTRICT")
    )
    room: Mapped[str | None] = mapped_column(String(50))

    class_section: Mapped[ClassSection] = relationship(lazy="selectin")
    subject: Mapped[Subject] = relationship(lazy="selectin")
    staff: Mapped[Staff | None] = relationship(lazy="selectin")
