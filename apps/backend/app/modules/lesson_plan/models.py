"""Lesson plan tables (legacy ``lesson``, ``topic``, ``subject_syllabus``,
``lesson_plan_forum``).

lessons (year x class-section x subject) -> topics (completion date = syllabus status)
-> plan entries (a dated, optionally timetable-linked teaching plan for a topic) -> comments.

Deletes: lessons, topics and entries are soft deleted and refused while they have children;
comments are soft deleted. Every FK is ``ON DELETE RESTRICT``.
"""

from __future__ import annotations

from datetime import date, time
from enum import StrEnum

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    Date,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    Time,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.db import Base, IdMixin, SoftDeleteMixin, TimestampMixin, str_enum
from app.modules.core_academics.models import ClassSection, Subject
from app.modules.core_staff.models import Staff
from app.modules.files.models import StoredFile


class LessonPlanCommentAuthor(StrEnum):
    STAFF = "staff"
    STUDENT = "student"
    PARENT = "parent"


class LessonPlanLesson(IdMixin, TimestampMixin, SoftDeleteMixin, Base):
    __tablename__ = "lesson_plan_lessons"
    __table_args__ = (
        Index(
            "uq_lesson_plan_lessons_scope_name",
            "academic_year_id",
            "class_section_id",
            "subject_id",
            func.lower(text("name")),
            unique=True,
            postgresql_where=text("deleted_at IS NULL"),
        ),
        Index("ix_lesson_plan_lessons_scope", "academic_year_id", "class_section_id", "subject_id"),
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
    name: Mapped[str] = mapped_column(String(200))
    sort_order: Mapped[int] = mapped_column(Integer, default=0, server_default=text("0"))
    created_by_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("users.id", ondelete="RESTRICT")
    )

    class_section: Mapped[ClassSection] = relationship(lazy="selectin")
    subject: Mapped[Subject] = relationship(lazy="selectin")


class LessonPlanTopic(IdMixin, TimestampMixin, SoftDeleteMixin, Base):
    """A topic of a lesson. ``completed_on`` set = completed (syllabus status)."""

    __tablename__ = "lesson_plan_topics"
    __table_args__ = (
        Index(
            "uq_lesson_plan_topics_lesson_name",
            "lesson_id",
            func.lower(text("name")),
            unique=True,
            postgresql_where=text("deleted_at IS NULL"),
        ),
    )

    lesson_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("lesson_plan_lessons.id", ondelete="RESTRICT"), index=True
    )
    name: Mapped[str] = mapped_column(String(200))
    sort_order: Mapped[int] = mapped_column(Integer, default=0, server_default=text("0"))
    completed_on: Mapped[date | None] = mapped_column(Date)
    completed_by_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("users.id", ondelete="RESTRICT")
    )

    lesson: Mapped[LessonPlanLesson] = relationship(lazy="selectin")


class LessonPlanEntry(IdMixin, TimestampMixin, SoftDeleteMixin, Base):
    """One teaching plan: a topic taught on a date (optionally in a timetable period)."""

    __tablename__ = "lesson_plan_entries"
    __table_args__ = (
        CheckConstraint("time_from < time_to", name="times_ordered"),
        Index("ix_lesson_plan_entries_scope_date", "class_section_id", "plan_date"),
        Index("ix_lesson_plan_entries_staff_date", "staff_id", "plan_date"),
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
    lesson_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("lesson_plan_lessons.id", ondelete="RESTRICT"), index=True
    )
    topic_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("lesson_plan_topics.id", ondelete="RESTRICT"), index=True
    )
    staff_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("staff.id", ondelete="RESTRICT")
    )
    timetable_entry_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("timetable_entries.id", ondelete="RESTRICT"), index=True
    )
    plan_date: Mapped[date] = mapped_column(Date)
    time_from: Mapped[time] = mapped_column(Time)
    time_to: Mapped[time] = mapped_column(Time)
    sub_topic: Mapped[str | None] = mapped_column(String(500))
    # Rich text fields, sanitised with the allowlist before storage.
    teaching_method: Mapped[str | None] = mapped_column(Text)
    general_objectives: Mapped[str | None] = mapped_column(Text)
    previous_knowledge: Mapped[str | None] = mapped_column(Text)
    comprehensive_questions: Mapped[str | None] = mapped_column(Text)
    presentation: Mapped[str | None] = mapped_column(Text)
    # Allowlisted (YouTube / Vimeo) and normalised; the embed URL is derived from it.
    lecture_video_url: Mapped[str | None] = mapped_column(String(500))
    created_by_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("users.id", ondelete="RESTRICT")
    )

    class_section: Mapped[ClassSection] = relationship(lazy="selectin")
    subject: Mapped[Subject] = relationship(lazy="selectin")
    lesson: Mapped[LessonPlanLesson] = relationship(lazy="selectin")
    topic: Mapped[LessonPlanTopic] = relationship(lazy="selectin")
    staff: Mapped[Staff | None] = relationship(lazy="selectin")
    attachments: Mapped[list[LessonPlanEntryAttachment]] = relationship(
        lazy="selectin", order_by="LessonPlanEntryAttachment.id"
    )


class LessonPlanEntryAttachment(IdMixin, TimestampMixin, Base):
    __tablename__ = "lesson_plan_entry_attachments"
    __table_args__ = (UniqueConstraint("entry_id", "file_id"),)

    entry_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("lesson_plan_entries.id", ondelete="RESTRICT"), index=True
    )
    file_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("files.id", ondelete="RESTRICT"))

    file: Mapped[StoredFile] = relationship(lazy="selectin")


class LessonPlanComment(IdMixin, TimestampMixin, SoftDeleteMixin, Base):
    """Discussion on a plan entry by staff, students and parents (legacy forum)."""

    __tablename__ = "lesson_plan_comments"

    entry_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("lesson_plan_entries.id", ondelete="RESTRICT"), index=True
    )
    author_user_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("users.id", ondelete="RESTRICT")
    )
    author_kind: Mapped[LessonPlanCommentAuthor] = mapped_column(
        str_enum(LessonPlanCommentAuthor, "lesson_plan_comment_author")
    )
    # The student the comment was made for (portal comments).
    student_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("students.id", ondelete="RESTRICT")
    )
    # Plain text (rendered as text).
    message: Mapped[str] = mapped_column(Text)
