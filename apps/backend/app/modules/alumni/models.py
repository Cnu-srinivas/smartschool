"""Alumni tables.

An alumnus is not stored: it is any student whose **latest** enrollment has the status
``alumni`` or ``left`` (pass-out year = that enrollment's academic year, class = its class).
Only the extras that staff maintain are stored here.
"""

from __future__ import annotations

from datetime import date, datetime

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Integer,
    String,
    Text,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base, IdMixin, SoftDeleteMixin, TimestampMixin


class AlumniProfile(IdMixin, TimestampMixin, Base):
    """Post-school contact and occupation details (legacy ``alumni_students``)."""

    __tablename__ = "alumni_profiles"

    student_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("students.id", ondelete="RESTRICT"), unique=True
    )
    current_email: Mapped[str | None] = mapped_column(String(255))
    current_phone: Mapped[str | None] = mapped_column(String(30))
    occupation: Mapped[str | None] = mapped_column(String(150))
    organisation: Mapped[str | None] = mapped_column(String(200))
    address: Mapped[str | None] = mapped_column(Text)
    notes: Mapped[str | None] = mapped_column(Text)
    photo_file_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("files.id", ondelete="RESTRICT")
    )
    updated_by_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("users.id", ondelete="RESTRICT")
    )


class AlumniEvent(IdMixin, TimestampMixin, SoftDeleteMixin, Base):
    """An event for alumni. Audience: every alumnus, or those of a pass-out year and/or class."""

    __tablename__ = "alumni_events"
    __table_args__ = (
        CheckConstraint("end_date IS NULL OR end_date >= event_date", name="dates_ordered"),
    )

    title: Mapped[str] = mapped_column(String(200))
    event_date: Mapped[date] = mapped_column(Date, index=True)
    end_date: Mapped[date | None] = mapped_column(Date)
    venue: Mapped[str | None] = mapped_column(String(200))
    description_html: Mapped[str] = mapped_column(Text, default="", server_default=text("''"))
    pass_out_year_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("academic_years.id", ondelete="RESTRICT")
    )
    class_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("classes.id", ondelete="RESTRICT")
    )
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, server_default=text("true"))
    # Each "notify again" starts a new round, so the dedupe key changes on purpose.
    notification_round: Mapped[int] = mapped_column(Integer, default=0, server_default=text("0"))
    notified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_by_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("users.id", ondelete="RESTRICT")
    )


class AlumniEventPhoto(IdMixin, TimestampMixin, Base):
    __tablename__ = "alumni_event_photos"

    event_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("alumni_events.id", ondelete="RESTRICT"), index=True
    )
    file_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("files.id", ondelete="RESTRICT"))
    caption: Mapped[str | None] = mapped_column(String(200))
