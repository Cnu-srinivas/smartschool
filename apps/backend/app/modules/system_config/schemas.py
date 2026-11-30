from __future__ import annotations

import re
from datetime import datetime
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, EmailStr, Field, field_validator

from app.core.schemas import InputModel, ORMModel
from app.modules.settings.models import CurrencyPosition
from app.modules.system_config.models import PrintKind, SmtpSecurity, UploadCategory

SecretSource = Literal["database", "environment"]
SecretStorage = Literal["database", "environment"]
_HOST_RE = re.compile(r"^[A-Za-z0-9]([A-Za-z0-9.\-]{0,253}[A-Za-z0-9])?$")
_PHONE_RE = re.compile(r"^\+?[0-9]{6,15}$")
_EXT_RE = re.compile(r"^[a-z0-9]{1,10}$")


# --- Email -----------------------------------------------------------------------------------


class EmailEnvSummary(BaseModel):
    """Non-secret view of the environment fallback."""

    backend: Literal["smtp", "console"]
    host: str
    port: int
    from_address: str
    password_set: bool


class EmailSettingsRead(BaseModel):
    enabled: bool
    host: str
    port: int
    security: SmtpSecurity
    username: str
    from_name: str
    from_address: str
    reply_to: str | None
    timeout_seconds: int
    # Write-only password: only whether one is available, and where it comes from.
    password_set: bool
    password_source: SecretSource | None
    secret_storage: SecretStorage
    # What real mail uses right now.
    effective_source: Literal["database", "environment", "console"]
    env: EmailEnvSummary
    updated_at: datetime | None


class EmailSettingsUpdate(InputModel):
    enabled: bool
    host: str = Field(min_length=1, max_length=255)
    port: int = Field(ge=1, le=65535)
    security: SmtpSecurity
    username: str = Field(default="", max_length=255)
    # Write-only: omitted/null = keep the stored password, "" = remove it.
    password: str | None = Field(default=None, max_length=500)
    from_name: str = Field(min_length=1, max_length=200)
    from_address: EmailStr
    reply_to: EmailStr | None = None
    timeout_seconds: int = Field(default=30, ge=5, le=120)

    @field_validator("host")
    @classmethod
    def _host(cls, value: str) -> str:
        if not _HOST_RE.match(value):
            raise ValueError("Invalid host name")
        return value


class EmailTestRequest(InputModel):
    to: EmailStr


class MessagingTestResult(BaseModel):
    ok: bool
    via: Literal["database", "environment", "console"]
    provider: str
    detail: str


# --- SMS -------------------------------------------------------------------------------------


class SmsProviderFieldRead(BaseModel):
    name: str
    label: str
    secret: bool
    required: bool
    env_var: str | None


class SmsProviderRead(BaseModel):
    key: str
    label: str
    fields: list[SmsProviderFieldRead]


class SmsSecretState(BaseModel):
    is_set: bool
    source: SecretSource | None


class SmsSettingsRead(BaseModel):
    enabled: bool
    provider: str | None
    # provider -> non-secret field -> value
    options: dict[str, dict[str, str]]
    # provider -> secret field -> state (values are never returned)
    secrets: dict[str, dict[str, SmsSecretState]]
    providers: list[SmsProviderRead]
    secret_storage: SecretStorage
    env_provider: str
    effective_source: Literal["database", "environment"]
    updated_at: datetime | None


class SmsSettingsUpdate(InputModel):
    enabled: bool
    provider: str = Field(min_length=1, max_length=50)
    # Fields of the selected provider. Secret fields: omitted = keep, "" = remove.
    values: dict[str, str] = Field(default_factory=dict, max_length=20)

    @field_validator("values")
    @classmethod
    def _values(cls, value: dict[str, str]) -> dict[str, str]:
        for key, item in value.items():
            if len(key) > 50 or len(item) > 500:
                raise ValueError("Field names are at most 50 and values 500 characters")
        return {k: v.strip() for k, v in value.items()}


class SmsTestRequest(InputModel):
    to: str = Field(min_length=6, max_length=20)
    message: str | None = Field(default=None, max_length=300)

    @field_validator("to")
    @classmethod
    def _phone(cls, value: str) -> str:
        cleaned = re.sub(r"[\s\-()]", "", value)
        if not _PHONE_RE.match(cleaned):
            raise ValueError("Enter a phone number with country code, e.g. +15551234567")
        return cleaned


# --- Print templates ---------------------------------------------------------------------------


class PrintHeaderFooterRead(BaseModel):
    kind: PrintKind
    header_html: str
    footer_html: str
    header_image_file_id: int | None
    header_image_url: str | None
    is_configured: bool
    updated_at: datetime | None


class PrintHeaderFooterUpdate(InputModel):
    header_html: str = Field(default="", max_length=20000)
    footer_html: str = Field(default="", max_length=20000)
    header_image_file_id: int | None = None


# --- Currencies --------------------------------------------------------------------------------


class SystemCurrencyRead(ORMModel):
    id: int
    code: str
    name: str
    symbol: str
    decimal_places: int
    symbol_position: CurrencyPosition
    exchange_rate: Decimal
    is_active: bool
    is_base: bool = False
    updated_at: datetime


class SystemCurrencyUpdate(InputModel):
    name: str | None = Field(default=None, min_length=1, max_length=100)
    symbol: str | None = Field(default=None, min_length=1, max_length=8)
    decimal_places: int | None = Field(default=None, ge=0, le=4)
    symbol_position: CurrencyPosition | None = None
    exchange_rate: Decimal | None = Field(
        default=None, gt=0, le=Decimal("1000000000"), max_digits=18, decimal_places=6
    )
    is_active: bool | None = None


class ActiveSystemCurrencies(BaseModel):
    base: SystemCurrencyRead
    items: list[SystemCurrencyRead]


# --- Upload rules ------------------------------------------------------------------------------


class UploadExtensionInfo(BaseModel):
    extension: str
    content_type: str


class UploadRuleRead(BaseModel):
    category: UploadCategory
    extensions: list[str]
    max_bytes: int
    available: list[UploadExtensionInfo]
    ceiling_bytes: int
    forbidden_extensions: list[str]
    is_default: bool
    updated_at: datetime | None


class UploadRuleUpdate(InputModel):
    extensions: list[str] = Field(min_length=1, max_length=50)
    max_bytes: int = Field(ge=1024)

    @field_validator("extensions")
    @classmethod
    def _extensions(cls, value: list[str]) -> list[str]:
        cleaned: list[str] = []
        for raw in value:
            ext = raw.strip().lower().lstrip(".")
            if not _EXT_RE.match(ext):
                raise ValueError(f"Invalid extension: {raw!r}")
            if ext not in cleaned:
                cleaned.append(ext)
        return cleaned


class EffectiveUploadRule(BaseModel):
    extensions: list[str]
    max_bytes: int


class EffectiveUploadRules(BaseModel):
    """What uploads accept right now (for client-side hints; the server always re-checks)."""

    images: EffectiveUploadRule
    documents: EffectiveUploadRule
    attachments: EffectiveUploadRule
