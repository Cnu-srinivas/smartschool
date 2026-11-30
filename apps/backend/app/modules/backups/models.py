"""Database backups (legacy ``backup/database_backup/*.sql``).

A backup is a ``pg_dump --format=custom`` archive kept in the configured storage (local or
S3) under ``backups/...``; the rows below track them. Restoring is never exposed over HTTP:
see ``app/modules/backups/restore.py`` (CLI with explicit confirmation).
"""

from __future__ import annotations

from datetime import datetime
from enum import StrEnum

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    SmallInteger,
    String,
    Text,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base, IdMixin, TimestampMixin, str_enum


class BackupStatus(StrEnum):
    PENDING = "pending"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"


class BackupTrigger(StrEnum):
    MANUAL = "manual"
    SCHEDULED = "scheduled"


class BackupArchive(IdMixin, TimestampMixin, Base):
    __tablename__ = "backup_archives"
    __table_args__ = (Index("ix_backup_archives_status_created", "status", "created_at"),)

    filename: Mapped[str] = mapped_column(String(200))
    storage_key: Mapped[str | None] = mapped_column(String(500), unique=True)
    status: Mapped[BackupStatus] = mapped_column(
        str_enum(BackupStatus, "backup_status"), default=BackupStatus.PENDING
    )
    trigger: Mapped[BackupTrigger] = mapped_column(
        str_enum(BackupTrigger, "backup_trigger"), default=BackupTrigger.MANUAL
    )
    size_bytes: Mapped[int | None] = mapped_column(BigInteger)
    sha256: Mapped[str | None] = mapped_column(String(64))
    error: Mapped[str | None] = mapped_column(Text)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_by_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("users.id", ondelete="RESTRICT")
    )


class BackupSettings(IdMixin, TimestampMixin, Base):
    __tablename__ = "backup_settings"
    __table_args__ = (
        CheckConstraint("singleton", name="singleton_true"),
        CheckConstraint("retention_count BETWEEN 1 AND 100", name="retention_range"),
        CheckConstraint("schedule_hour BETWEEN 0 AND 23", name="schedule_hour_range"),
    )

    singleton: Mapped[bool] = mapped_column(
        Boolean, default=True, server_default=text("true"), unique=True
    )
    # Completed backups kept; older ones are deleted after each successful backup.
    retention_count: Mapped[int] = mapped_column(SmallInteger, default=7, server_default="7")
    schedule_enabled: Mapped[bool] = mapped_column(
        Boolean, default=False, server_default=text("false")
    )
    # Hour of day in the school's timezone.
    schedule_hour: Mapped[int] = mapped_column(SmallInteger, default=1, server_default="1")
