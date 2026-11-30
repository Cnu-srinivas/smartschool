"""Homework tables (legacy ``homework``, ``submit_assignment``, ``homework_evaluation``,
``daily_assignment``).

Deletes: homework is soft deleted and refused while it has submissions or evaluations;
link rows (attachments, submission files) are owned by their parent and replaced in place.
Every FK is ``ON DELETE RESTRICT``.
"""

from __future__ import annotations

from datetime import date, datetime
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
    UniqueConstraint,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.db import Base, IdMixin, SoftDeleteMixin, TimestampMixin, str_enum
from app.modules.core_academics.models import ClassSection, Subject
from app.modules.core_staff.models import Staff
from app.modules.core_students.models import Student
from app.modules.files.models import StoredFile


class HomeworkEvaluationStatus(StrEnum):
    COMPLETED = "completed"
    INCOMPLETE = "incomplete"


class DailyAssignmentStatus(StrEnum):
    SUBMITTED = "submitted"
    EVALUATED = "evaluated"


class HomeworkAssignment(IdMixin, TimestampMixin, SoftDeleteMixin, Base):
    """Homework set by a teacher for one class-section and subject."""

    __tablename__ = "homework_assignments"
    __table_args__ = (
        CheckConstraint("due_date >= assign_date", name="dates_ordered"),
        CheckConstraint("max_marks IS NULL OR max_marks > 0", name="max_marks_positive"),
        Index("ix_homework_assignments_year_cs", "academic_year_id", "class_section_id"),
    )

    academic_year_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("academic_years.id", ondelete="RESTRICT")
    )
    class_section_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("class_sections.id", ondelete="RESTRICT")
    )
    subject_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("subjects.id", ondelete="RESTRICT"), index=True
    )
    subject_group_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("subject_groups.id", ondelete="RESTRICT"), index=True
    )
    staff_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("staff.id", ondelete="RESTRICT"), index=True
    )
    title: Mapped[str] = mapped_column(String(200))
    # Rich text, sanitised with the allowlist before storage.
    description: Mapped[str] = mapped_column(Text)
    assign_date: Mapped[date] = mapped_column(Date)
    due_date: Mapped[date] = mapped_column(Date)
    max_marks: Mapped[Decimal | None] = mapped_column(Numeric(6, 2))
    allow_resubmission: Mapped[bool] = mapped_column(
        Boolean, default=True, server_default=text("true")
    )
    allow_late_submission: Mapped[bool] = mapped_column(
        Boolean, default=False, server_default=text("false")
    )
    created_by_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("users.id", ondelete="RESTRICT")
    )

    class_section: Mapped[ClassSection] = relationship(lazy="selectin")
    subject: Mapped[Subject] = relationship(lazy="selectin")
    staff: Mapped[Staff | None] = relationship(lazy="selectin")
    attachments: Mapped[list[HomeworkAttachment]] = relationship(
        lazy="selectin", order_by="HomeworkAttachment.id"
    )


class HomeworkAttachment(IdMixin, TimestampMixin, Base):
    __tablename__ = "homework_attachments"
    __table_args__ = (UniqueConstraint("homework_id", "file_id"),)

    homework_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("homework_assignments.id", ondelete="RESTRICT"), index=True
    )
    file_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("files.id", ondelete="RESTRICT"))

    file: Mapped[StoredFile] = relationship(lazy="selectin")


class HomeworkSubmission(IdMixin, TimestampMixin, Base):
    """A student's (latest) submission. Resubmitting replaces it and bumps ``revision``."""

    __tablename__ = "homework_submissions"
    __table_args__ = (UniqueConstraint("homework_id", "student_id"),)

    homework_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("homework_assignments.id", ondelete="RESTRICT"), index=True
    )
    student_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("students.id", ondelete="RESTRICT"), index=True
    )
    enrollment_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("enrollments.id", ondelete="RESTRICT")
    )
    message: Mapped[str] = mapped_column(Text, default="")
    submitted_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    is_late: Mapped[bool] = mapped_column(Boolean, default=False, server_default=text("false"))
    revision: Mapped[int] = mapped_column(SmallInteger, default=1, server_default=text("1"))
    submitted_by_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("users.id", ondelete="RESTRICT")
    )

    files: Mapped[list[HomeworkSubmissionFile]] = relationship(
        lazy="selectin", order_by="HomeworkSubmissionFile.id"
    )


class HomeworkSubmissionFile(IdMixin, TimestampMixin, Base):
    __tablename__ = "homework_submission_files"
    __table_args__ = (UniqueConstraint("submission_id", "file_id"),)

    submission_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("homework_submissions.id", ondelete="RESTRICT"), index=True
    )
    file_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("files.id", ondelete="RESTRICT"), index=True
    )

    file: Mapped[StoredFile] = relationship(lazy="selectin")


class HomeworkEvaluation(IdMixin, TimestampMixin, Base):
    """Staff evaluation of one student's homework (upserted per homework and student)."""

    __tablename__ = "homework_evaluations"
    __table_args__ = (
        UniqueConstraint("homework_id", "student_id"),
        CheckConstraint("marks IS NULL OR marks >= 0", name="marks_non_negative"),
    )

    homework_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("homework_assignments.id", ondelete="RESTRICT"), index=True
    )
    student_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("students.id", ondelete="RESTRICT"), index=True
    )
    enrollment_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("enrollments.id", ondelete="RESTRICT")
    )
    status: Mapped[HomeworkEvaluationStatus] = mapped_column(
        str_enum(HomeworkEvaluationStatus, "homework_evaluation_status")
    )
    marks: Mapped[Decimal | None] = mapped_column(Numeric(6, 2))
    grade: Mapped[str | None] = mapped_column(String(20))
    remarks: Mapped[str | None] = mapped_column(Text)
    evaluated_on: Mapped[date] = mapped_column(Date)
    evaluated_by_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("users.id", ondelete="RESTRICT")
    )


class DailyAssignment(IdMixin, TimestampMixin, SoftDeleteMixin, Base):
    """Daily work a student submits for a subject; a teacher evaluates it with a remark."""

    __tablename__ = "homework_daily_assignments"
    __table_args__ = (
        Index("ix_homework_daily_assignments_year_cs", "academic_year_id", "class_section_id"),
    )

    academic_year_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("academic_years.id", ondelete="RESTRICT")
    )
    class_section_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("class_sections.id", ondelete="RESTRICT")
    )
    enrollment_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("enrollments.id", ondelete="RESTRICT")
    )
    student_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("students.id", ondelete="RESTRICT"), index=True
    )
    subject_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("subjects.id", ondelete="RESTRICT"), index=True
    )
    title: Mapped[str] = mapped_column(String(200))
    # Plain text (rendered as text, never as HTML).
    description: Mapped[str | None] = mapped_column(Text)
    assignment_date: Mapped[date] = mapped_column(Date)
    attachment_file_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("files.id", ondelete="RESTRICT")
    )
    submitted_by_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("users.id", ondelete="RESTRICT")
    )
    status: Mapped[DailyAssignmentStatus] = mapped_column(
        str_enum(DailyAssignmentStatus, "daily_assignment_status"),
        default=DailyAssignmentStatus.SUBMITTED,
    )
    remark: Mapped[str | None] = mapped_column(Text)
    evaluated_by_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("users.id", ondelete="RESTRICT")
    )
    evaluated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    class_section: Mapped[ClassSection] = relationship(lazy="selectin")
    subject: Mapped[Subject] = relationship(lazy="selectin")
    student: Mapped[Student] = relationship(lazy="selectin")
    attachment: Mapped[StoredFile | None] = relationship(lazy="selectin")
