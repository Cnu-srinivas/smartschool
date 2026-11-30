"""Online examinations: question bank, exams, assigned students, attempts and answers.

Design notes (vs legacy ``questions`` / ``onlineexam*`` tables, docs/22 §11):
- Options are rows (``online_exam_question_options``) with an ``is_correct`` flag; true/false
  questions get two generated options, so every objective question is scored the same way
  (the set of selected option ids). Legacy stored ``opt_a``..``opt_e`` columns + a ``correct``
  string/JSON.
- An attempt is created **on start** with a server-side ``deadline_at``
  (``min(started_at + duration, ends_at)``). Answers are unique per (attempt, exam item), so
  autosave is an idempotent upsert and a second attempt never appends to the first.
- Scores are stored on the attempt (recomputed on submit and after each evaluation);
  pass/fail and ranks are derived when results are read.
"""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from enum import StrEnum
from typing import Any

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy import text as sql_text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.db import Base, IdMixin, SoftDeleteMixin, TimestampMixin, str_enum


class OnlineQuestionType(StrEnum):
    SINGLE_CHOICE = "single_choice"
    MULTIPLE_CHOICE = "multiple_choice"
    TRUE_FALSE = "true_false"
    DESCRIPTIVE = "descriptive"


class OnlineQuestionLevel(StrEnum):
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"


class OnlineAttemptStatus(StrEnum):
    IN_PROGRESS = "in_progress"
    SUBMITTED = "submitted"


OBJECTIVE_TYPES = frozenset(
    {
        OnlineQuestionType.SINGLE_CHOICE,
        OnlineQuestionType.MULTIPLE_CHOICE,
        OnlineQuestionType.TRUE_FALSE,
    }
)


class OnlineExamQuestion(IdMixin, TimestampMixin, SoftDeleteMixin, Base):
    """A question in the bank (reusable across exams)."""

    __tablename__ = "online_exam_questions"
    __table_args__ = (
        CheckConstraint("word_limit IS NULL OR word_limit > 0", name="word_limit_positive"),
    )

    subject_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("subjects.id", ondelete="RESTRICT"), index=True
    )
    class_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("classes.id", ondelete="RESTRICT"), index=True
    )
    question_type: Mapped[OnlineQuestionType] = mapped_column(
        str_enum(OnlineQuestionType, "online_question_type"), index=True
    )
    level: Mapped[OnlineQuestionLevel] = mapped_column(
        str_enum(OnlineQuestionLevel, "online_question_level"), default=OnlineQuestionLevel.MEDIUM
    )
    # Sanitised (allowlist) HTML.
    question_html: Mapped[str] = mapped_column(Text)
    image_file_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("files.id", ondelete="RESTRICT")
    )
    # Shown to students in the post-publish review (sanitised HTML).
    explanation_html: Mapped[str | None] = mapped_column(Text)
    # Descriptive questions only: maximum number of words in the answer.
    word_limit: Mapped[int | None] = mapped_column(Integer)
    created_by_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("users.id", ondelete="RESTRICT"), index=True
    )

    options: Mapped[list[OnlineExamQuestionOption]] = relationship(
        lazy="selectin",
        order_by=lambda: [OnlineExamQuestionOption.sort_order, OnlineExamQuestionOption.id],
        viewonly=True,
    )


class OnlineExamQuestionOption(IdMixin, TimestampMixin, Base):
    __tablename__ = "online_exam_question_options"

    question_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("online_exam_questions.id", ondelete="RESTRICT"), index=True
    )
    # Plain text (rendered escaped).
    text: Mapped[str] = mapped_column(String(1000))
    is_correct: Mapped[bool] = mapped_column(
        Boolean, default=False, server_default=sql_text("false")
    )
    sort_order: Mapped[int] = mapped_column(Integer, default=0, server_default=sql_text("0"))


class OnlineExam(IdMixin, TimestampMixin, SoftDeleteMixin, Base):
    __tablename__ = "online_exams"
    __table_args__ = (
        CheckConstraint("ends_at > starts_at", name="window_order"),
        CheckConstraint("duration_minutes > 0", name="duration_positive"),
        CheckConstraint("attempts_allowed > 0", name="attempts_positive"),
        CheckConstraint(
            "passing_percent >= 0 AND passing_percent <= 100", name="passing_percent_range"
        ),
    )

    academic_year_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("academic_years.id", ondelete="RESTRICT"), index=True
    )
    title: Mapped[str] = mapped_column(String(200))
    # Sanitised HTML shown on the start page.
    instructions_html: Mapped[str | None] = mapped_column(Text)
    starts_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    ends_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    duration_minutes: Mapped[int] = mapped_column(Integer)
    attempts_allowed: Mapped[int] = mapped_column(Integer, default=1, server_default=sql_text("1"))
    passing_percent: Mapped[Decimal] = mapped_column(Numeric(5, 2))
    negative_marking: Mapped[bool] = mapped_column(
        Boolean, default=False, server_default=sql_text("false")
    )
    shuffle_questions: Mapped[bool] = mapped_column(
        Boolean, default=False, server_default=sql_text("false")
    )
    shuffle_options: Mapped[bool] = mapped_column(
        Boolean, default=False, server_default=sql_text("false")
    )
    # Visible to the assigned students (inside the window) once published.
    is_published: Mapped[bool] = mapped_column(
        Boolean, default=False, server_default=sql_text("false"), index=True
    )
    results_published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_by_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("users.id", ondelete="RESTRICT"), index=True
    )

    @property
    def results_published(self) -> bool:
        return self.results_published_at is not None


class OnlineExamItem(IdMixin, TimestampMixin, Base):
    """A question placed in an exam, with its marks."""

    __tablename__ = "online_exam_items"
    __table_args__ = (
        UniqueConstraint("exam_id", "question_id"),
        CheckConstraint("marks > 0", name="marks_positive"),
        CheckConstraint(
            "negative_marks >= 0 AND negative_marks <= marks", name="negative_marks_range"
        ),
    )

    exam_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("online_exams.id", ondelete="RESTRICT"), index=True
    )
    question_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("online_exam_questions.id", ondelete="RESTRICT"), index=True
    )
    marks: Mapped[Decimal] = mapped_column(Numeric(6, 2))
    negative_marks: Mapped[Decimal] = mapped_column(
        Numeric(6, 2), default=Decimal("0.00"), server_default=sql_text("0")
    )
    sort_order: Mapped[int] = mapped_column(Integer, default=0, server_default=sql_text("0"))

    question: Mapped[OnlineExamQuestion] = relationship(lazy="selectin", viewonly=True)


class OnlineExamStudent(IdMixin, TimestampMixin, Base):
    """A student (enrollment) assigned to an exam."""

    __tablename__ = "online_exam_students"
    __table_args__ = (UniqueConstraint("exam_id", "enrollment_id"),)

    exam_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("online_exams.id", ondelete="RESTRICT"), index=True
    )
    enrollment_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("enrollments.id", ondelete="RESTRICT"), index=True
    )


class OnlineExamAttempt(IdMixin, TimestampMixin, Base):
    __tablename__ = "online_exam_attempts"
    __table_args__ = (
        UniqueConstraint("exam_student_id", "attempt_no"),
        Index(
            "uq_online_exam_attempts_one_open",
            "exam_student_id",
            unique=True,
            postgresql_where=sql_text("status = 'in_progress'"),
        ),
        CheckConstraint("deadline_at > started_at", name="deadline_after_start"),
    )

    exam_student_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("online_exam_students.id", ondelete="RESTRICT"), index=True
    )
    attempt_no: Mapped[int] = mapped_column(Integer)
    status: Mapped[OnlineAttemptStatus] = mapped_column(
        str_enum(OnlineAttemptStatus, "online_attempt_status"),
        default=OnlineAttemptStatus.IN_PROGRESS,
        index=True,
    )
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    deadline_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    submitted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    auto_submitted: Mapped[bool] = mapped_column(
        Boolean, default=False, server_default=sql_text("false")
    )
    # Item ids in the order shown to this attempt; option ids per item ({"<item_id>": [...]}).
    question_order: Mapped[list[int]] = mapped_column(JSONB, default=list)
    option_orders: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    # Computed on submit / evaluation (Decimal, two places).
    max_score: Mapped[Decimal | None] = mapped_column(Numeric(8, 2))
    objective_score: Mapped[Decimal | None] = mapped_column(Numeric(8, 2))
    descriptive_score: Mapped[Decimal | None] = mapped_column(Numeric(8, 2))
    negative_total: Mapped[Decimal | None] = mapped_column(Numeric(8, 2))
    score: Mapped[Decimal | None] = mapped_column(Numeric(8, 2))
    percentage: Mapped[Decimal | None] = mapped_column(Numeric(5, 2))
    pending_evaluation: Mapped[bool] = mapped_column(
        Boolean, default=False, server_default=sql_text("false")
    )
    started_by_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("users.id", ondelete="RESTRICT")
    )


class OnlineExamAnswer(IdMixin, TimestampMixin, Base):
    __tablename__ = "online_exam_answers"
    __table_args__ = (UniqueConstraint("attempt_id", "item_id"),)

    attempt_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("online_exam_attempts.id", ondelete="RESTRICT"), index=True
    )
    item_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("online_exam_items.id", ondelete="RESTRICT"), index=True
    )
    selected_option_ids: Mapped[list[int]] = mapped_column(JSONB, default=list)
    answer_text: Mapped[str | None] = mapped_column(Text)
    attachment_file_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("files.id", ondelete="RESTRICT")
    )
    # Signed: negative for a wrong objective answer under negative marking.
    marks_awarded: Mapped[Decimal | None] = mapped_column(Numeric(6, 2))
    is_correct: Mapped[bool | None] = mapped_column(Boolean)
    remark: Mapped[str | None] = mapped_column(Text)
    evaluated_by_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("users.id", ondelete="RESTRICT")
    )
    evaluated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
