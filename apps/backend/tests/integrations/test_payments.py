from __future__ import annotations

import hashlib
import hmac
import json
import time
from decimal import Decimal

import httpx
import pytest
from pydantic import SecretStr

from app.core.config import get_settings
from app.integrations.payments import (
    CheckoutOrder,
    PaymentStatus,
    PaymentVerificationError,
    ProviderNotConfigured,
    from_minor_units,
    get_payment_provider,
    to_minor_units,
)
from app.integrations.payments.paypal import PayPalProvider
from app.integrations.payments.razorpay import RazorpayProvider
from app.integrations.payments.stripe import StripeProvider


def settings(**overrides: object):
    return get_settings().model_copy(update=overrides)


def mock_client(handler) -> httpx.AsyncClient:  # type: ignore[no-untyped-def]
    return httpx.AsyncClient(transport=httpx.MockTransport(handler))


def test_minor_units() -> None:
    assert to_minor_units(Decimal("12.34"), "usd") == 1234
    assert to_minor_units(Decimal("500"), "JPY") == 500
    assert to_minor_units(Decimal("1.2345"), "KWD") == 1235
    assert from_minor_units(1234, "INR") == Decimal("12.34")
    with pytest.raises(ValueError, match="positive"):
        to_minor_units(Decimal("0"), "USD")


def test_unconfigured_provider() -> None:
    with pytest.raises(ProviderNotConfigured):
        get_payment_provider("stripe", settings(stripe_secret_key=SecretStr("")))


# --- Razorpay ------------------------------------------------------------------------------

RZP = {
    "razorpay_key_id": "rzp_test_key",
    "razorpay_key_secret": SecretStr("rzp-secret"),
    "razorpay_webhook_secret": SecretStr("rzp-webhook"),
}


def _rzp_payment(status: str = "captured") -> dict:
    return {
        "id": "pay_123", "order_id": "order_9", "amount": 125000, "currency": "INR",
        "status": status, "notes": {"reference": "inv-7"},
    }  # fmt: skip


async def test_razorpay_callback_verification() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path == "/v1/payments/pay_123"
        return httpx.Response(200, json=_rzp_payment())

    provider = RazorpayProvider(settings(**RZP), client=mock_client(handler))
    signature = hmac.new(b"rzp-secret", b"order_9|pay_123", hashlib.sha256).hexdigest()
    payment = await provider.verify_callback(
        {
            "razorpay_order_id": "order_9",
            "razorpay_payment_id": "pay_123",
            "razorpay_signature": signature,
        },
        {},
    )
    assert payment.amount == Decimal("1250.00")
    assert payment.status is PaymentStatus.SUCCEEDED
    assert payment.reference == "inv-7"

    with pytest.raises(PaymentVerificationError):
        await provider.verify_callback(
            {"razorpay_order_id": "order_9", "razorpay_payment_id": "pay_123",
             "razorpay_signature": "0" * 64},
            {},
        )  # fmt: skip


async def test_razorpay_callback_rejects_payment_from_other_order() -> None:
    other = {**_rzp_payment(), "order_id": "order_other"}
    provider = RazorpayProvider(
        settings(**RZP), client=mock_client(lambda r: httpx.Response(200, json=other))
    )
    signature = hmac.new(b"rzp-secret", b"order_9|pay_123", hashlib.sha256).hexdigest()
    with pytest.raises(PaymentVerificationError):
        await provider.verify_callback(
            {"razorpay_order_id": "order_9", "razorpay_payment_id": "pay_123",
             "razorpay_signature": signature},
            {},
        )  # fmt: skip


async def test_razorpay_webhook() -> None:
    provider = RazorpayProvider(settings(**RZP))
    body = json.dumps(
        {"event": "payment.captured", "payload": {"payment": {"entity": _rzp_payment()}}}
    ).encode()
    sig = hmac.new(b"rzp-webhook", body, hashlib.sha256).hexdigest()
    event = await provider.parse_webhook(
        body, {"X-Razorpay-Signature": sig, "X-Razorpay-Event-Id": "evt_1"}
    )
    assert event.event_id == "evt_1"
    assert event.payment is not None
    assert event.payment.provider_payment_id == "pay_123"
    with pytest.raises(PaymentVerificationError):
        await provider.parse_webhook(body, {"X-Razorpay-Signature": "bad"})


async def test_razorpay_create_checkout_sends_minor_units() -> None:
    seen: dict = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen.update(json.loads(request.content))
        return httpx.Response(200, json={"id": "order_new"})

    provider = RazorpayProvider(settings(**RZP), client=mock_client(handler))
    session = await provider.create_checkout(
        CheckoutOrder(
            reference="inv-7",
            amount=Decimal("1250.50"),
            currency="INR",
            description="Fees",
            success_url="https://app/ok",
            cancel_url="https://app/cancel",
        )
    )
    assert seen["amount"] == 125050
    assert session.redirect_url is None
    assert session.client_params["order_id"] == "order_new"


# --- Stripe --------------------------------------------------------------------------------

STRIPE = {
    "stripe_secret_key": SecretStr("sk_test_123"),
    "stripe_webhook_secret": SecretStr("whsec_test"),
}


def _stripe_header(body: bytes, secret: str = "whsec_test", ts: int | None = None) -> str:
    ts = ts or int(time.time())
    sig = hmac.new(secret.encode(), f"{ts}.".encode() + body, hashlib.sha256).hexdigest()
    return f"t={ts},v1={sig}"


async def test_stripe_webhook_signature() -> None:
    provider = StripeProvider(settings(**STRIPE))
    session = {
        "object": "checkout.session", "id": "cs_1", "payment_intent": "pi_1",
        "payment_status": "paid", "status": "complete", "amount_total": 5000,
        "currency": "usd", "client_reference_id": "inv-1",
    }  # fmt: skip
    body = json.dumps(
        {"id": "evt_1", "type": "checkout.session.completed", "data": {"object": session}}
    ).encode()

    event = await provider.parse_webhook(body, {"Stripe-Signature": _stripe_header(body)})

    assert event.payment is not None
    assert event.payment.amount == Decimal("50.00")
    assert event.payment.provider_payment_id == "pi_1"
    assert event.payment.reference == "inv-1"
    with pytest.raises(PaymentVerificationError):
        await provider.parse_webhook(body, {"Stripe-Signature": _stripe_header(body, "wrong")})
    old = _stripe_header(body, ts=int(time.time()) - 3600)
    with pytest.raises(PaymentVerificationError):
        await provider.parse_webhook(body, {"Stripe-Signature": old})


async def test_stripe_callback_looks_up_session() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path == "/v1/checkout/sessions/cs_9"
        return httpx.Response(
            200,
            json={"id": "cs_9", "payment_intent": "pi_9", "payment_status": "unpaid",
                  "amount_total": 100, "currency": "usd"},
        )  # fmt: skip

    provider = StripeProvider(settings(**STRIPE), client=mock_client(handler))
    payment = await provider.verify_callback({"session_id": "cs_9"}, {})
    assert payment.status is PaymentStatus.PENDING
    with pytest.raises(PaymentVerificationError):
        await provider.verify_callback({"session_id": "../admin"}, {})


# --- PayPal --------------------------------------------------------------------------------

PAYPAL = {
    "paypal_client_id": "client",
    "paypal_client_secret": SecretStr("secret"),
    "paypal_webhook_id": "WH-1",
}
PP_HEADERS = {
    "PAYPAL-AUTH-ALGO": "SHA256withRSA",
    "PAYPAL-CERT-URL": "https://api.sandbox.paypal.com/cert",
    "PAYPAL-TRANSMISSION-ID": "t-1",
    "PAYPAL-TRANSMISSION-SIG": "sig",
    "PAYPAL-TRANSMISSION-TIME": "2026-01-01T00:00:00Z",
}


def _paypal_handler(verification_status: str):  # type: ignore[no-untyped-def]
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/v1/oauth2/token":
            return httpx.Response(200, json={"access_token": "tok", "expires_in": 3600})
        if request.url.path == "/v1/notifications/verify-webhook-signature":
            sent = json.loads(request.content)
            assert sent["webhook_id"] == "WH-1"
            assert sent["transmission_id"] == "t-1"
            return httpx.Response(200, json={"verification_status": verification_status})
        raise AssertionError(request.url)

    return handler


async def test_paypal_webhook_verified_via_api() -> None:
    body = json.dumps(
        {
            "id": "WH-EVT-1",
            "event_type": "PAYMENT.CAPTURE.COMPLETED",
            "resource": {
                "id": "CAP-1",
                "status": "COMPLETED",
                "custom_id": "inv-3",
                "amount": {"value": "20.00", "currency_code": "USD"},
                "supplementary_data": {"related_ids": {"order_id": "ORD-1"}},
            },
        }
    ).encode()
    ok = PayPalProvider(settings(**PAYPAL), client=mock_client(_paypal_handler("SUCCESS")))
    event = await ok.parse_webhook(body, PP_HEADERS)
    assert event.payment is not None
    assert event.payment.amount == Decimal("20.00")
    assert event.payment.provider_order_id == "ORD-1"

    bad = PayPalProvider(settings(**PAYPAL), client=mock_client(_paypal_handler("FAILURE")))
    with pytest.raises(PaymentVerificationError):
        await bad.parse_webhook(body, PP_HEADERS)
    with pytest.raises(PaymentVerificationError):
        await ok.parse_webhook(body, {})
