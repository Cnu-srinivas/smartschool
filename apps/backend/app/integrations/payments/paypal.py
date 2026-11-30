"""PayPal Orders v2 adapter (REST via httpx; webhooks verified through PayPal's API)."""

from __future__ import annotations

import json
import time
from collections.abc import Mapping
from decimal import Decimal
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
    format_decimal,
    header,
)

SANDBOX_BASE = "https://api-m.sandbox.paypal.com"
LIVE_BASE = "https://api-m.paypal.com"
_CAPTURE_STATUS = {
    "COMPLETED": PaymentStatus.SUCCEEDED,
    "PENDING": PaymentStatus.PENDING,
    "DECLINED": PaymentStatus.FAILED,
    "FAILED": PaymentStatus.FAILED,
    "REFUNDED": PaymentStatus.REFUNDED,
    "PARTIALLY_REFUNDED": PaymentStatus.SUCCEEDED,
}
_WEBHOOK_HEADERS = {
    "auth_algo": "PAYPAL-AUTH-ALGO",
    "cert_url": "PAYPAL-CERT-URL",
    "transmission_id": "PAYPAL-TRANSMISSION-ID",
    "transmission_sig": "PAYPAL-TRANSMISSION-SIG",
    "transmission_time": "PAYPAL-TRANSMISSION-TIME",
}


class PayPalProvider:
    name = "paypal"

    def __init__(self, settings: Settings, client: httpx.AsyncClient | None = None) -> None:
        self.client_id = settings.paypal_client_id
        self.client_secret = settings.paypal_client_secret.get_secret_value()
        self.webhook_id = settings.paypal_webhook_id
        if not self.client_id or not self.client_secret:
            raise ProviderNotConfigured("PAYPAL_CLIENT_ID / PAYPAL_CLIENT_SECRET are not set")
        self.base_url = LIVE_BASE if settings.payment_mode == "live" else SANDBOX_BASE
        self.client = client
        self._token: tuple[str, float] | None = None

    async def _access_token(self, client: httpx.AsyncClient) -> str:
        if self._token and self._token[1] > time.monotonic():
            return self._token[0]
        response = await client.post(
            f"{self.base_url}/v1/oauth2/token",
            data={"grant_type": "client_credentials"},
            auth=(self.client_id, self.client_secret),
        )
        if response.status_code >= 400:
            raise PaymentProviderError(f"PayPal auth failed ({response.status_code})")
        body = response.json()
        self._token = (body["access_token"], time.monotonic() + int(body["expires_in"]) - 60)
        return self._token[0]

    async def _request(
        self,
        method: str,
        path: str,
        *,
        json_body: dict[str, Any] | None = None,
        request_id: str | None = None,
    ) -> dict[str, Any]:
        async with http_client(self.client) as client:
            token = await self._access_token(client)
            headers = {"Authorization": f"Bearer {token}", "Content-Type": "application/json"}
            if request_id:
                headers["PayPal-Request-Id"] = request_id
            response = await client.request(
                method, f"{self.base_url}{path}", json=json_body, headers=headers
            )
        if response.status_code == 404:
            raise PaymentVerificationError("PayPal object not found")
        if response.status_code >= 400:
            raise PaymentProviderError(
                f"PayPal error {response.status_code}: {response.text[:300]}"
            )
        body: dict[str, Any] = response.json() if response.content else {}
        return body

    async def create_checkout(self, order: CheckoutOrder) -> CheckoutSession:
        created = await self._request(
            "POST",
            "/v2/checkout/orders",
            request_id=f"order-{order.reference}",
            json_body={
                "intent": "CAPTURE",
                "purchase_units": [
                    {
                        "reference_id": order.reference[:256],
                        "custom_id": order.reference[:127],
                        "description": order.description[:127],
                        "amount": {
                            "currency_code": order.currency.upper(),
                            "value": format_decimal(order.amount, order.currency),
                        },
                    }
                ],
                "application_context": {
                    "return_url": order.success_url,
                    "cancel_url": order.cancel_url,
                    "user_action": "PAY_NOW",
                    "shipping_preference": "NO_SHIPPING",
                },
            },
        )
        approve = next(
            (
                link["href"]
                for link in created.get("links", [])
                if link.get("rel") in ("approve", "payer-action")
            ),
            None,
        )
        return CheckoutSession(
            provider=self.name, provider_order_id=created["id"], redirect_url=approve
        )

    async def verify_callback(
        self, payload: Mapping[str, Any], headers: Mapping[str, str]
    ) -> VerifiedPayment:
        """Capture (idempotently) the approved order named by ``token``/``order_id``."""
        order_id = str(payload.get("order_id") or payload.get("token") or "")
        if not order_id:
            raise PaymentVerificationError("Missing PayPal order id")
        order = await self._request("GET", f"/v2/checkout/orders/{order_id}")
        if order.get("status") == "APPROVED":
            order = await self._request(
                "POST", f"/v2/checkout/orders/{order_id}/capture", request_id=f"capture-{order_id}"
            )
        if order.get("status") != "COMPLETED":
            raise PaymentVerificationError(f"PayPal order not completed ({order.get('status')})")
        unit = (order.get("purchase_units") or [{}])[0]
        captures = (unit.get("payments") or {}).get("captures") or []
        if not captures:
            raise PaymentVerificationError("PayPal order has no capture")
        return self._from_capture(
            captures[0], order_id=order_id, reference=unit.get("reference_id")
        )

    async def parse_webhook(self, body: bytes, headers: Mapping[str, str]) -> WebhookEvent:
        if not self.webhook_id:
            raise ProviderNotConfigured("PAYPAL_WEBHOOK_ID is not set")
        event: dict[str, Any] = json.loads(body)
        verification: dict[str, Any] = {"webhook_id": self.webhook_id, "webhook_event": event}
        for field, name in _WEBHOOK_HEADERS.items():
            value = header(headers, name)
            if not value:
                raise PaymentVerificationError(f"Missing PayPal header {name}")
            verification[field] = value
        result = await self._request(
            "POST", "/v1/notifications/verify-webhook-signature", json_body=verification
        )
        if result.get("verification_status") != "SUCCESS":
            raise PaymentVerificationError("Invalid PayPal webhook signature")
        event_type = str(event.get("event_type", ""))
        payment = None
        resource = event.get("resource") or {}
        if event_type.startswith("PAYMENT.CAPTURE."):
            related = (resource.get("supplementary_data") or {}).get("related_ids") or {}
            payment = self._from_capture(
                resource, order_id=related.get("order_id"), reference=resource.get("custom_id")
            )
        return WebhookEvent(
            provider=self.name,
            event_id=str(event.get("id", "")),
            event_type=event_type,
            payment=payment,
            raw=event,
        )

    async def fetch_payment(self, provider_payment_id: str) -> VerifiedPayment:
        capture = await self._request("GET", f"/v2/payments/captures/{provider_payment_id}")
        related = (capture.get("supplementary_data") or {}).get("related_ids") or {}
        return self._from_capture(
            capture, order_id=related.get("order_id"), reference=capture.get("custom_id")
        )

    def _from_capture(
        self, capture: Mapping[str, Any], *, order_id: str | None, reference: str | None
    ) -> VerifiedPayment:
        amount = capture.get("amount") or {}
        return VerifiedPayment(
            provider=self.name,
            provider_payment_id=str(capture["id"]),
            provider_order_id=order_id,
            reference=capture.get("custom_id") or reference,
            amount=Decimal(str(amount.get("value", "0"))),
            currency=str(amount.get("currency_code", "")).upper(),
            status=_CAPTURE_STATUS.get(str(capture.get("status")), PaymentStatus.PENDING),
            raw=dict(capture),
        )
