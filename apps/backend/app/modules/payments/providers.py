"""Adapter construction. Tests replace :func:`build_provider` to inject mocked HTTP clients."""

from __future__ import annotations

from app.core.config import get_settings
from app.integrations.payments import (
    PaymentProvider,
    ProviderNotConfigured,
    get_payment_provider,
)


def build_provider(name: str) -> PaymentProvider:
    """The configured adapter for ``name`` (credentials come from the environment)."""
    return get_payment_provider(name, get_settings())


def is_configured(name: str) -> bool:
    try:
        build_provider(name)
    except ProviderNotConfigured:
        return False
    return True
