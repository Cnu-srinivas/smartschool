from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from typing import Any

from pydantic import BaseModel, Field, field_validator

from app.core.schemas import InputModel, ORMModel
from app.modules.payments.models import GatewayProvider, IntentStatus


class GatewayRead(BaseModel):
    provider: GatewayProvider
    display_name: str
    is_enabled: bool
    # Credentials present in the server environment (secrets are never returned).
    is_configured: bool
    webhook_configured: bool
    mode: str
    webhook_url: str
    public_key: str | None = None


class GatewayUpdate(InputModel):
    is_enabled: bool | None = None
    display_name: str | None = Field(default=None, max_length=100)


class PortalGateway(BaseModel):
    provider: GatewayProvider
    display_name: str


class CheckoutStart(InputModel):
    student_id: int = Field(ge=1)
    provider: GatewayProvider
    line_ids: list[int] = Field(min_length=1, max_length=100)
    include_fines: bool = True
    # Client-generated (e.g. a UUID per "Pay" click); retries return the same checkout.
    idempotency_key: str = Field(min_length=8, max_length=100, pattern=r"^[A-Za-z0-9_\-:.]+$")

    @field_validator("line_ids")
    @classmethod
    def _unique(cls, value: list[int]) -> list[int]:
        if len(value) != len(set(value)):
            raise ValueError("Each line may appear only once")
        return value


class IntentLineRead(ORMModel):
    invoice_line_id: int
    amount: Decimal
    fine_amount: Decimal


class CheckoutRead(BaseModel):
    public_ref: str
    provider: GatewayProvider
    status: IntentStatus
    amount: Decimal
    currency: str
    redirect_url: str | None
    client_params: dict[str, Any]
    lines: list[IntentLineRead]
    fee_payment_id: int | None = None
    receipt_no: str | None = None
    failure_reason: str | None = None


class CheckoutVerify(InputModel):
    """Whatever the provider handed the browser; checked server-side, never trusted."""

    session_id: str | None = Field(default=None, max_length=200)  # Stripe
    razorpay_order_id: str | None = Field(default=None, max_length=100)
    razorpay_payment_id: str | None = Field(default=None, max_length=100)
    razorpay_signature: str | None = Field(default=None, max_length=200)
    token: str | None = Field(default=None, max_length=100)  # PayPal order id
    order_id: str | None = Field(default=None, max_length=100)


class PaymentIntentRead(ORMModel):
    id: int
    public_ref: str
    student_id: int
    student_name: str = ""
    admission_no: str = ""
    created_by_id: int
    provider: GatewayProvider
    amount: Decimal
    currency: str
    status: IntentStatus
    provider_order_id: str | None
    provider_payment_id: str | None
    fee_payment_id: int | None
    receipt_no: str | None = None
    failure_reason: str | None
    expires_at: datetime
    verified_at: datetime | None
    last_checked_at: datetime | None
    check_count: int
    created_at: datetime


class WebhookAck(BaseModel):
    status: str


class ReconcileResult(BaseModel):
    checked: int
    succeeded: int
    failed: int
    expired: int
