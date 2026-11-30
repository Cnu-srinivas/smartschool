"""Payment providers. Use :func:`get_payment_provider` - never instantiate per request."""

from __future__ import annotations

from app.core.config import Settings, get_settings
from app.integrations.payments.base import (
    CheckoutOrder,
    CheckoutSession,
    PaymentError,
    PaymentProvider,
    PaymentProviderError,
    PaymentStatus,
    PaymentVerificationError,
    ProviderNotConfigured,
    VerifiedPayment,
    WebhookEvent,
    from_minor_units,
    to_minor_units,
)
from app.integrations.payments.paypal import PayPalProvider
from app.integrations.payments.razorpay import RazorpayProvider
from app.integrations.payments.stripe import StripeProvider

PROVIDERS: dict[str, type[StripeProvider] | type[RazorpayProvider] | type[PayPalProvider]] = {
    "stripe": StripeProvider,
    "razorpay": RazorpayProvider,
    "paypal": PayPalProvider,
}


def get_payment_provider(name: str, settings: Settings | None = None) -> PaymentProvider:
    cls = PROVIDERS.get(name)
    if cls is None:
        raise ProviderNotConfigured(f"Unknown payment provider '{name}'")
    return cls(settings or get_settings())


def configured_providers(settings: Settings | None = None) -> list[str]:
    """Names of providers whose credentials are present."""
    names = []
    for name in PROVIDERS:
        try:
            get_payment_provider(name, settings)
        except ProviderNotConfigured:
            continue
        names.append(name)
    return names


__all__ = [
    "PROVIDERS",
    "CheckoutOrder",
    "CheckoutSession",
    "PaymentError",
    "PaymentProvider",
    "PaymentProviderError",
    "PaymentStatus",
    "PaymentVerificationError",
    "ProviderNotConfigured",
    "VerifiedPayment",
    "WebhookEvent",
    "configured_providers",
    "from_minor_units",
    "get_payment_provider",
    "to_minor_units",
]
