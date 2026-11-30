from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, Field

from app.core.schemas import InputModel, ORMModel
from app.modules.backups.models import BackupStatus, BackupTrigger


class BackupRead(ORMModel):
    id: int
    filename: str
    status: BackupStatus
    trigger: BackupTrigger
    size_bytes: int | None
    sha256: str | None
    error: str | None
    started_at: datetime | None
    finished_at: datetime | None
    created_by_id: int | None
    created_at: datetime


class BackupSettingsRead(ORMModel):
    retention_count: int
    schedule_enabled: bool
    schedule_hour: int
    pg_dump_available: bool
    updated_at: datetime | None = None


class BackupSettingsUpdate(InputModel):
    retention_count: int = Field(ge=1, le=100)
    schedule_enabled: bool
    schedule_hour: int = Field(ge=0, le=23)


class RestoreCommand(BaseModel):
    """How to restore a backup (restores are CLI-only, never over HTTP)."""

    command: str
    steps: list[str]
