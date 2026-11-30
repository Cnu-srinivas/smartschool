"""Custom fields, system-field toggles and student profile self-service.

Design notes (vs legacy ``custom_fields`` / ``custom_field_values`` / ``sch_settings`` columns /
``student_edit_fields``):

- Definitions are per entity (``student``, ``staff``). The values stay in the existing
  ``students.custom_fields`` / ``staff.custom_fields`` JSONB columns, keyed by the immutable
  definition ``key`` (legacy stored comma-joined strings in a separate EAV table).
- System fields are *overrides* only: a missing row means "enabled, optional" (the registry in
  ``system_fields.py`` lists the built-in fields that can be toggled).
- Profile self-service has one settings row and a change-request queue. At most one pending
  request per student (partial unique index).
"""

from __future__ import annotations

from datetime import datetime
from enum import StrEnum
from typing import Any

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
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
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base, IdMixin, TimestampMixin, str_enum


class CustomFieldEntity(StrEnum):
    STUDENT = "student"
    STAFF = "staff"


class CustomFieldType(StrEnum):
    TEXT = "text"
    TEXTAREA = "textarea"
    NUMBER = "number"
    DATE = "date"
    SELECT = "select"
    MULTISELECT = "multiselect"
    CHECKBOX = "checkbox"
    URL = "url"
    EMAIL = "email"
    PHONE = "phone"


class ProfileRequesterType(StrEnum):
    STUDENT = "student"
    PARENT = "parent"


class ProfileRequestStatus(StrEnum):
    PENDING = "pending"
    APPROVED = "approved"
    REJECTED = "rejected"
    CANCELLED = "cancelled"


class CustomFieldDefinition(IdMixin, TimestampMixin, Base):
    __tablename__ = "custom_field_definitions"
    __table_args__ = (UniqueConstraint("entity", "key"),)

    entity: Mapped[CustomFieldEntity] = mapped_column(
        str_enum(CustomFieldEntity, "custom_field_entity"), index=True
    )
    # Slug used as the JSON key in <entity>.custom_fields; immutable once created.
    key: Mapped[str] = mapped_column(String(64))
    label: Mapped[str] = mapped_column(String(150))
    field_type: Mapped[CustomFieldType] = mapped_column(
        str_enum(CustomFieldType, "custom_field_type")
    )
    # Choices for select / multiselect.
    options: Mapped[list[str]] = mapped_column(JSONB, default=list)
    is_required: Mapped[bool] = mapped_column(Boolean, default=False, server_default=text("false"))
    # {"min_length", "max_length", "min_value", "max_value", "pattern"} (all optional).
    validation: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    help_text: Mapped[str | None] = mapped_column(String(255))
    visible_on_table: Mapped[bool] = mapped_column(
        Boolean, default=False, server_default=text("false")
    )
    visible_on_portal: Mapped[bool] = mapped_column(
        Boolean, default=False, server_default=text("false")
    )
    sort_order: Mapped[int] = mapped_column(Integer, default=0, server_default=text("0"))
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, server_default=text("true"))


class CustomFieldSystemField(IdMixin, TimestampMixin, Base):
    """Override of a built-in optional field (see ``system_fields.SYSTEM_FIELDS``)."""

    __tablename__ = "custom_field_system_fields"
    __table_args__ = (
        UniqueConstraint("entity", "field_key"),
        CheckConstraint("is_enabled OR NOT is_required", name="required_needs_enabled"),
    )

    entity: Mapped[CustomFieldEntity] = mapped_column(
        str_enum(CustomFieldEntity, "custom_field_system_entity")
    )
    field_key: Mapped[str] = mapped_column(String(64))
    is_enabled: Mapped[bool] = mapped_column(Boolean, default=True, server_default=text("true"))
    is_required: Mapped[bool] = mapped_column(Boolean, default=False, server_default=text("false"))


class CustomFieldProfileSettings(IdMixin, TimestampMixin, Base):
    """Singleton: which profile fields students / parents may edit in the portal."""

    __tablename__ = "custom_field_profile_settings"
    __table_args__ = (CheckConstraint("singleton", name="singleton_true"),)

    singleton: Mapped[bool] = mapped_column(
        Boolean, default=True, server_default=text("true"), unique=True
    )
    student_enabled: Mapped[bool] = mapped_column(
        Boolean, default=False, server_default=text("false")
    )
    parent_enabled: Mapped[bool] = mapped_column(
        Boolean, default=False, server_default=text("false")
    )
    requires_approval: Mapped[bool] = mapped_column(
        Boolean, default=True, server_default=text("true")
    )
    # Editable field keys (see profile_fields.EDITABLE_FIELDS; "custom:<key>" for custom fields).
    student_fields: Mapped[list[str]] = mapped_column(JSONB, default=list)
    parent_fields: Mapped[list[str]] = mapped_column(JSONB, default=list)


class CustomFieldProfileRequest(IdMixin, TimestampMixin, Base):
    """A portal user's requested profile change, waiting for staff approval."""

    __tablename__ = "custom_field_profile_requests"
    __table_args__ = (
        Index(
            "uq_custom_field_profile_requests_pending",
            "student_id",
            unique=True,
            postgresql_where=text("status = 'pending'"),
        ),
    )

    student_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("students.id", ondelete="RESTRICT"), index=True
    )
    requested_by_user_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("users.id", ondelete="RESTRICT"), index=True
    )
    requester_type: Mapped[ProfileRequesterType] = mapped_column(
        str_enum(ProfileRequesterType, "profile_requester_type")
    )
    status: Mapped[ProfileRequestStatus] = mapped_column(
        str_enum(ProfileRequestStatus, "profile_request_status"),
        default=ProfileRequestStatus.PENDING,
        index=True,
    )
    # {"<field key>": {"from": old, "to": new}} using the editable-field keys.
    changes: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    reviewed_by_user_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("users.id", ondelete="RESTRICT")
    )
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    review_note: Mapped[str | None] = mapped_column(Text)
