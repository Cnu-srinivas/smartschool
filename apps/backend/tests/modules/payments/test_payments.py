from __future__ import annotations

import hashlib
import hmac
import json
import time
from datetime import timedelta
from typing import Any

import httpx
import pytest
from pydantic import SecretStr

from app.core.config import get_settings
from app.integrations.payments.paypal import PayPalProvider
from app.integrations.payments.razorpay import RazorpayProvider
from app.integrations.payments.stripe import StripeProvider
from app.modules.payments import providers
from app.modules.payments.models import IntentStatus, PaymentIntent
from app.modules.payments.service import reconcile_pending
from app.modules.users.models import UserType
from tests.factories import auth_headers
from tests.modules.fees.helpers import API, build, line_ids

STRIPE_WHSEC = "whsec_test_secret"
RZP_SECRET = "rzp-test-secret"
RZP_WHSEC = "rzp-webhook-secret"


class Gateway:
    """Fake provider backends (httpx MockTransport) with adjustable state."""

    def __init__(self) -> None:
        self.ref: str | None = None
        self.amount_minor = 0
        self.currency = "usd"
        self.status = "paid"
        self.calls: list[str] = []

    # Stripe --------------------------------------------------------------------------------
    def stripe(self, request: httpx.Request) -> httpx.Response:
        self.calls.append(f"{request.method} {request.url.path}")
        path = request.url.path
        if request.method == "POST" and path == "/v1/checkout/sessions":
            form = dict(x.split("=", 1) for x in request.content.decode().split("&"))
            self.ref = httpx.QueryParams(request.content.decode()).get("client_reference_id")
            self.amount_minor = int(form["line_items%5B0%5D%5Bprice_data%5D%5Bunit_amount%5D"])
            return httpx.Response(200, json={"id": "cs_test_1", "url": "https://stripe.test/pay"})
        if path == "/v1/checkout/sessions/cs_test_1":
            return httpx.Response(200, json=self._session())
        if path == "/v1/payment_intents/pi_test_1":
            return httpx.Response(
                200,
                json={
                    "id": "pi_test_1",
                    "object": "payment_intent",
                    "amount": self.amount_minor,
                    "amount_received": self.amount_minor,
                    "currency": self.currency,
                    "status": "succeeded" if self.status == "paid" else "processing",
                    "metadata": {"reference": self.ref},
                },
            )
        return httpx.Response(404, json={})

    def _session(self) -> dict[str, Any]:
        return {
            "id": "cs_test_1",
            "object": "checkout.session",
            "client_reference_id": self.ref,
            "amount_total": self.amount_minor,
            "currency": self.currency,
            "payment_status": self.status,
            "status": "complete",
            "payment_intent": "pi_test_1",
            "metadata": {"reference": self.ref},
        }

    # Razorpay ------------------------------------------------------------------------------
    def razorpay(self, request: httpx.Request) -> httpx.Response:
        self.calls.append(f"{request.method} {request.url.path}")
        if request.method == "POST" and request.url.path == "/v1/orders":
            body = json.loads(request.content)
            self.ref = body["notes"]["reference"]
            self.amount_minor = body["amount"]
            return httpx.Response(200, json={"id": "order_T1", "amount": body["amount"]})
        if request.url.path == "/v1/payments/pay_T1":
            return httpx.Response(
                200,
                json={
                    "id": "pay_T1",
                    "order_id": "order_T1",
                    "amount": self.amount_minor,
                    "currency": self.currency.upper(),
                    "status": "captured",
                    "notes": {"reference": self.ref},
                },
            )
        return httpx.Response(404, json={})


@pytest.fixture
def gateway(monkeypatch):  # type: ignore[no-untyped-def]
    fake = Gateway()
    settings = get_settings().model_copy(
        update={
            "stripe_secret_key": SecretStr("sk_test_x"),
            "stripe_webhook_secret": SecretStr(STRIPE_WHSEC),
            "razorpay_key_id": "rzp_test_key",
            "razorpay_key_secret": SecretStr(RZP_SECRET),
            "razorpay_webhook_secret": SecretStr(RZP_WHSEC),
        }
    )

    def build_provider(name: str):  # type: ignore[no-untyped-def]
        if name == "stripe":
            return StripeProvider(
                settings, client=httpx.AsyncClient(transport=httpx.MockTransport(fake.stripe))
            )
        if name == "razorpay":
            return RazorpayProvider(
                settings, client=httpx.AsyncClient(transport=httpx.MockTransport(fake.razorpay))
            )
        return PayPalProvider(settings)  # raises ProviderNotConfigured

    monkeypatch.setattr(providers, "build_provider", build_provider)
    return fake


def stripe_sig(payload: bytes, secret: str = STRIPE_WHSEC) -> str:
    ts = int(time.time())
    mac = hmac.new(secret.encode(), f"{ts}.".encode() + payload, hashlib.sha256).hexdigest()
    return f"t={ts},v1={mac}"


async def _enable(client, headers, provider: str) -> None:  # type: ignore[no-untyped-def]
    r = await client.patch(
        f"{API}/payments/gateways/{provider}", json={"is_enabled": True}, headers=headers
    )
    assert r.status_code == 200, r.text


async def _checkout(client, factory, gateway, provider="stripe"):  # type: ignore[no-untyped-def]
    s = await build(client, factory)
    await _enable(client, s.headers, provider)
    guardian = await factory.guardian(children=[s.student])
    parent = auth_headers(await factory.user(user_type=UserType.PARENT, guardian=guardian))
    body = {
        "student_id": s.student.id,
        "provider": provider,
        "line_ids": line_ids(s.invoice),
        "idempotency_key": "key-00000001",
    }
    r = await client.post(f"{API}/portal/fees/checkout", json=body, headers=parent)
    assert r.status_code == 201, r.text
    return s, parent, body, r.json()


# --- Gateway settings --------------------------------------------------------------------------


async def test_gateway_settings(client, superadmin_headers, headers_for, gateway) -> None:
    viewer = await headers_for("payment_method:view")
    r = await client.get(f"{API}/payments/gateways", headers=viewer)
    assert r.status_code == 200
    names = {g["provider"]: g for g in r.json()}
    assert names["stripe"]["is_configured"] is True
    assert names["paypal"]["is_configured"] is False
    assert names["stripe"]["webhook_url"].endswith("/payments/webhooks/stripe")
    assert "secret" not in json.dumps(r.json()).lower()
    assert (
        await client.patch(
            f"{API}/payments/gateways/stripe", json={"is_enabled": True}, headers=viewer
        )
    ).status_code == 403
    r = await client.patch(
        f"{API}/payments/gateways/paypal", json={"is_enabled": True}, headers=superadmin_headers
    )
    assert r.status_code == 409
    assert r.json()["error"]["code"] == "provider_not_configured"
    r = await client.patch(
        f"{API}/payments/gateways/stripe",
        json={"is_enabled": True, "display_name": "Card"},
        headers=superadmin_headers,
    )
    assert r.json()["is_enabled"] is True
    assert r.json()["display_name"] == "Card"
    assert (
        await client.get(f"{API}/payments/gateways", headers=await headers_for())
    ).status_code == 403


# --- Checkout ----------------------------------------------------------------------------------


async def test_checkout_amount_is_server_computed_and_idempotent(client, factory, gateway) -> None:
    s, parent, body, checkout = await _checkout(client, factory, gateway)
    assert checkout["amount"] == "1500.00"
    assert checkout["status"] == "pending"
    assert checkout["redirect_url"] == "https://stripe.test/pay"
    assert gateway.amount_minor == 150000
    again = await client.post(f"{API}/portal/fees/checkout", json=body, headers=parent)
    assert again.json()["public_ref"] == checkout["public_ref"]
    assert gateway.calls.count("POST /v1/checkout/sessions") == 1
    changed = {**body, "line_ids": line_ids(s.invoice)[:1]}
    r = await client.post(f"{API}/portal/fees/checkout", json=changed, headers=parent)
    assert r.status_code == 409
    assert r.json()["error"]["code"] == "idempotency_conflict"
    gws = await client.get(f"{API}/portal/fees/gateways", headers=parent)
    assert [g["provider"] for g in gws.json()] == ["stripe"]


async def test_checkout_ownership_and_disabled_gateway(client, factory, gateway) -> None:
    s = await build(client, factory)
    other = await factory.student()
    intruder = auth_headers(await factory.user(user_type=UserType.STUDENT, student=other))
    body = {
        "student_id": s.student.id,
        "provider": "stripe",
        "line_ids": line_ids(s.invoice),
        "idempotency_key": "key-00000002",
    }
    r = await client.post(f"{API}/portal/fees/checkout", json=body, headers=intruder)
    assert r.status_code == 404
    pupil = auth_headers(await factory.user(user_type=UserType.STUDENT, student=s.student))
    r = await client.post(f"{API}/portal/fees/checkout", json=body, headers=pupil)
    assert r.status_code == 409
    assert r.json()["error"]["code"] == "gateway_disabled"
    assert (
        await client.post(f"{API}/portal/fees/checkout", json=body, headers=s.headers)
    ).status_code == 403


async def test_stripe_return_verification_records_once(client, factory, gateway) -> None:
    s, parent, _, checkout = await _checkout(client, factory, gateway)
    ref = checkout["public_ref"]
    r = await client.post(
        f"{API}/portal/fees/checkout/{ref}/verify", json={"session_id": "cs_test_1"}, headers=parent
    )
    assert r.status_code == 200, r.text
    assert r.json()["status"] == "succeeded"
    assert r.json()["receipt_no"]
    again = await client.post(
        f"{API}/portal/fees/checkout/{ref}/verify", json={"session_id": "cs_test_1"}, headers=parent
    )
    assert again.json()["fee_payment_id"] == r.json()["fee_payment_id"]
    payments = await client.get(
        f"{API}/fee-payments", params={"student_id": s.student.id}, headers=s.headers
    )
    assert payments.json()["total"] == 1
    p = payments.json()["items"][0]
    assert p["method"] == "online"
    assert p["provider"] == "stripe"
    assert p["provider_payment_id"] == "pi_test_1"
    assert p["amount"] == "1500.00"
    assert p["collected_by_id"] is None
    account = await client.get(f"{API}/fee-collection/students/{s.student.id}", headers=s.headers)
    assert account.json()["total_balance"] == "0.00"
    other = await factory.student()
    intruder = auth_headers(await factory.user(user_type=UserType.STUDENT, student=other))
    assert (
        await client.get(f"{API}/portal/fees/checkout/{ref}", headers=intruder)
    ).status_code == 404


async def test_amount_mismatch_is_rejected(client, factory, gateway) -> None:
    s, parent, _, checkout = await _checkout(client, factory, gateway)
    gateway.amount_minor = 100  # provider says 1.00 was paid
    r = await client.post(
        f"{API}/portal/fees/checkout/{checkout['public_ref']}/verify",
        json={"session_id": "cs_test_1"},
        headers=parent,
    )
    assert r.status_code == 422
    assert r.json()["error"]["code"] == "payment_verification_failed"
    assert r.json()["error"]["details"]["reason"] == "amount_mismatch"
    payments = await client.get(
        f"{API}/fee-payments", params={"student_id": s.student.id}, headers=s.headers
    )
    assert payments.json()["total"] == 0


async def test_currency_mismatch_is_rejected(client, factory, gateway) -> None:
    _, parent, _, checkout = await _checkout(client, factory, gateway)
    gateway.currency = "eur"
    r = await client.post(
        f"{API}/portal/fees/checkout/{checkout['public_ref']}/verify",
        json={"session_id": "cs_test_1"},
        headers=parent,
    )
    assert r.json()["error"]["details"]["reason"] == "currency_mismatch"


# --- Webhooks ----------------------------------------------------------------------------------


def _stripe_event(event_id: str, gateway: Gateway) -> bytes:
    return json.dumps(
        {
            "id": event_id,
            "type": "checkout.session.completed",
            "data": {"object": gateway._session()},
        }
    ).encode()


async def test_stripe_webhook_idempotent(client, factory, gateway) -> None:
    s, _, _, _ = await _checkout(client, factory, gateway)
    payload = _stripe_event("evt_1", gateway)
    headers = {"Stripe-Signature": stripe_sig(payload), "Content-Type": "application/json"}
    r = await client.post(f"{API}/payments/webhooks/stripe", content=payload, headers=headers)
    assert r.status_code == 200
    assert r.json()["status"] == "recorded"
    r = await client.post(f"{API}/payments/webhooks/stripe", content=payload, headers=headers)
    assert r.json()["status"] == "duplicate"
    # a different event for the same payment is also recorded only once
    other = _stripe_event("evt_2", gateway)
    r = await client.post(
        f"{API}/payments/webhooks/stripe",
        content=other,
        headers={"Stripe-Signature": stripe_sig(other)},
    )
    assert r.json()["status"] == "recorded"
    payments = await client.get(
        f"{API}/fee-payments", params={"student_id": s.student.id}, headers=s.headers
    )
    assert payments.json()["total"] == 1
    assert "GET /v1/payment_intents/pi_test_1" in gateway.calls  # re-fetched from the API


async def test_webhook_bad_signature_rejected(client, factory, gateway) -> None:
    s, _, _, _ = await _checkout(client, factory, gateway)
    payload = _stripe_event("evt_bad", gateway)
    r = await client.post(
        f"{API}/payments/webhooks/stripe",
        content=payload,
        headers={"Stripe-Signature": stripe_sig(payload, "whsec_wrong")},
    )
    assert r.status_code == 400
    assert r.json()["error"]["code"] == "invalid_signature"
    r = await client.post(f"{API}/payments/webhooks/stripe", content=payload)
    assert r.status_code == 400
    assert (await client.post(f"{API}/payments/webhooks/unknown", content=b"{}")).status_code == 404
    r = await client.post(f"{API}/payments/webhooks/paypal", content=b"{}")
    assert r.status_code == 503
    payments = await client.get(
        f"{API}/fee-payments", params={"student_id": s.student.id}, headers=s.headers
    )
    assert payments.json()["total"] == 0


async def test_webhook_amount_mismatch_not_recorded(client, factory, gateway) -> None:
    s, _, _, _ = await _checkout(client, factory, gateway)
    gateway.amount_minor = 5
    payload = _stripe_event("evt_mis", gateway)
    r = await client.post(
        f"{API}/payments/webhooks/stripe",
        content=payload,
        headers={"Stripe-Signature": stripe_sig(payload)},
    )
    assert r.status_code == 200
    assert r.json()["status"] == "amount_mismatch"
    payments = await client.get(
        f"{API}/fee-payments", params={"student_id": s.student.id}, headers=s.headers
    )
    assert payments.json()["total"] == 0


async def test_razorpay_callback_and_webhook(client, factory, gateway) -> None:
    gateway.currency = "USD"
    s, parent, _, checkout = await _checkout(client, factory, gateway, "razorpay")
    assert checkout["redirect_url"] is None
    assert checkout["client_params"]["order_id"] == "order_T1"
    bad = await client.post(
        f"{API}/portal/fees/checkout/{checkout['public_ref']}/verify",
        json={
            "razorpay_order_id": "order_T1",
            "razorpay_payment_id": "pay_T1",
            "razorpay_signature": "0" * 64,
        },
        headers=parent,
    )
    assert bad.json()["error"]["code"] == "payment_verification_failed"
    sig = hmac.new(RZP_SECRET.encode(), b"order_T1|pay_T1", hashlib.sha256).hexdigest()
    r = await client.post(
        f"{API}/portal/fees/checkout/{checkout['public_ref']}/verify",
        json={
            "razorpay_order_id": "order_T1",
            "razorpay_payment_id": "pay_T1",
            "razorpay_signature": sig,
        },
        headers=parent,
    )
    assert r.status_code == 200, r.text
    assert r.json()["status"] == "succeeded"
    event = json.dumps(
        {
            "event": "payment.captured",
            "payload": {
                "payment": {
                    "entity": {
                        "id": "pay_T1",
                        "order_id": "order_T1",
                        "amount": gateway.amount_minor,
                        "currency": "USD",
                        "status": "captured",
                        "notes": {"reference": gateway.ref},
                    }
                }
            },
        }
    ).encode()
    wsig = hmac.new(RZP_WHSEC.encode(), event, hashlib.sha256).hexdigest()
    r = await client.post(
        f"{API}/payments/webhooks/razorpay",
        content=event,
        headers={"X-Razorpay-Signature": wsig, "X-Razorpay-Event-Id": "rzp_evt_1"},
    )
    assert r.json()["status"] == "recorded"  # already recorded -> same payment
    payments = await client.get(
        f"{API}/fee-payments", params={"student_id": s.student.id}, headers=s.headers
    )
    assert payments.json()["total"] == 1


# --- Reconciliation / admin --------------------------------------------------------------------


async def test_reconcile_pending_and_admin_list(client, factory, gateway, db, headers_for) -> None:
    s, _, _, checkout = await _checkout(client, factory, gateway)
    intent = (
        await db.execute(
            PaymentIntent.__table__.select().where(
                PaymentIntent.public_ref == checkout["public_ref"]
            )
        )
    ).first()
    assert intent is not None
    obj = await db.get(PaymentIntent, intent.id)
    assert obj is not None
    obj.created_at = obj.created_at - timedelta(minutes=10)
    await db.commit()
    result = await reconcile_pending(db)
    assert result.succeeded == 1
    await db.refresh(obj)
    assert obj.status is IntentStatus.SUCCEEDED
    assert obj.fee_payment_id is not None
    viewer = await headers_for("search_fees_payment:view")
    r = await client.get(f"{API}/payments/intents", params={"status": "succeeded"}, headers=viewer)
    assert r.json()["items"][0]["receipt_no"]
    assert (
        await client.get(f"{API}/payments/intents", headers=await headers_for())
    ).status_code == 403
    r = await client.post(f"{API}/payments/intents/{obj.id}/recheck", headers=s.headers)
    assert r.status_code == 409
    assert r.json()["error"]["code"] == "not_pending"
