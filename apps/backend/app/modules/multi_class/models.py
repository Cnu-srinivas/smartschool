"""Multi-class students: extra class-sections a student attends besides the primary enrollment.

Legacy kept several ``student_session`` rows per student and session, and saving the list
deleted the other rows (with their fees and attendance through FK cascades, docs/20 §6). Here the
primary placement stays the single ``enrollments`` row (fees, attendance, exams and promotion
keep using it); additional class-sections are separate link rows that are added or removed
without touching the enrollment.
"""

from __future__ import annotations

from sqlalchemy import BigInteger, ForeignKey, Index, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.db import Base, IdMixin, TimestampMixin
from app.modules.core_academics.models import ClassSection


class MultiClassEnrollment(IdMixin, TimestampMixin, Base):
    __tablename__ = "multi_class_enrollments"
    __table_args__ = (
        UniqueConstraint("student_id", "academic_year_id", "class_section_id"),
        Index("ix_multi_class_enrollments_year_section", "academic_year_id", "class_section_id"),
    )

    student_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("students.id", ondelete="RESTRICT"), index=True
    )
    academic_year_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("academic_years.id", ondelete="RESTRICT")
    )
    class_section_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("class_sections.id", ondelete="RESTRICT")
    )
    note: Mapped[str | None] = mapped_column(String(255))
    created_by_user_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("users.id", ondelete="RESTRICT")
    )

    class_section: Mapped[ClassSection] = relationship(lazy="selectin")
