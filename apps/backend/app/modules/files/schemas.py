from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel

from app.core.schemas import ORMModel


class FileRead(ORMModel):
    id: int
    original_name: str
    content_type: str
    extension: str
    size_bytes: int
    category: str
    is_public: bool
    uploaded_by_id: int | None
    created_at: datetime


class SignedUrlRead(BaseModel):
    url: str
    expires_at: datetime
