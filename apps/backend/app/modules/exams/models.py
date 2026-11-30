"""Offline examinations: grading scales, divisions, exam groups, exams, schedule, students,
marks, links (weighted consolidation) and print templates.

Design notes (vs legacy ``grades`` / ``exam_group_*`` tables):
- Grade bands store ``min_percent`` / ``max_percent`` with their natural meaning, both
  inclusive, validated to be non-overlapping and to cover 0-100 (legacy had the columns
  inverted and never validated overlaps or gaps).
- Results are never stored except the rank snapshot (``exam_students.rank``, written by
  "generate rank"); totals, grades and pass/fail are computed by ``computation.py``.
- ``exam_marks`` is unique per (exam student, exam subject) in the database (legacy: PHP only)
  and ``marks`` is required exactly when the status is ``present``.
"""

from __future__ import annotations

from datetime import date, datetime, time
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
    Integer,
    Numeric,
    String,
    Text,
    Time,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.db import Base, IdMixin, SoftDeleteMixin, TimestampMixin, str_enum


class ExamType(StrEnum):
    MARKS = "marks"
    GRADE_ONLY = "grade_only"
    GPA = "gpa"
    AVERAGE = "average"


class RankMethod(StrEnum):
    COMPETITION = "competition"  # 1, 1, 3
    DENSE = "dense"  # 1, 1, 2


class AbsentPolicy(StrEnum):
    FAIL = "fail"  # absent = 0 marks, counted, subject failed
    EXCLUDE = "exclude"  # absent subject is left out like an exemption


class MarkStatus(StrEnum):
    PRESENT = "present"
    ABSENT = "absent"
    EXEMPT = "exempt"


class TemplateKind(StrEnum):
    ADMIT_CARD = "admit_card"
    MARKSHEET = "marksheet"


def _name_index(table: str, *cols: str) -> Index:
    return Index(
        f"uq_{table}_name_lower",
        *cols,
        func.lower(text("name")),
        unique=True,
        postgresql_where=text("deleted_at IS NULL"),
    )


class GradingScale(IdMixin, TimestampMixin, SoftDeleteMixin, Base):
    __tablename__ = "grading_scales"
    __table_args__ = (_name_index("grading_scales"),)

    name: Mapped[str] = mapped_column(String(100))
    description: Mapped[str | None] = mapped_column(Text)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, server_default=text("true"))

    bands: Mapped[list[GradingBand]] = relationship(
        lazy="selectin",
        cascade="all, delete-orphan",
        order_by="GradingBand.min_percent",
    )


class GradingBand(IdMixin, TimestampMixin, Base):
    """A grade band: ``min_percent <= percentage <= max_percent`` (both inclusive, 2 dp)."""

    __tablename__ = "grading_bands"
    __table_args__ = (
        CheckConstraint(
            "min_percent >= 0 AND max_percent <= 100 AND min_percent <= max_percent",
            name="bounds",
        ),
        UniqueConstraint("grading_scale_id", "min_percent"),
    )

    # Bands are owned by their scale and replaced as a whole (association-like: CASCADE).
    grading_scale_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("grading_scales.id", ondelete="CASCADE"), index=True
    )
    min_percent: Mapped[Decimal] = mapped_column(Numeric(5, 2))
    max_percent: Mapped[Decimal] = mapped_column(Numeric(5, 2))
    grade: Mapped[str] = mapped_column(String(10))
    grade_point: Mapped[Decimal | None] = mapped_column(Numeric(4, 2))
    remark: Mapped[str | None] = mapped_column(String(100))


class MarkDivision(IdMixin, TimestampMixin, Base):
    """Division by overall percentage (e.g. First 60-100). Both bounds inclusive."""

    __tablename__ = "mark_divisions"
    __table_args__ = (
        CheckConstraint(
            "min_percent >= 0 AND max_percent <= 100 AND min_percent <= max_percent",
            name="bounds",
        ),
        Index("uq_mark_divisions_name_lower", func.lower(text("name")), unique=True),
    )

    name: Mapped[str] = mapped_column(String(50))
    min_percent: Mapped[Decimal] = mapped_column(Numeric(5, 2))
    max_percent: Mapped[Decimal] = mapped_column(Numeric(5, 2))


class ExamGroup(IdMixin, TimestampMixin, SoftDeleteMixin, Base):
    __tablename__ = "exam_groups"
    __table_args__ = (
        _name_index("exam_groups"),
        CheckConstraint(
            "consolidated_pass_percent IS NULL OR consolidated_pass_percent BETWEEN 0 AND 100",
            name="pass_percent_range",
        ),
    )

    name: Mapped[str] = mapped_column(String(100))
    exam_type: Mapped[ExamType] = mapped_column(str_enum(ExamType, "exam_type"))
    grading_scale_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("grading_scales.id", ondelete="RESTRICT"), index=True
    )
    rank_method: Mapped[RankMethod] = mapped_column(
        str_enum(RankMethod, "exam_rank_method"), default=RankMethod.COMPETITION
    )
    absent_policy: Mapped[AbsentPolicy] = mapped_column(
        str_enum(AbsentPolicy, "exam_absent_policy"), default=AbsentPolicy.FAIL
    )
    # Pass mark for the weighted consolidated result of linked exams (optional).
    consolidated_pass_percent: Mapped[Decimal | None] = mapped_column(Numeric(5, 2))
    description: Mapped[str | None] = mapped_column(Text)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, server_default=text("true"))


class Exam(IdMixin, TimestampMixin, SoftDeleteMixin, Base):
    __tablename__ = "exams"
    __table_args__ = (
        Index(
            "uq_exams_group_year_name",
            "exam_group_id",
            "academic_year_id",
            func.lower(text("name")),
            unique=True,
            postgresql_where=text("deleted_at IS NULL"),
        ),
        CheckConstraint(
            "overall_pass_percent IS NULL OR overall_pass_percent BETWEEN 0 AND 100",
            name="pass_percent_range",
        ),
    )

    exam_group_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("exam_groups.id", ondelete="RESTRICT"), index=True
    )
    academic_year_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("academic_years.id", ondelete="RESTRICT"), index=True
    )
    name: Mapped[str] = mapped_column(String(100))
    description: Mapped[str | None] = mapped_column(Text)
    overall_pass_percent: Mapped[Decimal | None] = mapped_column(Numeric(5, 2))
    use_exam_roll_no: Mapped[bool] = mapped_column(
        Boolean, default=False, server_default=text("false")
    )
    is_published: Mapped[bool] = mapped_column(Boolean, default=False, server_default=text("false"))
    published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    published_by_user_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("users.id", ondelete="RESTRICT")
    )
    ranks_generated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, server_default=text("true"))


class ExamGroupLink(IdMixin, TimestampMixin, Base):
    """Linked exams of a group (per academic year) with weightages summing to 100."""

    __tablename__ = "exam_group_links"
    __table_args__ = (
        UniqueConstraint("exam_group_id", "exam_id"),
        CheckConstraint("weightage > 0 AND weightage <= 100", name="weightage_range"),
    )

    exam_group_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("exam_groups.id", ondelete="RESTRICT"), index=True
    )
    exam_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("exams.id", ondelete="RESTRICT"), index=True
    )
    weightage: Mapped[Decimal] = mapped_column(Numeric(5, 2))


class ExamSubject(IdMixin, TimestampMixin, Base):
    """A subject paper of an exam for one class-section (the schedule row)."""

    __tablename__ = "exam_subjects"
    __table_args__ = (
        UniqueConstraint("exam_id", "class_section_id", "subject_id"),
        CheckConstraint("max_marks > 0", name="max_positive"),
        CheckConstraint("pass_marks >= 0 AND pass_marks <= max_marks", name="pass_within_max"),
        CheckConstraint("credit_hours >= 0", name="credit_non_negative"),
        CheckConstraint(
            "duration_minutes IS NULL OR duration_minutes > 0", name="duration_positive"
        ),
    )

    exam_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("exams.id", ondelete="RESTRICT"), index=True
    )
    class_section_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("class_sections.id", ondelete="RESTRICT"), index=True
    )
    subject_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("subjects.id", ondelete="RESTRICT"), index=True
    )
    exam_date: Mapped[date | None] = mapped_column(Date, index=True)
    start_time: Mapped[time | None] = mapped_column(Time)
    duration_minutes: Mapped[int | None] = mapped_column(Integer)
    room: Mapped[str | None] = mapped_column(String(50))
    max_marks: Mapped[Decimal] = mapped_column(Numeric(6, 2))
    pass_marks: Mapped[Decimal] = mapped_column(Numeric(6, 2))
    credit_hours: Mapped[Decimal] = mapped_column(
        Numeric(4, 2), default=Decimal("0"), server_default=text("0")
    )
    sort_order: Mapped[int] = mapped_column(Integer, default=0, server_default=text("0"))


class ExamStudent(IdMixin, TimestampMixin, Base):
    __tablename__ = "exam_students"
    __table_args__ = (UniqueConstraint("exam_id", "enrollment_id"),)

    exam_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("exams.id", ondelete="RESTRICT"), index=True
    )
    enrollment_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("enrollments.id", ondelete="RESTRICT"), index=True
    )
    exam_roll_no: Mapped[str | None] = mapped_column(String(20))
    teacher_remark: Mapped[str | None] = mapped_column(Text)
    # Snapshot written by "generate rank" (live results always compute ranks).
    rank: Mapped[int | None] = mapped_column(Integer)


class ExamMark(IdMixin, TimestampMixin, Base):
    __tablename__ = "exam_marks"
    __table_args__ = (
        UniqueConstraint("exam_student_id", "exam_subject_id"),
        CheckConstraint(
            "(status = 'present' AND marks IS NOT NULL AND marks >= 0)"
            " OR (status <> 'present' AND marks IS NULL)",
            name="marks_match_status",
        ),
    )

    exam_student_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("exam_students.id", ondelete="RESTRICT"), index=True
    )
    exam_subject_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("exam_subjects.id", ondelete="RESTRICT"), index=True
    )
    status: Mapped[MarkStatus] = mapped_column(str_enum(MarkStatus, "exam_mark_status"))
    marks: Mapped[Decimal | None] = mapped_column(Numeric(6, 2))
    note: Mapped[str | None] = mapped_column(String(255))
    entered_by_user_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("users.id", ondelete="RESTRICT")
    )


class ExamPrintTemplate(IdMixin, TimestampMixin, SoftDeleteMixin, Base):
    """Admit card / marksheet layout options (legacy template_admitcards / template_marksheets)."""

    __tablename__ = "exam_print_templates"
    __table_args__ = (
        Index(
            "uq_exam_print_templates_default",
            "kind",
            unique=True,
            postgresql_where=text("is_default AND deleted_at IS NULL"),
        ),
    )

    kind: Mapped[TemplateKind] = mapped_column(str_enum(TemplateKind, "exam_template_kind"))
    name: Mapped[str] = mapped_column(String(100))
    heading: Mapped[str | None] = mapped_column(String(200))
    subheading: Mapped[str | None] = mapped_column(String(200))
    footer_text: Mapped[str | None] = mapped_column(Text)
    signature_left: Mapped[str | None] = mapped_column(String(100))
    signature_middle: Mapped[str | None] = mapped_column(String(100))
    signature_right: Mapped[str | None] = mapped_column(String(100))
    show_logo: Mapped[bool] = mapped_column(Boolean, default=True, server_default=text("true"))
    show_rank: Mapped[bool] = mapped_column(Boolean, default=True, server_default=text("true"))
    show_grade: Mapped[bool] = mapped_column(Boolean, default=True, server_default=text("true"))
    show_division: Mapped[bool] = mapped_column(
        Boolean, default=False, server_default=text("false")
    )
    show_teacher_remark: Mapped[bool] = mapped_column(
        Boolean, default=True, server_default=text("true")
    )
    is_default: Mapped[bool] = mapped_column(Boolean, default=False, server_default=text("false"))
