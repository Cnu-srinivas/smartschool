"""Academic years (legacy ``sessions``). The current one lives in school settings."""

from __future__ import annotations

from datetime import date

from sqlalchemy import Boolean, CheckConstraint, Date, String, text
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base, IdMixin, TimestampMixin


class AcademicYear(IdMixin, TimestampMixin, Base):
    __tablename__ = "academic_years"
    __table_args__ = (CheckConstraint("start_date < end_date", name="dates_ordered"),)

    name: Mapped[str] = mapped_column(String(20), unique=True)
    start_date: Mapped[date] = mapped_column(Date)
    end_date: Mapped[date] = mapped_column(Date)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, server_default=text("true"))
