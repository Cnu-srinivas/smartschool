"""The single school settings row (legacy ``sch_settings``, trimmed to what the rewrite uses)."""

from __future__ import annotations

from enum import StrEnum
from typing import Any

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    ForeignKey,
    SmallInteger,
    String,
    Text,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base, IdMixin, TimestampMixin, str_enum


class AttendanceMode(StrEnum):
    DAILY = "daily"
    PERIOD = "period"


class CurrencyPosition(StrEnum):
    BEFORE = "before"
    AFTER = "after"


class SchoolSettings(IdMixin, TimestampMixin, Base):
    __tablename__ = "school_settings"
    __table_args__ = (
        CheckConstraint("singleton", name="singleton_true"),
        CheckConstraint("start_month BETWEEN 1 AND 12", name="start_month_range"),
        CheckConstraint("week_start_day BETWEEN 0 AND 6", name="week_start_day_range"),
    )

    # Exactly one row: unique + CHECK(singleton).
    singleton: Mapped[bool] = mapped_column(
        Boolean, default=True, server_default=text("true"), unique=True
    )

    # Profile
    name: Mapped[str] = mapped_column(String(200))
    code: Mapped[str | None] = mapped_column(String(50))
    address: Mapped[str | None] = mapped_column(Text)
    phone: Mapped[str | None] = mapped_column(String(50))
    email: Mapped[str | None] = mapped_column(String(255))
    website: Mapped[str | None] = mapped_column(String(255))
    logo_file_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("files.id", ondelete="RESTRICT")
    )

    # Localisation
    currency_code: Mapped[str] = mapped_column(String(3))
    currency_symbol: Mapped[str] = mapped_column(String(8))
    currency_position: Mapped[CurrencyPosition] = mapped_column(
        str_enum(CurrencyPosition, "currency_position"), default=CurrencyPosition.BEFORE
    )
    timezone: Mapped[str] = mapped_column(String(64))
    date_format: Mapped[str] = mapped_column(String(32))
    locale: Mapped[str] = mapped_column(String(16))
    is_rtl: Mapped[bool] = mapped_column(Boolean, default=False, server_default=text("false"))
    start_month: Mapped[int] = mapped_column(SmallInteger, default=4, server_default=text("4"))
    # 0 = Monday ... 6 = Sunday
    week_start_day: Mapped[int] = mapped_column(SmallInteger, default=0, server_default=text("0"))

    # Academic
    current_academic_year_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("academic_years.id", ondelete="RESTRICT")
    )
    attendance_mode: Mapped[AttendanceMode] = mapped_column(
        str_enum(AttendanceMode, "attendance_mode"), default=AttendanceMode.DAILY
    )

    # Feature toggles: {module_key: bool} for staff modules (see core.permissions.CATALOG)
    # and {feature_key: bool} for the student and parent portals (PORTAL_FEATURES).
    modules: Mapped[dict[str, bool]] = mapped_column(JSONB, default=dict)
    student_portal: Mapped[dict[str, bool]] = mapped_column(JSONB, default=dict)
    parent_portal: Mapped[dict[str, bool]] = mapped_column(JSONB, default=dict)
    student_panel_login: Mapped[bool] = mapped_column(
        Boolean, default=True, server_default=text("true")
    )
    parent_panel_login: Mapped[bool] = mapped_column(
        Boolean, default=True, server_default=text("true")
    )
    maintenance_mode: Mapped[bool] = mapped_column(
        Boolean, default=False, server_default=text("false")
    )
    # Module-specific knobs (fees, ID generation, ...) owned by module agents, namespaced
    # by module key, e.g. {"fees": {"lock_grace_period": 5}}.
    extra: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
