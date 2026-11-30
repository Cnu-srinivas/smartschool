"""Stripe Checkout adapter (REST via httpx; webhook signatures via the stripe SDK)."""

from __future__ import annotations

import json
from collections.abc import Mapping
from typing import Any

import httpx
import stripe as stripe_sdk

from app.core.config import Settings
from app.integrations.http import http_client
from app.integrations.payments.base import (
    CheckoutOrder,
    CheckoutSession,
    PaymentProviderError,
    PaymentStatus,
    PaymentVerificationError,
    ProviderNotConfigured,
    VerifiedPayment,
    WebhookEvent,
    from_minor_units,
    header,
    to_minor_units,
)

API_BASE = "https://api.stripe.com/v1"
WEBHOOK_TOLERANCE_SECONDS = 300
_PAYMENT_EVENTS = {
    "checkout.session.completed",
    "checkout.session.async_payment_succeeded",
    "checkout.session.async_payment_failed",
    "payment_intent.succeeded",
    "payment_intent.payment_failed",
}


class StripeProvider:
    name = "stripe"

    def __init__(self, settings: Settings, client: httpx.AsyncClient | None = None) -> None:
        self.secret_key = settings.stripe_secret_key.get_secret_value()
        self.webhook_secret = settings.stripe_webhook_secret.get_secret_value()
        if not self.secret_key:
            raise ProviderNotConfigured("STRIPE_SECRET_KEY is not set")
        self.client = client

    async def _request(
        self, method: str, path: str, *, data: dict[str, Any] | None = None, key: str | None = None
    ) -> dict[str, Any]:
        headers = {"Stripe-Version": "2024-06-20"}
        if key:
            headers["Idempotency-Key"] = key
        async with http_client(self.client) as client:
            response = await client.request(
                method, f"{API_BASE}{path}", data=data, headers=headers,
                auth=(self.secret_key, ""),
            )  # fmt: skip
        if response.status_code == 404:
            raise PaymentVerificationError("Stripe object not found")
        if response.status_code >= 400:
            raise PaymentProviderError(
                f"Stripe error {response.status_code}: {response.text[:300]}"
            )
        body: dict[str, Any] = response.json()
        return body

    async def create_checkout(self, order: CheckoutOrder) -> CheckoutSession:
        separator = "&" if "?" in order.success_url else "?"
        data: dict[str, Any] = {
            "mode": "payment",
            "success_url": f"{order.success_url}{separator}session_id={{CHECKOUT_SESSION_ID}}",
            "cancel_url": order.cancel_url,
            "client_reference_id": order.reference,
            "line_items[0][quantity]": 1,
            "line_items[0][price_data][currency]": order.currency.lower(),
            "line_items[0][price_data][unit_amount]": to_minor_units(order.amount, order.currency),
            "line_items[0][price_data][product_data][name]": order.description[:250],
            "metadata[reference]": order.reference,
            "payment_intent_data[metadata][reference]": order.reference,
        }
        if order.customer_email:
            data["customer_email"] = order.customer_email
        for key, value in order.metadata.items():
            data[f"metadata[{key}]"] = value
        session = await self._request(
            "POST", "/checkout/sessions", data=data, key=f"checkout-{order.reference}"
        )
        return CheckoutSession(
            provider=self.name, provider_order_id=session["id"], redirect_url=session.get("url")
        )

    async def verify_callback(
        self, payload: Mapping[str, Any], headers: Mapping[str, str]
    ) -> VerifiedPayment:
        session_id = str(payload.get("session_id") or "")
        if not session_id.startswith("cs_"):
            raise PaymentVerificationError("Missing Stripe checkout session id")
        return await self.fetch_payment(session_id)

    async def parse_webhook(self, body: bytes, headers: Mapping[str, str]) -> WebhookEvent:
        if not self.webhook_secret:
            raise ProviderNotConfigured("STRIPE_WEBHOOK_SECRET is not set")
        signature = header(headers, "Stripe-Signature")
        try:
            stripe_sdk.WebhookSignature.verify_header(
                body.decode("utf-8"), signature, self.webhook_secret, WEBHOOK_TOLERANCE_SECONDS
            )
        except (stripe_sdk.SignatureVerificationError, UnicodeDecodeError) as exc:
            raise PaymentVerificationError("Invalid Stripe webhook signature") from exc
        event: dict[str, Any] = json.loads(body)
        event_type = str(event.get("type", ""))
        payment = None
        if event_type in _PAYMENT_EVENTS:
            obj = event.get("data", {}).get("object", {})
            payment = (
                self._from_session(obj)
                if obj.get("object") == "checkout.session"
                else self._from_intent(obj)
            )
        return WebhookEvent(
            provider=self.name,
            event_id=str(event.get("id", "")),
            event_type=event_type,
            payment=payment,
            raw=event,
        )

    async def fetch_payment(self, provider_payment_id: str) -> VerifiedPayment:
        if provider_payment_id.startswith("cs_"):
            session = await self._request("GET", f"/checkout/sessions/{provider_payment_id}")
            return self._from_session(session)
        if provider_payment_id.startswith("pi_"):
            intent = await self._request("GET", f"/payment_intents/{provider_payment_id}")
            return self._from_intent(intent)
        raise PaymentVerificationError("Unknown Stripe payment id format")

    def _from_session(self, session: Mapping[str, Any]) -> VerifiedPayment:
        currency = str(session.get("currency") or "").upper()
        status_map = {
            "paid": PaymentStatus.SUCCEEDED,
            "no_payment_required": PaymentStatus.SUCCEEDED,
        }
        status = status_map.get(str(session.get("payment_status")), PaymentStatus.PENDING)
        if session.get("status") == "expired":
            status = PaymentStatus.FAILED
        intent = session.get("payment_intent")
        intent_id = intent.get("id") if isinstance(intent, Mapping) else intent
        return VerifiedPayment(
            provider=self.name,
            provider_payment_id=str(intent_id or session["id"]),
            provider_order_id=str(session["id"]),
            reference=session.get("client_reference_id")
            or (session.get("metadata") or {}).get("reference"),
            amount=from_minor_units(session.get("amount_total") or 0, currency),
            currency=currency,
            status=status,
            raw=dict(session),
        )

    def _from_intent(self, intent: Mapping[str, Any]) -> VerifiedPayment:
        currency = str(intent.get("currency") or "").upper()
        status_map = {
            "succeeded": PaymentStatus.SUCCEEDED,
            "canceled": PaymentStatus.FAILED,
            "requires_payment_method": PaymentStatus.FAILED,
        }
        received = intent.get("amount_received") or intent.get("amount") or 0
        return VerifiedPayment(
            provider=self.name,
            provider_payment_id=str(intent["id"]),
            provider_order_id=None,
            reference=(intent.get("metadata") or {}).get("reference"),
            amount=from_minor_units(received, currency),
            currency=currency,
            status=status_map.get(str(intent.get("status")), PaymentStatus.PENDING),
            raw=dict(intent),
        )
