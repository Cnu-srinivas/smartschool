"""Payment provider interface shared by the Stripe, Razorpay and PayPal adapters.

Contract for callers (the fees module):
- The **amount comes from the server**: build ``CheckoutOrder`` from your own invoice row.
- Never trust the browser redirect: call ``verify_callback`` (signature + API lookup) or
  process a ``parse_webhook`` event (signature verified), then compare the returned
  ``amount``/``currency``/``reference`` with your pending record before recording anything.
- Record payments idempotently on ``(provider, provider_payment_id)``.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from decimal import ROUND_HALF_UP, Decimal
from enum import StrEnum
from typing import Any, Protocol


class PaymentStatus(StrEnum):
    SUCCEEDED = "succeeded"
    PENDING = "pending"
    FAILED = "failed"
    REFUNDED = "refunded"


class PaymentError(Exception):
    """Base error for payment integrations."""


class PaymentVerificationError(PaymentError):
    """Signature invalid, payment not found or payload inconsistent. Treat as hostile."""


class PaymentProviderError(PaymentError):
    """The provider API failed or returned an unexpected response."""


class ProviderNotConfigured(PaymentError):
    pass


@dataclass(frozen=True, slots=True)
class CheckoutOrder:
    reference: str  # our own id (e.g. payment attempt id); echoed back by the provider
    amount: Decimal
    currency: str
    description: str
    success_url: str
    cancel_url: str
    customer_email: str | None = None
    customer_name: str | None = None
    metadata: Mapping[str, str] = field(default_factory=dict)


@dataclass(frozen=True, slots=True)
class CheckoutSession:
    provider: str
    provider_order_id: str
    # Redirect the browser here (Stripe, PayPal). None for client-side widgets (Razorpay).
    redirect_url: str | None
    # Extra parameters for a client-side widget (e.g. Razorpay checkout.js options).
    client_params: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True, slots=True)
class VerifiedPayment:
    provider: str
    provider_payment_id: str
    provider_order_id: str | None
    reference: str | None
    amount: Decimal
    currency: str
    status: PaymentStatus
    raw: dict[str, Any] = field(default_factory=dict, repr=False)


@dataclass(frozen=True, slots=True)
class WebhookEvent:
    provider: str
    event_id: str
    event_type: str
    payment: VerifiedPayment | None
    raw: dict[str, Any] = field(default_factory=dict, repr=False)


class PaymentProvider(Protocol):
    name: str

    async def create_checkout(self, order: CheckoutOrder) -> CheckoutSession: ...

    async def verify_callback(
        self, payload: Mapping[str, Any], headers: Mapping[str, str]
    ) -> VerifiedPayment: ...

    async def parse_webhook(self, body: bytes, headers: Mapping[str, str]) -> WebhookEvent: ...

    async def fetch_payment(self, provider_payment_id: str) -> VerifiedPayment: ...


# --- Money helpers ---------------------------------------------------------------------------

_ZERO_DECIMAL = frozenset(
    {"BIF", "CLP", "DJF", "GNF", "JPY", "KMF", "KRW", "MGA", "PYG", "RWF", "UGX", "VND",
     "VUV", "XAF", "XOF", "XPF"}
)  # fmt: skip
_THREE_DECIMAL = frozenset({"BHD", "JOD", "KWD", "OMR", "TND"})


def currency_exponent(currency: str) -> int:
    code = currency.upper()
    if code in _ZERO_DECIMAL:
        return 0
    if code in _THREE_DECIMAL:
        return 3
    return 2


def to_minor_units(amount: Decimal, currency: str) -> int:
    exponent = currency_exponent(currency)
    scaled = (amount * (Decimal(10) ** exponent)).quantize(Decimal(1), rounding=ROUND_HALF_UP)
    if scaled <= 0:
        raise ValueError("Payment amount must be positive")
    return int(scaled)


def from_minor_units(value: int | str, currency: str) -> Decimal:
    exponent = currency_exponent(currency)
    return (Decimal(int(value)) / (Decimal(10) ** exponent)).quantize(Decimal(1).scaleb(-exponent))


def format_decimal(amount: Decimal, currency: str) -> str:
    exponent = currency_exponent(currency)
    return str(amount.quantize(Decimal(1).scaleb(-exponent), rounding=ROUND_HALF_UP))


def header(headers: Mapping[str, str], name: str) -> str | None:
    """Case-insensitive header lookup for plain dicts."""
    lowered = name.lower()
    for key, value in headers.items():
        if key.lower() == lowered:
            return value
    return None
