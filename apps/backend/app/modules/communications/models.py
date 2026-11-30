"""Communications: notification settings/templates, message logs, scheduled messages,
in-app notifications and the notice board.

Replaces the legacy ``notification_setting``, ``email_template``, ``sms_template``,
``messages``, ``email_attachments``, ``send_notification`` and ``read_notification`` tables.
"""

from __future__ import annotations

from datetime import date, datetime
from enum import StrEnum
from typing import Any

from sqlalchemy import (
    BigInteger,
    Boolean,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.db import Base, IdMixin, SoftDeleteMixin, TimestampMixin, str_enum


class Channel(StrEnum):
    EMAIL = "email"
    SMS = "sms"
    IN_APP = "in_app"


class TemplateChannel(StrEnum):
    EMAIL = "email"
    SMS = "sms"


class MessageStatus(StrEnum):
    QUEUED = "queued"
    SENT = "sent"
    FAILED = "failed"
    SKIPPED = "skipped"


class RecipientType(StrEnum):
    STUDENT = "student"
    GUARDIAN = "guardian"
    STAFF = "staff"
    USER = "user"
    ADDRESS = "address"


class ScheduleStatus(StrEnum):
    SCHEDULED = "scheduled"
    PROCESSING = "processing"
    SENT = "sent"
    CANCELLED = "cancelled"
    FAILED = "failed"


class NotificationEventSetting(IdMixin, TimestampMixin, Base):
    """Per-event channel toggles and recipient flags (legacy ``notification_setting``).

    Rows are created lazily on first edit; missing rows fall back to the defaults of the
    event registry (``app.modules.communications.events``).
    """

    __tablename__ = "notification_event_settings"

    event_key: Mapped[str] = mapped_column(String(64), unique=True)
    email_enabled: Mapped[bool] = mapped_column(Boolean, default=False)
    sms_enabled: Mapped[bool] = mapped_column(Boolean, default=False)
    in_app_enabled: Mapped[bool] = mapped_column(Boolean, default=False)
    send_to_student: Mapped[bool] = mapped_column(Boolean, default=True)
    send_to_guardian: Mapped[bool] = mapped_column(Boolean, default=True)
    send_to_staff: Mapped[bool] = mapped_column(Boolean, default=True)


class NotificationTemplate(IdMixin, TimestampMixin, SoftDeleteMixin, Base):
    """Email/SMS template. ``event_key`` set = the event's template (one per channel);
    ``event_key`` NULL = a reusable custom template for composed messages."""

    __tablename__ = "notification_templates"
    __table_args__ = (
        Index(
            "uq_notification_templates_event_channel",
            "event_key",
            "channel",
            unique=True,
            postgresql_where=text("event_key IS NOT NULL AND deleted_at IS NULL"),
        ),
    )

    channel: Mapped[TemplateChannel] = mapped_column(
        str_enum(TemplateChannel, "notification_template_channel"), index=True
    )
    event_key: Mapped[str | None] = mapped_column(String(64))
    name: Mapped[str] = mapped_column(String(150))
    subject: Mapped[str | None] = mapped_column(String(255))
    body: Mapped[str] = mapped_column(Text)
    # Provider-side template id (e.g. DLT template id for Indian SMS providers).
    provider_template_id: Mapped[str | None] = mapped_column(String(100))


class ScheduledMessage(IdMixin, TimestampMixin, Base):
    """A composed message to send later. The audience is resolved at dispatch time."""

    __tablename__ = "scheduled_messages"
    __table_args__ = (Index("ix_scheduled_messages_due", "status", "send_at"),)

    channels: Mapped[list[str]] = mapped_column(JSONB, default=list)
    subject: Mapped[str | None] = mapped_column(String(255))
    email_body: Mapped[str | None] = mapped_column(Text)
    sms_body: Mapped[str | None] = mapped_column(Text)
    audience: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    send_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    status: Mapped[ScheduleStatus] = mapped_column(
        str_enum(ScheduleStatus, "scheduled_message_status"), default=ScheduleStatus.SCHEDULED
    )
    batch_id: Mapped[str] = mapped_column(String(36), unique=True)
    recipient_count: Mapped[int] = mapped_column(Integer, default=0)
    processed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    error: Mapped[str | None] = mapped_column(Text)
    created_by_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("users.id", ondelete="SET NULL")
    )


class MessageLog(IdMixin, TimestampMixin, Base):
    """One row per recipient per channel (legacy ``messages`` had one row per send)."""

    __tablename__ = "message_logs"
    __table_args__ = (
        Index("ix_message_logs_status_created", "status", "created_at"),
        Index(
            "uq_message_logs_dedupe_key",
            "dedupe_key",
            unique=True,
            postgresql_where=text("dedupe_key IS NOT NULL"),
        ),
    )

    channel: Mapped[Channel] = mapped_column(str_enum(Channel, "message_channel"), index=True)
    event_key: Mapped[str | None] = mapped_column(String(64), index=True)
    batch_id: Mapped[str | None] = mapped_column(String(36), index=True)
    scheduled_message_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("scheduled_messages.id", ondelete="SET NULL"), index=True
    )
    recipient_type: Mapped[RecipientType] = mapped_column(
        str_enum(RecipientType, "message_recipient_type")
    )
    recipient_ref_id: Mapped[int | None] = mapped_column(BigInteger)
    recipient_user_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("users.id", ondelete="SET NULL"), index=True
    )
    recipient_name: Mapped[str | None] = mapped_column(String(200))
    to_address: Mapped[str | None] = mapped_column(String(255))
    subject: Mapped[str | None] = mapped_column(String(255))
    body: Mapped[str] = mapped_column(Text)
    html_body: Mapped[str | None] = mapped_column(Text)
    status: Mapped[MessageStatus] = mapped_column(
        str_enum(MessageStatus, "message_status"), default=MessageStatus.QUEUED
    )
    provider_message_id: Mapped[str | None] = mapped_column(String(255))
    error: Mapped[str | None] = mapped_column(Text)
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    dedupe_key: Mapped[str | None] = mapped_column(String(200))
    created_by_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("users.id", ondelete="SET NULL")
    )


class Notification(IdMixin, TimestampMixin, Base):
    """In-app notification for one user (the bell in the top bar)."""

    __tablename__ = "notifications"
    __table_args__ = (Index("ix_notifications_user_read", "user_id", "read_at"),)

    # CASCADE: a per-user inbox has no meaning once the account row is gone.
    user_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("users.id", ondelete="CASCADE"))
    title: Mapped[str] = mapped_column(String(255))
    body: Mapped[str | None] = mapped_column(Text)
    link: Mapped[str | None] = mapped_column(String(500))
    event_key: Mapped[str | None] = mapped_column(String(64))
    read_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class Notice(IdMixin, TimestampMixin, SoftDeleteMixin, Base):
    """Notice board entry (legacy ``send_notification``)."""

    __tablename__ = "notices"
    __table_args__ = (Index("ix_notices_publish", "publish_date", "expiry_date"),)

    title: Mapped[str] = mapped_column(String(255))
    body_html: Mapped[str] = mapped_column(Text)
    audience_all_staff: Mapped[bool] = mapped_column(Boolean, default=False)
    audience_role_ids: Mapped[list[int]] = mapped_column(JSONB, default=list)
    audience_students: Mapped[bool] = mapped_column(Boolean, default=False)
    audience_parents: Mapped[bool] = mapped_column(Boolean, default=False)
    publish_date: Mapped[date] = mapped_column(Date)
    expiry_date: Mapped[date | None] = mapped_column(Date)
    # Send the "notice_published" event to the audience once the notice is live.
    send_notification: Mapped[bool] = mapped_column(Boolean, default=False)
    notified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_by_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("users.id", ondelete="SET NULL")
    )

    attachments: Mapped[list[NoticeAttachment]] = relationship(
        lazy="selectin", cascade="all, delete-orphan", order_by="NoticeAttachment.id"
    )


class NoticeAttachment(IdMixin, TimestampMixin, Base):
    __tablename__ = "notice_attachments"
    __table_args__ = (UniqueConstraint("notice_id", "file_id"),)

    notice_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("notices.id", ondelete="CASCADE"), index=True
    )
    file_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("files.id", ondelete="RESTRICT"))


class NoticeRead(IdMixin, TimestampMixin, Base):
    """Read receipt: one row per (notice, user)."""

    __tablename__ = "notice_reads"
    __table_args__ = (UniqueConstraint("notice_id", "user_id"),)

    notice_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("notices.id", ondelete="CASCADE"), index=True
    )
    user_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    read_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
