from __future__ import annotations

from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field, field_validator

from app.core.schemas import InputModel, ORMModel
from app.modules.custom_fields.models import (
    CustomFieldEntity,
    CustomFieldType,
    ProfileRequesterType,
    ProfileRequestStatus,
)
from app.modules.custom_fields.validation import KEY_PATTERN

# --- Definitions ------------------------------------------------------------------------------


class CustomFieldRules(InputModel):
    min_length: int | None = Field(default=None, ge=0, le=2000)
    max_length: int | None = Field(default=None, ge=1, le=2000)
    min_value: float | None = None
    max_value: float | None = None
    pattern: str | None = Field(default=None, max_length=200)


class CustomFieldCreate(InputModel):
    entity: CustomFieldEntity
    key: str | None = Field(
        default=None,
        max_length=64,
        description="Slug (a-z, 0-9, _); derived from the label when omitted. Immutable.",
    )
    label: str = Field(min_length=1, max_length=150)
    field_type: CustomFieldType
    options: list[str] = Field(default_factory=list, max_length=100)
    is_required: bool = False
    validation: CustomFieldRules = Field(default_factory=CustomFieldRules)
    help_text: str | None = Field(default=None, max_length=255)
    visible_on_table: bool = False
    visible_on_portal: bool = False
    sort_order: int = Field(default=0, ge=0, le=10000)
    is_active: bool = True

    @field_validator("key")
    @classmethod
    def _key(cls, value: str | None) -> str | None:
        if value in (None, ""):
            return None
        assert value is not None  # noqa: S101 - narrowed above
        if not KEY_PATTERN.match(value):
            raise ValueError("Use lowercase letters, digits and _ (starting with a letter)")
        return value


class CustomFieldUpdate(InputModel):
    """``entity``, ``key`` and ``field_type`` are immutable (stored values depend on them)."""

    label: str | None = Field(default=None, min_length=1, max_length=150)
    options: list[str] | None = Field(default=None, max_length=100)
    is_required: bool | None = None
    validation: CustomFieldRules | None = None
    help_text: str | None = Field(default=None, max_length=255)
    visible_on_table: bool | None = None
    visible_on_portal: bool | None = None
    sort_order: int | None = Field(default=None, ge=0, le=10000)
    is_active: bool | None = None


class CustomFieldRead(ORMModel):
    id: int
    entity: CustomFieldEntity
    key: str
    label: str
    field_type: CustomFieldType
    options: list[str]
    is_required: bool
    validation: dict[str, Any]
    help_text: str | None
    visible_on_table: bool
    visible_on_portal: bool
    sort_order: int
    is_active: bool
    created_at: datetime
    updated_at: datetime


class CustomFieldListItem(CustomFieldRead):
    usage_count: int = 0


class CustomFieldOrderItem(InputModel):
    id: int
    sort_order: int = Field(ge=0, le=10000)


class CustomFieldReorder(InputModel):
    items: list[CustomFieldOrderItem] = Field(min_length=1, max_length=500)


# --- System fields ----------------------------------------------------------------------------


class CustomFieldSystemFieldRead(BaseModel):
    entity: CustomFieldEntity
    key: str
    group: str
    is_enabled: bool
    is_required: bool
    can_require: bool


class CustomFieldSystemFieldsRead(BaseModel):
    entity: CustomFieldEntity
    fields: list[CustomFieldSystemFieldRead]


class CustomFieldSystemFieldChange(InputModel):
    key: str = Field(min_length=1, max_length=64)
    is_enabled: bool
    is_required: bool = False


class CustomFieldSystemFieldsUpdate(InputModel):
    fields: list[CustomFieldSystemFieldChange] = Field(min_length=1, max_length=200)


# --- Student profile update -------------------------------------------------------------------


class ProfileUpdateEditableField(BaseModel):
    key: str
    target: str
    group: str
    label: str | None = None
    available: bool = True


class ProfileUpdateSettingsRead(BaseModel):
    student_enabled: bool
    parent_enabled: bool
    requires_approval: bool
    student_fields: list[str]
    parent_fields: list[str]
    available_fields: list[ProfileUpdateEditableField]
    updated_at: datetime | None = None


class ProfileUpdateSettingsUpdate(InputModel):
    student_enabled: bool | None = None
    parent_enabled: bool | None = None
    requires_approval: bool | None = None
    student_fields: list[str] | None = Field(default=None, max_length=200)
    parent_fields: list[str] | None = Field(default=None, max_length=200)


class ProfileUpdateRequestRead(BaseModel):
    id: int
    student_id: int
    student_name: str
    admission_no: str
    class_section_label: str | None = None
    requested_by_user_id: int
    requested_by: str
    requester_type: ProfileRequesterType
    status: ProfileRequestStatus
    changes: dict[str, dict[str, Any]]
    reviewed_by: str | None = None
    reviewed_at: datetime | None = None
    review_note: str | None = None
    created_at: datetime


class ProfileUpdateReview(InputModel):
    note: str | None = Field(default=None, max_length=1000)


class ProfileUpdatePortalEdit(InputModel):
    """Changed values only, keyed by editable-field key (``custom:<key>`` for custom fields)."""

    fields: dict[str, Any] = Field(min_length=1, max_length=100)


class ProfileUpdatePortalField(BaseModel):
    key: str
    target: str
    group: str
    label: str | None = None
    field_type: CustomFieldType | None = None
    options: list[str] = []
    is_required: bool = False
    value: Any = None


class CustomFieldPortalValue(BaseModel):
    key: str
    label: str
    field_type: CustomFieldType
    value: Any


class ProfileUpdatePortalInfo(BaseModel):
    can_edit: bool
    requires_approval: bool
    fields: list[ProfileUpdatePortalField]
    pending_request: ProfileUpdateRequestRead | None = None
    last_request: ProfileUpdateRequestRead | None = None
    custom_fields: list[CustomFieldPortalValue] = []


class ProfileUpdatePortalResult(BaseModel):
    status: str = Field(description="applied | pending")
    request: ProfileUpdateRequestRead | None = None
