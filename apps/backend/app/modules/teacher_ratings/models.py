"""Teacher ratings by students and parents (legacy ``staff_rating``).

Legacy took ``user_id`` and ``role`` from the POST body (ratings could be spoofed, docs/50) and
allowed any staff id. Here the rater is the logged-in portal user, the student context must be
theirs, and the teacher must teach that student in the academic year (class teacher or a
timetable period of the student's class-sections). One rating per rater, teacher and year.
"""

from __future__ import annotations

from datetime import datetime
from enum import StrEnum

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    SmallInteger,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base, IdMixin, TimestampMixin, str_enum


class TeacherRatingStatus(StrEnum):
    PENDING = "pending"
    APPROVED = "approved"
    HIDDEN = "hidden"


class TeacherRaterType(StrEnum):
    STUDENT = "student"
    PARENT = "parent"


class TeacherRating(IdMixin, TimestampMixin, Base):
    __tablename__ = "teacher_ratings"
    __table_args__ = (
        UniqueConstraint("rater_user_id", "staff_id", "academic_year_id"),
        CheckConstraint("rating BETWEEN 1 AND 5", name="rating_range"),
        Index("ix_teacher_ratings_staff_year", "staff_id", "academic_year_id"),
    )

    staff_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("staff.id", ondelete="RESTRICT"))
    academic_year_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("academic_years.id", ondelete="RESTRICT")
    )
    rater_user_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("users.id", ondelete="RESTRICT"), index=True
    )
    rater_type: Mapped[TeacherRaterType] = mapped_column(
        str_enum(TeacherRaterType, "teacher_rater_type")
    )
    # The student through whom the rater knows the teacher (a parent's child).
    student_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("students.id", ondelete="RESTRICT"), index=True
    )
    rating: Mapped[int] = mapped_column(SmallInteger)
    comment: Mapped[str | None] = mapped_column(Text)
    status: Mapped[TeacherRatingStatus] = mapped_column(
        str_enum(TeacherRatingStatus, "teacher_rating_status"),
        default=TeacherRatingStatus.PENDING,
        index=True,
    )
    moderated_by_user_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("users.id", ondelete="RESTRICT")
    )
    moderated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
