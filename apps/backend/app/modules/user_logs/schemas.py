from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, Field

from app.core.schemas import InputModel, ORMModel
from app.modules.user_logs.models import LoginResult
from app.modules.users.models import UserType


class UserLogRead(ORMModel):
    id: int
    user_id: int | None
    username: str
    user_type: UserType | None
    role_name: str | None
    result: LoginResult
    ip_address: str | None
    user_agent: str | None
    created_at: datetime


class UserLogSettingsRead(ORMModel):
    retention_days: int
    updated_at: datetime | None = None


class UserLogSettingsUpdate(InputModel):
    retention_days: int = Field(ge=30, le=3650)


class UserLogPurgeRequest(InputModel):
    older_than_days: int = Field(ge=1, le=3650)


class UserLogPurgeResult(BaseModel):
    deleted: int
    cutoff: datetime
