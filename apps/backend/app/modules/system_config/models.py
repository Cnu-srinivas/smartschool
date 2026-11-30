"""System settings owned by ``system_config``: email/SMS delivery accounts, print headers and
footers, currencies and upload rules (legacy ``email_config``, ``sms_config``,
``print_headerfooter``, ``currencies`` and ``filetypes``).

Secrets (SMTP password, SMS provider tokens) are never stored in plain text: they are kept
encrypted (``*_encrypted``) when the server can encrypt at rest, and otherwise come from the
environment only (see ``secret_box.py``).
"""

from __future__ import annotations

from decimal import Decimal
from enum import StrEnum
from typing import Any

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    ForeignKey,
    Integer,
    Numeric,
    SmallInteger,
    String,
    Text,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base, IdMixin, TimestampMixin, str_enum
from app.modules.settings.models import CurrencyPosition

RATE = Numeric(18, 6)


class SmtpSecurity(StrEnum):
    NONE = "none"
    SSL = "ssl"  # implicit TLS, usually port 465
    STARTTLS = "starttls"  # usually port 587


class PrintKind(StrEnum):
    FEE_RECEIPT = "fee_receipt"
    PAYSLIP = "payslip"
    MARKSHEET = "marksheet"
    ADMIT_CARD = "admit_card"
    CERTIFICATE = "certificate"
    GENERAL = "general"


class UploadCategory(StrEnum):
    IMAGES = "images"
    DOCUMENTS = "documents"
    ATTACHMENTS = "attachments"


class _Singleton:
    """Exactly one row: unique + CHECK(singleton)."""

    singleton: Mapped[bool] = mapped_column(
        Boolean, default=True, server_default=text("true"), unique=True, sort_order=-90
    )


class SystemConfigEmail(_Singleton, IdMixin, TimestampMixin, Base):
    __tablename__ = "system_config_email"
    __table_args__ = (
        CheckConstraint("singleton", name="singleton_true"),
        CheckConstraint("port BETWEEN 1 AND 65535", name="port_range"),
        CheckConstraint("timeout_seconds BETWEEN 5 AND 120", name="timeout_range"),
    )

    enabled: Mapped[bool] = mapped_column(Boolean, default=False, server_default=text("false"))
    host: Mapped[str] = mapped_column(String(255))
    port: Mapped[int] = mapped_column(Integer)
    security: Mapped[SmtpSecurity] = mapped_column(
        str_enum(SmtpSecurity, "smtp_security"), default=SmtpSecurity.STARTTLS
    )
    username: Mapped[str] = mapped_column(String(255), default="", server_default="")
    password_encrypted: Mapped[str | None] = mapped_column(Text)
    from_name: Mapped[str] = mapped_column(String(200))
    from_address: Mapped[str] = mapped_column(String(255))
    reply_to: Mapped[str | None] = mapped_column(String(255))
    timeout_seconds: Mapped[int] = mapped_column(
        SmallInteger, default=30, server_default=text("30")
    )
    updated_by_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("users.id", ondelete="RESTRICT")
    )


class SystemConfigSms(_Singleton, IdMixin, TimestampMixin, Base):
    __tablename__ = "system_config_sms"
    __table_args__ = (CheckConstraint("singleton", name="singleton_true"),)

    enabled: Mapped[bool] = mapped_column(Boolean, default=False, server_default=text("false"))
    # A key of app.integrations.sms (twilio, console, ...).
    provider: Mapped[str] = mapped_column(String(50))
    # Non-secret values per provider: {"twilio": {"account_sid": "...", ...}} (kept when the
    # admin switches provider). Secret values: same shape, Fernet tokens.
    options: Mapped[dict[str, dict[str, str]]] = mapped_column(JSONB, default=dict)
    secrets_encrypted: Mapped[dict[str, dict[str, str]]] = mapped_column(JSONB, default=dict)
    updated_by_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("users.id", ondelete="RESTRICT")
    )


class SystemConfigPrintTemplate(IdMixin, TimestampMixin, Base):
    __tablename__ = "system_config_print_templates"

    kind: Mapped[PrintKind] = mapped_column(str_enum(PrintKind, "print_kind"), unique=True)
    header_image_file_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("files.id", ondelete="RESTRICT")
    )
    # Sanitised HTML (allowlist; no images, styles or scripts).
    header_html: Mapped[str] = mapped_column(Text, default="", server_default="")
    footer_html: Mapped[str] = mapped_column(Text, default="", server_default="")
    updated_by_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("users.id", ondelete="RESTRICT")
    )


class SystemConfigCurrency(IdMixin, TimestampMixin, Base):
    """A display currency. Amounts are always stored in the school's base currency
    (``school_settings.currency_code``); ``exchange_rate`` = units of this currency per one
    unit of the base currency (the base currency's rate is fixed at 1)."""

    __tablename__ = "system_config_currencies"
    __table_args__ = (
        CheckConstraint("decimal_places BETWEEN 0 AND 4", name="decimal_places_range"),
        CheckConstraint("exchange_rate > 0", name="exchange_rate_positive"),
    )

    code: Mapped[str] = mapped_column(String(3), unique=True)
    name: Mapped[str] = mapped_column(String(100))
    symbol: Mapped[str] = mapped_column(String(8))
    decimal_places: Mapped[int] = mapped_column(SmallInteger, default=2, server_default="2")
    symbol_position: Mapped[CurrencyPosition] = mapped_column(
        str_enum(CurrencyPosition, "currency_symbol_position"), default=CurrencyPosition.BEFORE
    )
    exchange_rate: Mapped[Decimal] = mapped_column(RATE, default=Decimal("1"))
    is_active: Mapped[bool] = mapped_column(Boolean, default=False, server_default=text("false"))


class SystemConfigUploadRule(IdMixin, TimestampMixin, Base):
    """An admin narrowing of the built-in upload whitelist for one category (see
    ``app.core.storage.resolve_upload_limits``: rules can never loosen the safe defaults)."""

    __tablename__ = "system_config_upload_rules"
    __table_args__ = (CheckConstraint("max_bytes >= 1024", name="max_bytes_min"),)

    category: Mapped[UploadCategory] = mapped_column(
        str_enum(UploadCategory, "upload_category"), unique=True
    )
    extensions: Mapped[list[Any]] = mapped_column(JSONB, default=list)
    max_bytes: Mapped[int] = mapped_column(BigInteger)
    updated_by_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("users.id", ondelete="RESTRICT")
    )
