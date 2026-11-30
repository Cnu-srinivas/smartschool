"""Online payments: gateway toggles, payment intents and received webhook events.

Gateway **secrets never live in the database**: credentials and webhook secrets come from the
environment (``STRIPE_*``, ``RAZORPAY_*``, ``PAYPAL_*`` in ``Settings``). The
``payment_gateway_settings`` table only stores the per-school switch and display name, so a
leaked DB dump cannot be used to move money.
"""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from enum import StrEnum
from typing import Any

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.db import Base, IdMixin, TimestampMixin, str_enum

MONEY = Numeric(12, 2)


class GatewayProvider(StrEnum):
    STRIPE = "stripe"
    RAZORPAY = "razorpay"
    PAYPAL = "paypal"


class IntentStatus(StrEnum):
    CREATED = "created"  # row exists, provider not called yet (or the call failed)
    PENDING = "pending"  # checkout created, waiting for the payer / provider
    SUCCEEDED = "succeeded"  # verified server-side and recorded as a fee payment
    FAILED = "failed"
    EXPIRED = "expired"


class PaymentGatewaySetting(IdMixin, TimestampMixin, Base):
    __tablename__ = "payment_gateway_settings"

    provider: Mapped[GatewayProvider] = mapped_column(
        str_enum(GatewayProvider, "payment_gateway_provider"), unique=True
    )
    is_enabled: Mapped[bool] = mapped_column(Boolean, default=False, server_default=text("false"))
    display_name: Mapped[str | None] = mapped_column(String(100))
    sort_order: Mapped[int] = mapped_column(Integer, default=0, server_default="0")


class PaymentIntent(IdMixin, TimestampMixin, Base):
    __tablename__ = "payment_intents"
    __table_args__ = (
        UniqueConstraint("created_by_id", "idempotency_key"),
        UniqueConstraint("provider", "provider_order_id"),
        CheckConstraint("amount > 0", name="amount_positive"),
    )

    # Our reference sent to the provider (never the numeric id).
    public_ref: Mapped[str] = mapped_column(String(40), unique=True)
    student_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("students.id", ondelete="RESTRICT"), index=True
    )
    created_by_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("users.id", ondelete="RESTRICT"), index=True
    )
    idempotency_key: Mapped[str] = mapped_column(String(100))
    provider: Mapped[GatewayProvider] = mapped_column(
        str_enum(GatewayProvider, "payment_intent_provider"), index=True
    )
    amount: Mapped[Decimal] = mapped_column(MONEY)
    currency: Mapped[str] = mapped_column(String(3))
    status: Mapped[IntentStatus] = mapped_column(
        str_enum(IntentStatus, "payment_intent_status"), default=IntentStatus.CREATED, index=True
    )
    provider_order_id: Mapped[str | None] = mapped_column(String(100))
    provider_payment_id: Mapped[str | None] = mapped_column(String(100), index=True)
    redirect_url: Mapped[str | None] = mapped_column(Text)
    client_params: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    fee_payment_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("fee_payments.id", ondelete="RESTRICT"), unique=True
    )
    failure_reason: Mapped[str | None] = mapped_column(String(200))
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_checked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    check_count: Mapped[int] = mapped_column(Integer, default=0, server_default="0")

    lines: Mapped[list[PaymentIntentLine]] = relationship(
        lazy="selectin", order_by="PaymentIntentLine.id"
    )


class PaymentIntentLine(IdMixin, TimestampMixin, Base):
    __tablename__ = "payment_intent_lines"
    __table_args__ = (UniqueConstraint("payment_intent_id", "invoice_line_id"),)

    payment_intent_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("payment_intents.id", ondelete="CASCADE"), index=True
    )
    invoice_line_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("fee_invoice_lines.id", ondelete="RESTRICT"), index=True
    )
    amount: Mapped[Decimal] = mapped_column(MONEY, default=Decimal("0.00"))
    fine_amount: Mapped[Decimal] = mapped_column(MONEY, default=Decimal("0.00"))


class PaymentWebhookEvent(IdMixin, TimestampMixin, Base):
    """Every accepted (signature-verified) webhook, de-duplicated on the provider event id."""

    __tablename__ = "payment_webhook_events"
    __table_args__ = (UniqueConstraint("provider", "event_id"),)

    provider: Mapped[str] = mapped_column(String(20))
    event_id: Mapped[str] = mapped_column(String(150))
    event_type: Mapped[str] = mapped_column(String(100))
    payment_intent_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("payment_intents.id", ondelete="SET NULL"), index=True
    )
    outcome: Mapped[str] = mapped_column(String(50), default="received")
