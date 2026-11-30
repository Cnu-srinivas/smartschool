"""Chat: conversations between users (staff, students, parents), their participants and
messages, plus the module's "who may chat with whom" settings.

Design notes (vs legacy ``chat_users`` / ``chat_connections`` / ``chat_messages``, docs/44 §3):
- participants are login accounts (``users.id``); parents chat as themselves, not as their
  child;
- the **sender** is stored (legacy stored only the recipient) and every timestamp is set by the
  server;
- a direct conversation is unique per pair of users (``direct_key``), so "add contact" twice
  reuses the same thread;
- read state is a per-participant cursor (``last_read_message_id``); unread = newer messages
  from somebody else.
"""

from __future__ import annotations

from datetime import datetime
from enum import StrEnum

from sqlalchemy import (
    BigInteger,
    Boolean,
    DateTime,
    ForeignKey,
    Index,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy import text as sql_text
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base, IdMixin, TimestampMixin, str_enum


class ChatConversationKind(StrEnum):
    DIRECT = "direct"
    GROUP = "group"


class ChatSettings(IdMixin, TimestampMixin, Base):
    """Single row: which audiences may chat with staff (staff <-> staff is always allowed)."""

    __tablename__ = "chat_settings"

    staff_student_enabled: Mapped[bool] = mapped_column(
        Boolean, default=True, server_default=sql_text("true")
    )
    staff_parent_enabled: Mapped[bool] = mapped_column(
        Boolean, default=False, server_default=sql_text("false")
    )
    # Students/parents may open a conversation with a staff member (otherwise staff start).
    portal_can_start: Mapped[bool] = mapped_column(
        Boolean, default=True, server_default=sql_text("true")
    )


class ChatConversation(IdMixin, TimestampMixin, Base):
    __tablename__ = "chat_conversations"

    kind: Mapped[ChatConversationKind] = mapped_column(
        str_enum(ChatConversationKind, "chat_conversation_kind")
    )
    # Groups only.
    title: Mapped[str | None] = mapped_column(String(120))
    # Direct only: "<smaller user id>:<larger user id>".
    direct_key: Mapped[str | None] = mapped_column(String(64), unique=True)
    created_by_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("users.id", ondelete="RESTRICT"), index=True
    )
    last_message_id: Mapped[int | None] = mapped_column(BigInteger)
    last_message_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), index=True)


class ChatParticipant(IdMixin, TimestampMixin, Base):
    __tablename__ = "chat_participants"
    __table_args__ = (UniqueConstraint("conversation_id", "user_id"),)

    conversation_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("chat_conversations.id", ondelete="RESTRICT"), index=True
    )
    user_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("users.id", ondelete="RESTRICT"), index=True
    )
    last_read_message_id: Mapped[int | None] = mapped_column(BigInteger)
    is_admin: Mapped[bool] = mapped_column(Boolean, default=False, server_default=sql_text("false"))


class ChatMessage(IdMixin, TimestampMixin, Base):
    __tablename__ = "chat_messages"
    __table_args__ = (Index("ix_chat_messages_conversation_id_id", "conversation_id", "id"),)

    conversation_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("chat_conversations.id", ondelete="RESTRICT")
    )
    sender_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("users.id", ondelete="RESTRICT"), index=True
    )
    # Plain text, stored as typed and rendered escaped by the client.
    body: Mapped[str] = mapped_column(Text, default="", server_default="")
    attachment_file_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("files.id", ondelete="RESTRICT")
    )
