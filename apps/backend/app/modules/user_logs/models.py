"""Login history (legacy ``userlog``): every sign-in attempt, successful or not.

Legacy only logged successful logins; failed, locked and disabled-account attempts are
recorded too (written by ``app.modules.auth.service.login``). Entries are never edited or
deleted one by one: a retention job and a super-admin purge remove old ones.
"""

from __future__ import annotations

from enum import StrEnum

from sqlalchemy import BigInteger, Boolean, CheckConstraint, ForeignKey, Index, Integer, String
from sqlalchemy import text as sql_text
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base, IdMixin, TimestampMixin, str_enum
from app.modules.users.models import UserType


class LoginResult(StrEnum):
    SUCCESS = "success"
    INVALID_CREDENTIALS = "invalid_credentials"
    LOCKED = "locked"  # too many failures (throttled)
    DISABLED = "disabled"  # correct password, but the account or portal is disabled


class UserLogEntry(IdMixin, TimestampMixin, Base):
    __tablename__ = "user_log_entries"
    __table_args__ = (
        Index("ix_user_log_entries_created_at", "created_at"),
        Index("ix_user_log_entries_user_created", "user_id", "created_at"),
    )

    # SET NULL like audit_logs: the history survives a user hard-delete; ``username`` keeps
    # what was typed.
    user_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("users.id", ondelete="SET NULL")
    )
    username: Mapped[str] = mapped_column(String(255))
    user_type: Mapped[UserType | None] = mapped_column(str_enum(UserType, "user_log_user_type"))
    role_name: Mapped[str | None] = mapped_column(String(100))
    result: Mapped[LoginResult] = mapped_column(str_enum(LoginResult, "login_result"))
    ip_address: Mapped[str | None] = mapped_column(String(64))
    user_agent: Mapped[str | None] = mapped_column(String(512))


class UserLogSettings(IdMixin, TimestampMixin, Base):
    __tablename__ = "user_log_settings"
    __table_args__ = (
        CheckConstraint("singleton", name="singleton_true"),
        CheckConstraint("retention_days BETWEEN 30 AND 3650", name="retention_days_range"),
    )

    singleton: Mapped[bool] = mapped_column(
        Boolean, default=True, server_default=sql_text("true"), unique=True
    )
    # Entries older than this are deleted by the daily retention job.
    retention_days: Mapped[int] = mapped_column(Integer, default=365, server_default="365")
