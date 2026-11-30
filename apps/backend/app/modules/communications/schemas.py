from __future__ import annotations

from datetime import date, datetime
from typing import Any, Literal

from pydantic import BaseModel, Field, model_validator

from app.core.schemas import InputModel, ORMModel
from app.modules.communications.models import (
    Channel,
    MessageStatus,
    RecipientType,
    ScheduleStatus,
    TemplateChannel,
)

# --- Events / settings ----------------------------------------------------------------------


class EventSettingsRead(BaseModel):
    email_enabled: bool
    sms_enabled: bool
    in_app_enabled: bool
    send_to_student: bool
    send_to_guardian: bool
    send_to_staff: bool


class EventRead(BaseModel):
    key: str
    label: str
    description: str
    variables: list[str]
    sample: dict[str, Any]
    audiences: list[str]
    settings: EventSettingsRead


class EventSettingsUpdate(InputModel):
    email_enabled: bool | None = None
    sms_enabled: bool | None = None
    in_app_enabled: bool | None = None
    send_to_student: bool | None = None
    send_to_guardian: bool | None = None
    send_to_staff: bool | None = None


# --- Templates ------------------------------------------------------------------------------


class TemplateRead(BaseModel):
    id: int | None = Field(description="null = the built-in default of an event template")
    channel: TemplateChannel
    event_key: str | None
    event_label: str | None = None
    name: str
    subject: str | None
    body: str
    provider_template_id: str | None
    is_default: bool
    variables: list[str]
    updated_at: datetime | None


class EventTemplateUpdate(InputModel):
    subject: str | None = Field(default=None, max_length=255)
    body: str = Field(min_length=1, max_length=20000)
    provider_template_id: str | None = Field(default=None, max_length=100)


class TemplateCreate(InputModel):
    channel: TemplateChannel
    name: str = Field(min_length=2, max_length=150)
    subject: str | None = Field(default=None, max_length=255)
    body: str = Field(min_length=1, max_length=20000)
    provider_template_id: str | None = Field(default=None, max_length=100)


class TemplateUpdate(InputModel):
    name: str | None = Field(default=None, min_length=2, max_length=150)
    subject: str | None = Field(default=None, max_length=255)
    body: str | None = Field(default=None, min_length=1, max_length=20000)
    provider_template_id: str | None = Field(default=None, max_length=100)


class TemplatePreviewRequest(InputModel):
    channel: TemplateChannel
    event_key: str | None = None
    subject: str | None = Field(default=None, max_length=255)
    body: str = Field(max_length=20000)
    context: dict[str, Any] | None = Field(
        default=None, description="Overrides for the sample data"
    )


class TemplatePreview(BaseModel):
    subject: str | None
    html: str | None
    text: str
    characters: int
    sms_segments: int | None


# --- Audience / compose ---------------------------------------------------------------------

IndividualType = Literal["student", "guardian", "staff", "user"]
ClassTarget = Literal["students", "guardians"]


class IndividualRef(InputModel):
    type: IndividualType
    id: int = Field(ge=1)


class Audience(InputModel):
    role_ids: list[int] = Field(default_factory=list, max_length=100)
    all_students: bool = False
    all_guardians: bool = False
    class_section_ids: list[int] = Field(default_factory=list, max_length=500)
    class_targets: list[ClassTarget] = Field(default_factory=lambda: ["students", "guardians"])
    individuals: list[IndividualRef] = Field(default_factory=list, max_length=1000)

    def is_empty(self) -> bool:
        return not (
            self.role_ids
            or self.all_students
            or self.all_guardians
            or (self.class_section_ids and self.class_targets)
            or self.individuals
        )


class ComposeRequest(InputModel):
    channels: list[Literal["email", "sms"]] = Field(min_length=1, max_length=2)
    subject: str | None = Field(default=None, max_length=255)
    email_body: str | None = Field(default=None, max_length=50000)
    sms_body: str | None = Field(default=None, max_length=2000)
    audience: Audience
    send_at: datetime | None = Field(
        default=None, description="Future time (timezone-aware) = schedule; null = send now"
    )

    @model_validator(mode="after")
    def _bodies(self) -> ComposeRequest:
        missing: dict[str, str] = {}
        if "email" in self.channels:
            if not (self.subject or "").strip():
                missing["subject"] = "Subject is required for email"
            if not (self.email_body or "").strip():
                missing["email_body"] = "Email body is required"
        if "sms" in self.channels and not (self.sms_body or "").strip():
            missing["sms_body"] = "SMS text is required"
        if missing:
            raise ValueError("; ".join(missing.values()))
        if self.audience.is_empty():
            raise ValueError("Choose at least one recipient group or person")
        if self.send_at is not None and self.send_at.tzinfo is None:
            raise ValueError("send_at must include a timezone offset")
        return self


class AudiencePreviewRequest(InputModel):
    audience: Audience


class RecipientPreview(BaseModel):
    type: RecipientType
    ref_id: int | None
    name: str | None
    email: str | None
    phone: str | None


class AudiencePreview(BaseModel):
    total: int
    with_email: int
    with_phone: int
    sample: list[RecipientPreview]


class ComposeResult(BaseModel):
    batch_id: str
    scheduled_message_id: int | None
    recipient_count: int
    queued: int
    skipped: int
    failed: int


class ClassSectionOption(BaseModel):
    id: int
    label: str
    class_id: int
    class_name: str
    section_name: str


class AudienceSearchResult(BaseModel):
    type: IndividualType
    id: int
    name: str
    description: str | None
    email: str | None
    phone: str | None


class RoleOption(BaseModel):
    id: int
    name: str


# --- Scheduled messages ---------------------------------------------------------------------


class ScheduledMessageRead(ORMModel):
    id: int
    channels: list[str]
    subject: str | None
    email_body: str | None
    sms_body: str | None
    audience: dict[str, Any]
    send_at: datetime
    status: ScheduleStatus
    batch_id: str
    recipient_count: int
    processed_at: datetime | None
    error: str | None
    created_by_id: int | None
    created_at: datetime


class ScheduledMessageUpdate(InputModel):
    subject: str | None = Field(default=None, max_length=255)
    email_body: str | None = Field(default=None, max_length=50000)
    sms_body: str | None = Field(default=None, max_length=2000)
    send_at: datetime | None = None
    audience: Audience | None = None


# --- Logs -----------------------------------------------------------------------------------


class MessageLogRead(ORMModel):
    id: int
    channel: Channel
    event_key: str | None
    batch_id: str | None
    scheduled_message_id: int | None
    recipient_type: RecipientType
    recipient_ref_id: int | None
    recipient_user_id: int | None
    recipient_name: str | None
    to_address: str | None
    subject: str | None
    body: str
    html_body: str | None
    status: MessageStatus
    provider_message_id: str | None
    error: str | None
    attempts: int
    sent_at: datetime | None
    created_by_id: int | None
    created_at: datetime


class ResendRequest(InputModel):
    log_ids: list[int] = Field(min_length=1, max_length=500)


class ResendResult(BaseModel):
    requeued: int
    ignored: int


# --- Login credentials ----------------------------------------------------------------------


class CredentialUserRead(BaseModel):
    user_id: int
    username: str
    full_name: str
    user_type: str
    email: str | None
    phone: str | None
    last_login_at: datetime | None


class LoginCredentialsRequest(InputModel):
    user_ids: list[int] = Field(min_length=1, max_length=500)
    channels: list[Literal["email", "sms"]] = Field(min_length=1, max_length=2)


class LoginCredentialsResult(BaseModel):
    users: int
    queued: int
    skipped: int
    failed: int


# --- Notifications --------------------------------------------------------------------------


class NotificationRead(ORMModel):
    id: int
    title: str
    body: str | None
    link: str | None
    event_key: str | None
    read_at: datetime | None
    created_at: datetime


class UnreadCount(BaseModel):
    count: int


class MarkedCount(BaseModel):
    updated: int


# --- Notices --------------------------------------------------------------------------------


class NoticeAttachmentRead(BaseModel):
    file_id: int
    name: str
    content_type: str
    size_bytes: int
    url: str


NoticeState = Literal["active", "upcoming", "expired"]


class NoticeRead(BaseModel):
    id: int
    title: str
    body_html: str
    audience_all_staff: bool
    audience_role_ids: list[int]
    audience_students: bool
    audience_parents: bool
    publish_date: date
    expiry_date: date | None
    send_notification: bool
    notified_at: datetime | None
    state: NoticeState
    attachments: list[NoticeAttachmentRead]
    created_by_id: int | None
    created_by_name: str | None
    read_count: int | None = None
    is_read: bool | None = None
    created_at: datetime
    updated_at: datetime


class _NoticeFields(InputModel):
    @model_validator(mode="after")
    def _dates(self) -> _NoticeFields:
        publish = getattr(self, "publish_date", None)
        expiry = getattr(self, "expiry_date", None)
        if publish and expiry and expiry < publish:
            raise ValueError("expiry_date must be on or after publish_date")
        return self


class NoticeCreate(_NoticeFields):
    title: str = Field(min_length=2, max_length=255)
    body_html: str = Field(min_length=1, max_length=100000)
    audience_all_staff: bool = False
    audience_role_ids: list[int] = Field(default_factory=list, max_length=100)
    audience_students: bool = False
    audience_parents: bool = False
    publish_date: date
    expiry_date: date | None = None
    attachment_file_ids: list[int] = Field(default_factory=list, max_length=10)
    send_notification: bool = False


class NoticeUpdate(_NoticeFields):
    title: str | None = Field(default=None, min_length=2, max_length=255)
    body_html: str | None = Field(default=None, min_length=1, max_length=100000)
    audience_all_staff: bool | None = None
    audience_role_ids: list[int] | None = Field(default=None, max_length=100)
    audience_students: bool | None = None
    audience_parents: bool | None = None
    publish_date: date | None = None
    expiry_date: date | None = None
    attachment_file_ids: list[int] | None = Field(default=None, max_length=10)
    send_notification: bool | None = None
