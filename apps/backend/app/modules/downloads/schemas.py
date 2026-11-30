"""Download center request/response schemas."""

from __future__ import annotations

from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, Field, field_validator, model_validator

from app.core.schemas import InputModel
from app.modules.downloads.models import DownloadAudienceKind
from app.modules.downloads.video_urls import VideoProvider

ShareState = Literal["upcoming", "active", "expired"]


# --- Content types --------------------------------------------------------------------------


class ContentTypeRead(BaseModel):
    id: int
    name: str
    description: str | None
    is_active: bool
    contents_count: int
    created_at: datetime
    updated_at: datetime


class ContentTypeCreate(InputModel):
    name: str = Field(min_length=1, max_length=100)
    description: str | None = Field(default=None, max_length=1000)
    is_active: bool = True


class ContentTypeUpdate(InputModel):
    name: str | None = Field(default=None, min_length=1, max_length=100)
    description: str | None = Field(default=None, max_length=1000)
    is_active: bool | None = None


# --- Contents -------------------------------------------------------------------------------


class DownloadFileRead(BaseModel):
    file_id: int
    original_name: str
    content_type: str
    size_bytes: int


class ContentTypeRef(BaseModel):
    id: int
    name: str


class ContentRead(BaseModel):
    id: int
    title: str
    content_type: ContentTypeRef
    description: str | None
    kind: Literal["file", "link"]
    file: DownloadFileRead | None
    external_url: str | None
    uploaded_by_name: str | None
    shares_count: int
    created_at: datetime


class ContentCreate(InputModel):
    title: str = Field(min_length=1, max_length=200)
    content_type_id: int = Field(ge=1)
    description: str | None = Field(default=None, max_length=2000)
    file_id: int | None = Field(default=None, ge=1)
    external_url: str | None = Field(default=None, max_length=500)

    @model_validator(mode="after")
    def _file_or_url(self) -> ContentCreate:
        has_url = bool(self.external_url and self.external_url.strip())
        if (self.file_id is None) == (not has_url):
            raise ValueError("Upload a file or enter a link (not both)")
        return self


# --- Shares ---------------------------------------------------------------------------------


class AudienceInput(InputModel):
    kind: DownloadAudienceKind
    role_id: int | None = Field(default=None, ge=1)
    class_section_id: int | None = Field(default=None, ge=1)
    student_id: int | None = Field(default=None, ge=1)

    @model_validator(mode="after")
    def _target(self) -> AudienceInput:
        required = {
            DownloadAudienceKind.ROLE: "role_id",
            DownloadAudienceKind.CLASS_SECTION: "class_section_id",
            DownloadAudienceKind.STUDENT: "student_id",
        }.get(self.kind)
        for name in ("role_id", "class_section_id", "student_id"):
            value = getattr(self, name)
            if name == required and value is None:
                raise ValueError(f"{name} is required for '{self.kind.value}'")
            if name != required and value is not None:
                raise ValueError(f"{name} is not allowed for '{self.kind.value}'")
        return self


class AudienceRead(BaseModel):
    kind: DownloadAudienceKind
    role_id: int | None
    class_section_id: int | None
    student_id: int | None
    label: str


class ShareCreate(InputModel):
    title: str = Field(min_length=1, max_length=200)
    description: str | None = Field(default=None, max_length=20_000)
    share_date: date
    valid_until: date | None = None
    content_ids: list[int] = Field(min_length=1, max_length=50)
    audiences: list[AudienceInput] = Field(min_length=1, max_length=100)

    @field_validator("content_ids")
    @classmethod
    def _unique(cls, value: list[int]) -> list[int]:
        return list(dict.fromkeys(value))


class ShareRead(BaseModel):
    id: int
    title: str
    description: str | None
    share_date: date
    valid_until: date | None
    state: ShareState
    contents: list[ContentRead]
    audiences: list[AudienceRead]
    public_link_active: bool
    public_expires_at: datetime | None
    created_by_name: str | None
    created_at: datetime


class PublicLinkCreate(InputModel):
    expires_at: datetime


class PublicLinkRead(BaseModel):
    """The token is shown once; only its hash is stored."""

    url: str
    token: str
    expires_at: datetime


class RoleOption(BaseModel):
    id: int
    name: str


class StudentOption(BaseModel):
    id: int
    full_name: str
    admission_no: str
    class_section_label: str | None


# --- Public / portal views ------------------------------------------------------------------


class SharedContentRead(BaseModel):
    id: int
    title: str
    content_type_name: str
    description: str | None
    kind: Literal["file", "link"]
    file_name: str | None
    mime_type: str | None
    size_bytes: int | None
    external_url: str | None


class SharedItemRead(BaseModel):
    id: int
    title: str
    description: str | None
    share_date: date
    valid_until: date | None
    contents: list[SharedContentRead]


class PublicShareRead(SharedItemRead):
    expires_at: datetime


# --- Video tutorials ------------------------------------------------------------------------


class VideoClassSectionRef(BaseModel):
    id: int
    label: str


class VideoRead(BaseModel):
    id: int
    title: str
    provider: VideoProvider
    video_id: str
    video_url: str
    embed_url: str
    thumbnail_url: str | None
    description: str | None
    class_sections: list[VideoClassSectionRef]
    created_by_name: str | None
    created_at: datetime
    updated_at: datetime


class VideoCreate(InputModel):
    title: str = Field(min_length=1, max_length=200)
    video_url: str = Field(min_length=1, max_length=500)
    description: str | None = Field(default=None, max_length=20_000)
    class_section_ids: list[int] = Field(min_length=1, max_length=200)

    @field_validator("class_section_ids")
    @classmethod
    def _unique(cls, value: list[int]) -> list[int]:
        return list(dict.fromkeys(value))


class VideoUpdate(InputModel):
    title: str | None = Field(default=None, min_length=1, max_length=200)
    video_url: str | None = Field(default=None, min_length=1, max_length=500)
    description: str | None = Field(default=None, max_length=20_000)
    class_section_ids: list[int] | None = Field(default=None, min_length=1, max_length=200)

    @field_validator("class_section_ids")
    @classmethod
    def _unique(cls, value: list[int] | None) -> list[int] | None:
        return list(dict.fromkeys(value)) if value is not None else None


class PortalVideoRead(BaseModel):
    id: int
    title: str
    provider: VideoProvider
    video_url: str
    embed_url: str
    thumbnail_url: str | None
    description: str | None
    created_at: datetime
