"""Razorpay Orders adapter (REST via httpx, HMAC-SHA256 signature verification)."""

from __future__ import annotations

import hashlib
import hmac
import json
from collections.abc import Mapping
from typing import Any

import httpx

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

API_BASE = "https://api.razorpay.com/v1"
_STATUS = {
    "captured": PaymentStatus.SUCCEEDED,
    "authorized": PaymentStatus.PENDING,
    "created": PaymentStatus.PENDING,
    "failed": PaymentStatus.FAILED,
    "refunded": PaymentStatus.REFUNDED,
}


def razorpay_signature(secret: str, message: bytes) -> str:
    return hmac.new(secret.encode(), message, hashlib.sha256).hexdigest()


class RazorpayProvider:
    name = "razorpay"

    def __init__(self, settings: Settings, client: httpx.AsyncClient | None = None) -> None:
        self.key_id = settings.razorpay_key_id
        self.key_secret = settings.razorpay_key_secret.get_secret_value()
        self.webhook_secret = settings.razorpay_webhook_secret.get_secret_value()
        if not self.key_id or not self.key_secret:
            raise ProviderNotConfigured("RAZORPAY_KEY_ID / RAZORPAY_KEY_SECRET are not set")
        self.client = client

    async def _request(
        self, method: str, path: str, *, json_body: dict[str, Any] | None = None
    ) -> dict[str, Any]:
        async with http_client(self.client) as client:
            response = await client.request(
                method, f"{API_BASE}{path}", json=json_body, auth=(self.key_id, self.key_secret)
            )
        if response.status_code in (400, 404) and method == "GET":
            raise PaymentVerificationError("Razorpay object not found")
        if response.status_code >= 400:
            raise PaymentProviderError(
                f"Razorpay error {response.status_code}: {response.text[:300]}"
            )
        body: dict[str, Any] = response.json()
        return body

    async def create_checkout(self, order: CheckoutOrder) -> CheckoutSession:
        amount = to_minor_units(order.amount, order.currency)
        created = await self._request(
            "POST",
            "/orders",
            json_body={
                "amount": amount,
                "currency": order.currency.upper(),
                "receipt": order.reference[:40],
                "notes": {"reference": order.reference, **dict(order.metadata)},
            },
        )
        return CheckoutSession(
            provider=self.name,
            provider_order_id=created["id"],
            redirect_url=None,
            client_params={
                "key": self.key_id,
                "order_id": created["id"],
                "amount": amount,
                "currency": order.currency.upper(),
                "description": order.description,
                "prefill": {"email": order.customer_email or "", "name": order.customer_name or ""},
                "callback_url": order.success_url,
            },
        )

    async def verify_callback(
        self, payload: Mapping[str, Any], headers: Mapping[str, str]
    ) -> VerifiedPayment:
        order_id = str(payload.get("razorpay_order_id") or "")
        payment_id = str(payload.get("razorpay_payment_id") or "")
        signature = str(payload.get("razorpay_signature") or "")
        if not (order_id and payment_id and signature):
            raise PaymentVerificationError("Missing Razorpay callback fields")
        expected = razorpay_signature(self.key_secret, f"{order_id}|{payment_id}".encode())
        if not hmac.compare_digest(expected, signature):
            raise PaymentVerificationError("Invalid Razorpay payment signature")
        payment = await self.fetch_payment(payment_id)
        if payment.provider_order_id != order_id:
            raise PaymentVerificationError("Razorpay payment does not belong to this order")
        return payment

    async def parse_webhook(self, body: bytes, headers: Mapping[str, str]) -> WebhookEvent:
        if not self.webhook_secret:
            raise ProviderNotConfigured("RAZORPAY_WEBHOOK_SECRET is not set")
        signature = header(headers, "X-Razorpay-Signature") or ""
        expected = razorpay_signature(self.webhook_secret, body)
        if not hmac.compare_digest(expected, signature):
            raise PaymentVerificationError("Invalid Razorpay webhook signature")
        event: dict[str, Any] = json.loads(body)
        entity = (event.get("payload", {}).get("payment") or {}).get("entity")
        return WebhookEvent(
            provider=self.name,
            event_id=header(headers, "X-Razorpay-Event-Id") or str(event.get("created_at", "")),
            event_type=str(event.get("event", "")),
            payment=self._to_payment(entity) if entity else None,
            raw=event,
        )

    async def fetch_payment(self, provider_payment_id: str) -> VerifiedPayment:
        if not provider_payment_id.startswith("pay_"):
            raise PaymentVerificationError("Unknown Razorpay payment id format")
        return self._to_payment(await self._request("GET", f"/payments/{provider_payment_id}"))

    def _to_payment(self, entity: Mapping[str, Any]) -> VerifiedPayment:
        currency = str(entity.get("currency") or "").upper()
        return VerifiedPayment(
            provider=self.name,
            provider_payment_id=str(entity["id"]),
            provider_order_id=entity.get("order_id"),
            reference=(entity.get("notes") or {}).get("reference")
            if isinstance(entity.get("notes"), Mapping)
            else None,
            amount=from_minor_units(entity.get("amount") or 0, currency),
            currency=currency,
            status=_STATUS.get(str(entity.get("status")), PaymentStatus.PENDING),
            raw=dict(entity),
        )
