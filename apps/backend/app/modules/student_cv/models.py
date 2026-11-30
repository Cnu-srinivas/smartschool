"""Student CV data (legacy ``student_work_experience``, ``student_educational_details``,
``student_skills_detail``, ``student_refrence`` and the ``resume_*`` settings tables).

One row per student. The repeatable sections are JSONB lists validated by the Pydantic
schemas (bounded item counts and lengths); the CV is always edited and printed as a whole.
Settings live in ``school_settings.extra["student_cv"]``.
"""

from __future__ import annotations

from typing import Any

from sqlalchemy import BigInteger, ForeignKey, Text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base, IdMixin, TimestampMixin


class StudentCv(IdMixin, TimestampMixin, Base):
    __tablename__ = "student_cvs"

    student_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("students.id", ondelete="RESTRICT"), unique=True
    )
    objective: Mapped[str | None] = mapped_column(Text)
    education: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, default=list)
    experience: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, default=list)
    skills: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, default=list)
    achievements: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, default=list)
    languages: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, default=list)
    hobbies: Mapped[list[str]] = mapped_column(JSONB, default=list)
    references: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, default=list)
    updated_by_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("users.id", ondelete="RESTRICT")
    )
