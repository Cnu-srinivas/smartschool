"""Request/response models for chat."""

from __future__ import annotations

from datetime import datetime
from enum import StrEnum

from pydantic import BaseModel, Field, model_validator

from app.core.schemas import InputModel, ORMModel
from app.modules.chat.models import ChatConversationKind

MAX_BODY = 4000
MAX_GROUP_MEMBERS = 30
POLL_INTERVAL_SECONDS = 5
POLL_MAX_INTERVAL_SECONDS = 30


class ChatUserKind(StrEnum):
    STAFF = "staff"
    STUDENT = "student"
    PARENT = "parent"


class ChatSettingsRead(ORMModel):
    staff_student_enabled: bool
    staff_parent_enabled: bool
    portal_can_start: bool
    poll_interval_seconds: int = POLL_INTERVAL_SECONDS
    poll_max_interval_seconds: int = POLL_MAX_INTERVAL_SECONDS


class ChatSettingsUpdate(InputModel):
    staff_student_enabled: bool | None = None
    staff_parent_enabled: bool | None = None
    portal_can_start: bool | None = None


class ChatPerson(BaseModel):
    user_id: int
    name: str
    kind: ChatUserKind
    detail: str | None = Field(
        default=None, description="Designation, class-section or the parent's children"
    )


class ChatFileRef(BaseModel):
    file_id: int
    original_name: str
    content_type: str
    size_bytes: int
    url: str | None


class ChatMessageRead(BaseModel):
    id: int
    conversation_id: int
    sender: ChatPerson
    is_mine: bool
    body: str
    attachment: ChatFileRef | None
    created_at: datetime


class ChatConversationRead(BaseModel):
    id: int
    kind: ChatConversationKind
    title: str
    participants: list[ChatPerson]
    last_message: ChatMessageRead | None
    last_message_at: datetime | None
    unread_count: int
    can_send: bool = Field(description="False when the chat settings no longer allow this pair")
    created_at: datetime


class ChatDirectCreate(InputModel):
    user_id: int = Field(ge=1)


class ChatGroupCreate(InputModel):
    title: str = Field(min_length=1, max_length=120)
    user_ids: list[int] = Field(min_length=1, max_length=MAX_GROUP_MEMBERS)


class ChatMessageCreate(InputModel):
    body: str = Field(default="", max_length=MAX_BODY)
    attachment_file_id: int | None = Field(default=None, ge=1)

    @model_validator(mode="after")
    def _not_empty(self) -> ChatMessageCreate:
        if not self.body.strip() and self.attachment_file_id is None:
            raise ValueError("Write a message or attach a file")
        return self


class ChatReadMark(InputModel):
    last_message_id: int | None = Field(
        default=None, ge=1, description="Defaults to the latest message"
    )


class ChatReadResult(BaseModel):
    conversation_id: int
    last_read_message_id: int | None
    unread_count: int


class ChatUnreadCount(BaseModel):
    total: int
    conversations: int


class ChatUpdates(BaseModel):
    """Poll response: conversations with messages newer than ``since``."""

    cursor: int = Field(description="Pass back as ?since= on the next poll")
    conversations: list[ChatConversationRead]
    unread_total: int
    poll_interval_seconds: int = POLL_INTERVAL_SECONDS
    poll_max_interval_seconds: int = POLL_MAX_INTERVAL_SECONDS
