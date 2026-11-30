"""Online fee payments: checkout, server-side verification, webhooks, reconciliation.

Flow (every provider):
1. The portal asks to pay some invoice lines. The server computes the amount from the lines
   (balance + accrued fine), creates a ``payment_intents`` row (idempotent per user + key) and
   calls the adapter's ``create_checkout`` with our ``public_ref`` as the reference.
2. The payment is **only** completed from server-side evidence: ``verify_callback`` (signature
   and/or provider API lookup) on return, or a signature-verified webhook followed by a
   ``fetch_payment`` API lookup. The browser redirect alone never records anything.
3. Before recording we require: status succeeded, reference/order id matching the intent,
   amount and currency equal to the intent. Then ``fees.collection.record_payment`` stores it,
   idempotently on ``(provider, provider_payment_id)`` and on ``payment_intents.fee_payment_id``.
4. ``reconcile_pending`` (ARQ cron) re-checks pending intents and expires stale ones.
"""

from __future__ import annotations

import secrets
from collections.abc import Mapping
from datetime import timedelta
from decimal import Decimal
from typing import Any

import structlog
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import audit
from app.core.config import get_settings
from app.core.db import utcnow
from app.core.deps import CurrentUser
from app.core.errors import (
    AppError,
    BadRequest,
    Conflict,
    NotFound,
    ServiceUnavailable,
    ValidationFailed,
)
from app.core.ownership import accessible_student_ids
from app.core.pagination import Page, PageParams, apply_sort, paginate
from app.integrations.payments import (
    PROVIDERS,
    CheckoutOrder,
    PaymentError,
    PaymentProviderError,
    PaymentVerificationError,
    ProviderNotConfigured,
    VerifiedPayment,
)
from app.integrations.payments import PaymentStatus as ProviderStatus
from app.modules.fees import billing, collection
from app.modules.fees import notifications as fee_notifications
from app.modules.fees import portal as fees_portal
from app.modules.fees import repository as fees_repo
from app.modules.fees.models import FeePayment, LineKind, PaymentMethod, PaymentSource
from app.modules.fees.schemas import AllocationInput
from app.modules.payments import providers
from app.modules.payments.models import (
    GatewayProvider,
    IntentStatus,
    PaymentGatewaySetting,
    PaymentIntent,
    PaymentIntentLine,
    PaymentWebhookEvent,
)
from app.modules.payments.schemas import (
    CheckoutRead,
    CheckoutStart,
    CheckoutVerify,
    GatewayRead,
    GatewayUpdate,
    IntentLineRead,
    PaymentIntentRead,
    PortalGateway,
    ReconcileResult,
)

logger = structlog.get_logger(__name__)
INTENT_TTL = timedelta(hours=24)
RECHECK_AFTER = timedelta(minutes=2)
MAX_CHECKS = 50
_DEFAULT_NAMES = {
    GatewayProvider.STRIPE: "Card (Stripe)",
    GatewayProvider.RAZORPAY: "Razorpay",
    GatewayProvider.PAYPAL: "PayPal",
}


class VerificationFailed(AppError):
    status_code = 422
    code = "payment_verification_failed"
    message = "The payment could not be verified"


# --- Gateway settings --------------------------------------------------------------------------


async def _gateway_rows(db: AsyncSession) -> dict[GatewayProvider, PaymentGatewaySetting]:
    rows = (await db.execute(select(PaymentGatewaySetting))).scalars()
    return {r.provider: r for r in rows}


def _webhook_configured(name: str) -> bool:
    settings = get_settings()
    return bool(
        {
            "stripe": settings.stripe_webhook_secret.get_secret_value(),
            "razorpay": settings.razorpay_webhook_secret.get_secret_value(),
            "paypal": settings.paypal_webhook_id,
        }.get(name)
    )


def _public_key(name: str) -> str | None:
    settings = get_settings()
    return {
        "stripe": settings.stripe_publishable_key or None,
        "razorpay": settings.razorpay_key_id or None,
        "paypal": settings.paypal_client_id or None,
    }.get(name)


def _gateway_read(provider: GatewayProvider, row: PaymentGatewaySetting | None) -> GatewayRead:
    settings = get_settings()
    base = f"{settings.app_base_url.rstrip('/')}{settings.api_v1_prefix}"
    return GatewayRead(
        provider=provider,
        display_name=(row.display_name if row else None) or _DEFAULT_NAMES[provider],
        is_enabled=bool(row and row.is_enabled),
        is_configured=providers.is_configured(provider.value),
        webhook_configured=_webhook_configured(provider.value),
        mode=settings.payment_mode,
        webhook_url=f"{base}/payments/webhooks/{provider.value}",
        public_key=_public_key(provider.value),
    )


async def list_gateways(db: AsyncSession) -> list[GatewayRead]:
    rows = await _gateway_rows(db)
    return [_gateway_read(p, rows.get(p)) for p in GatewayProvider]


async def update_gateway(
    db: AsyncSession, actor: CurrentUser, provider: GatewayProvider, data: GatewayUpdate
) -> GatewayRead:
    rows = await _gateway_rows(db)
    row = rows.get(provider)
    if row is None:
        row = PaymentGatewaySetting(provider=provider, is_enabled=False)
        db.add(row)
    before = {"is_enabled": row.is_enabled, "display_name": row.display_name}
    if data.is_enabled is True and not providers.is_configured(provider.value):
        raise Conflict(
            "Set this gateway's credentials in the server environment before enabling it",
            code="provider_not_configured",
        )
    if data.is_enabled is not None:
        row.is_enabled = data.is_enabled
    if "display_name" in data.model_fields_set:
        row.display_name = data.display_name or None
    await db.flush()
    after = {"is_enabled": row.is_enabled, "display_name": row.display_name}
    await audit.record(
        db, actor, "update", "payment_gateway", provider.value, audit.diff(before, after)
    )
    await db.commit()
    return _gateway_read(provider, row)


async def enabled_gateways(db: AsyncSession) -> list[PortalGateway]:
    rows = await _gateway_rows(db)
    result = []
    for provider in GatewayProvider:
        row = rows.get(provider)
        if row and row.is_enabled and providers.is_configured(provider.value):
            result.append(
                PortalGateway(
                    provider=provider,
                    display_name=row.display_name or _DEFAULT_NAMES[provider],
                )
            )
    return result


async def _require_enabled(db: AsyncSession, provider: GatewayProvider) -> None:
    row = (await _gateway_rows(db)).get(provider)
    if row is None or not row.is_enabled:
        raise Conflict("This payment method is not available", code="gateway_disabled")


# --- Reads -------------------------------------------------------------------------------------


async def _receipt_no(db: AsyncSession, payment_id: int | None) -> str | None:
    if payment_id is None:
        return None
    payment = await db.get(FeePayment, payment_id)
    return payment.receipt_no if payment else None


async def checkout_read(db: AsyncSession, intent: PaymentIntent) -> CheckoutRead:
    return CheckoutRead(
        public_ref=intent.public_ref,
        provider=intent.provider,
        status=intent.status,
        amount=intent.amount,
        currency=intent.currency,
        redirect_url=intent.redirect_url,
        client_params=intent.client_params or {},
        lines=[IntentLineRead.model_validate(line) for line in intent.lines],
        fee_payment_id=intent.fee_payment_id,
        receipt_no=await _receipt_no(db, intent.fee_payment_id),
        failure_reason=intent.failure_reason,
    )


INTENT_SORT = {"created_at": PaymentIntent.created_at, "amount": PaymentIntent.amount}


async def list_intents(
    db: AsyncSession,
    params: PageParams,
    status: IntentStatus | None,
    provider: GatewayProvider | None,
    student_id: int | None,
) -> Page[PaymentIntentRead]:
    stmt = select(PaymentIntent)
    if status:
        stmt = stmt.where(PaymentIntent.status == status)
    if provider:
        stmt = stmt.where(PaymentIntent.provider == provider)
    if student_id:
        stmt = stmt.where(PaymentIntent.student_id == student_id)
    if params.search:
        term = params.search
        stmt = stmt.where(
            (PaymentIntent.public_ref == term)
            | (PaymentIntent.provider_order_id == term)
            | (PaymentIntent.provider_payment_id == term)
        )
    stmt = apply_sort(stmt, params.sort, INTENT_SORT, [PaymentIntent.created_at.desc()])
    rows, total = await paginate(db, stmt, params)
    students = await fees_repo.students_by_id(db, {r.student_id for r in rows})
    items = []
    for row in rows:
        read = PaymentIntentRead.model_validate(row)
        student = students.get(row.student_id)
        read.student_name = student.full_name if student else ""
        read.admission_no = student.admission_no if student else ""
        read.receipt_no = await _receipt_no(db, row.fee_payment_id)
        items.append(read)
    return Page[PaymentIntentRead](items=items, total=total, page=params.page, size=params.size)


# --- Checkout ----------------------------------------------------------------------------------


async def start_checkout(
    db: AsyncSession, current: CurrentUser, data: CheckoutStart
) -> CheckoutRead:
    await fees_portal.check_student(db, current, data.student_id)
    existing = (
        await db.execute(
            select(PaymentIntent).where(
                PaymentIntent.created_by_id == current.id,
                PaymentIntent.idempotency_key == data.idempotency_key,
            )
        )
    ).scalar_one_or_none()
    if existing is not None:
        same = (
            existing.student_id == data.student_id
            and existing.provider == data.provider
            and {line.invoice_line_id for line in existing.lines} == set(data.line_ids)
        )
        if not same:
            raise Conflict(
                "This idempotency key was used for a different payment",
                code="idempotency_conflict",
            )
        if existing.status is IntentStatus.CREATED:
            await _create_provider_checkout(db, current, existing)
        return await checkout_read(db, existing)

    await _require_enabled(db, data.provider)
    lines = await fees_repo.lock_lines_for_student(db, data.student_id, data.line_ids)
    missing = sorted(set(data.line_ids) - {line.id for line in lines})
    if missing:
        raise ValidationFailed(
            "Some lines do not belong to this student's invoices",
            code="unknown_lines",
            details={"line_ids": missing},
        )
    as_of = billing.today()
    posted = billing.posted_fines_by_parent(
        await fees_repo.fine_lines_for(
            db, [line.id for line in lines if line.kind is not LineKind.FINE]
        )
    )
    planned: list[PaymentIntentLine] = []
    for line in lines:
        fine = (
            billing.line_accrued_fine(line, posted.get(line.id, Decimal("0.00")), as_of)
            if data.include_fines
            else Decimal("0.00")
        )
        amount = max(line.balance, Decimal("0.00"))
        if amount > 0 or fine > 0:
            planned.append(
                PaymentIntentLine(invoice_line_id=line.id, amount=amount, fine_amount=fine)
            )
    total = sum((p.amount + p.fine_amount for p in planned), Decimal("0.00"))
    if total <= 0:
        raise ValidationFailed("Nothing is due on the selected lines", code="nothing_due")
    intent = PaymentIntent(
        public_ref=f"pi-{secrets.token_hex(12)}",
        student_id=data.student_id,
        created_by_id=current.id,
        idempotency_key=data.idempotency_key,
        provider=data.provider,
        amount=total,
        currency=await collection.school_currency(db),
        status=IntentStatus.CREATED,
        expires_at=utcnow() + INTENT_TTL,
        lines=planned,
    )
    try:
        async with db.begin_nested():
            db.add(intent)
            await db.flush()
    except IntegrityError as exc:  # same key submitted concurrently
        raise Conflict("Duplicate checkout request", code="idempotency_conflict") from exc
    await audit.record(
        db,
        current,
        "create",
        "payment_intent",
        intent.id,
        {"provider": intent.provider, "amount": intent.amount, "student_id": intent.student_id},
    )
    # Persist the intent before calling out, so a crash never loses the reference.
    await db.commit()
    await _create_provider_checkout(db, current, intent)
    return await checkout_read(db, intent)


async def _create_provider_checkout(
    db: AsyncSession, current: CurrentUser, intent: PaymentIntent
) -> None:
    settings = get_settings()
    frontend = settings.frontend_url.rstrip("/")
    student = await fees_repo.get_student(db, intent.student_id)
    order = CheckoutOrder(
        reference=intent.public_ref,
        amount=intent.amount,
        currency=intent.currency,
        description=f"School fees - {student.full_name if student else intent.student_id}",
        success_url=(
            f"{frontend}/portal/fees/payment-return?ref={intent.public_ref}"
            f"&provider={intent.provider.value}"
        ),
        cancel_url=f"{frontend}/portal/fees?cancelled={intent.public_ref}",
        customer_email=current.user.email,
        customer_name=student.full_name if student else None,
        metadata={"student_id": str(intent.student_id)},
    )
    try:
        provider = providers.build_provider(intent.provider.value)
        session = await provider.create_checkout(order)
    except ProviderNotConfigured as exc:
        raise ServiceUnavailable(
            "This payment method is not configured", code="gateway_unavailable"
        ) from exc
    except PaymentError as exc:
        logger.warning("checkout_create_failed", provider=intent.provider, error=str(exc))
        raise ServiceUnavailable(
            "The payment provider is unavailable, try again", code="gateway_error"
        ) from exc
    intent.provider_order_id = session.provider_order_id
    intent.redirect_url = session.redirect_url
    intent.client_params = dict(session.client_params)
    intent.status = IntentStatus.PENDING
    await db.commit()


async def _intent_for_portal(
    db: AsyncSession, current: CurrentUser, public_ref: str, *, lock: bool = False
) -> PaymentIntent:
    stmt = select(PaymentIntent).where(PaymentIntent.public_ref == public_ref)
    if lock:
        stmt = stmt.with_for_update().execution_options(populate_existing=True)
    intent = (await db.execute(stmt)).scalar_one_or_none()
    if intent is None or intent.student_id not in await accessible_student_ids(db, current):
        raise NotFound("Payment not found")
    return intent


async def get_checkout(db: AsyncSession, current: CurrentUser, public_ref: str) -> CheckoutRead:
    await fees_portal.ensure_fees_enabled(db, current)
    return await checkout_read(db, await _intent_for_portal(db, current, public_ref))


async def verify_checkout(
    db: AsyncSession, current: CurrentUser, public_ref: str, data: CheckoutVerify
) -> CheckoutRead:
    await fees_portal.ensure_fees_enabled(db, current)
    intent = await _intent_for_portal(db, current, public_ref)
    if intent.status is IntentStatus.SUCCEEDED:
        return await checkout_read(db, intent)
    payload: dict[str, Any] = data.model_dump(exclude_none=True)
    if intent.provider is GatewayProvider.PAYPAL:
        order_id = payload.get("order_id") or payload.get("token")
        if order_id != intent.provider_order_id:
            raise VerificationFailed("The PayPal order does not belong to this payment")
    try:
        provider = providers.build_provider(intent.provider.value)
        verified = await provider.verify_callback(payload, {})
    except PaymentVerificationError as exc:
        raise VerificationFailed(str(exc)) from exc
    except ProviderNotConfigured as exc:
        raise ServiceUnavailable(
            "Payment method not configured", code="gateway_unavailable"
        ) from exc
    except PaymentProviderError as exc:
        raise ServiceUnavailable(
            "The payment provider is unavailable", code="gateway_error"
        ) from exc
    intent = await complete(db, intent.id, verified, actor=current)
    return await checkout_read(db, intent)


# --- Completion (shared by callback, webhook and reconciliation) -------------------------------


def _check_match(intent: PaymentIntent, verified: VerifiedPayment) -> str | None:
    """Return a failure reason, or None if the verified payment belongs to the intent."""
    if verified.provider != intent.provider.value:
        return "provider_mismatch"
    ref_ok = verified.reference == intent.public_ref if verified.reference else None
    order_ok = (
        verified.provider_order_id == intent.provider_order_id
        if verified.provider_order_id and intent.provider_order_id
        else None
    )
    if ref_ok is False or order_ok is False or (ref_ok is None and order_ok is None):
        return "reference_mismatch"
    if verified.currency.upper() != intent.currency.upper():
        return "currency_mismatch"
    if verified.amount.quantize(Decimal("0.01")) != intent.amount:
        return "amount_mismatch"
    return None


async def complete(
    db: AsyncSession,
    intent_id: int,
    verified: VerifiedPayment,
    *,
    actor: CurrentUser | None,
    raise_on_mismatch: bool = True,
) -> PaymentIntent:
    """Record a verified payment for an intent exactly once. Commits."""
    stmt = (
        select(PaymentIntent)
        .where(PaymentIntent.id == intent_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    intent = (await db.execute(stmt)).scalar_one()
    if intent.fee_payment_id is not None:
        return intent
    if verified.status is ProviderStatus.FAILED:
        intent.status = IntentStatus.FAILED
        intent.failure_reason = "declined_by_provider"
        await db.commit()
        return intent
    if verified.status is not ProviderStatus.SUCCEEDED:
        intent.provider_payment_id = intent.provider_payment_id or verified.provider_payment_id
        await db.commit()
        return intent
    reason = _check_match(intent, verified)
    if reason is not None:
        intent.failure_reason = reason
        await audit.record(
            db,
            actor,
            "verification_failed",
            "payment_intent",
            intent.id,
            {
                "reason": reason,
                "provider_payment_id": verified.provider_payment_id,
                "amount": verified.amount,
                "currency": verified.currency,
            },
        )
        await db.commit()
        logger.warning("payment_verification_mismatch", intent_id=intent.id, reason=reason)
        if raise_on_mismatch:
            raise VerificationFailed(
                "The payment does not match this checkout", details={"reason": reason}
            )
        return intent
    existing = await fees_repo.payment_by_provider(
        db, intent.provider.value, verified.provider_payment_id
    )
    if existing is None:
        try:
            async with db.begin_nested():
                existing = await collection.record_payment(
                    db,
                    actor=actor,
                    student_id=intent.student_id,
                    allocations=[
                        AllocationInput(
                            line_id=line.invoice_line_id,
                            amount=line.amount,
                            fine_amount=line.fine_amount,
                        )
                        for line in intent.lines
                        if line.amount > 0 or line.fine_amount > 0
                    ],
                    method=PaymentMethod.ONLINE,
                    source=PaymentSource.ONLINE,
                    paid_at=utcnow(),
                    collected_by_id=None,
                    reference=intent.public_ref,
                    note=f"Online payment via {intent.provider.value}",
                    amount=verified.amount.quantize(Decimal("0.01")),
                    provider=intent.provider.value,
                    provider_payment_id=verified.provider_payment_id,
                    strict=False,
                )
        except IntegrityError:
            existing = await fees_repo.payment_by_provider(
                db, intent.provider.value, verified.provider_payment_id
            )
            if existing is None:  # pragma: no cover - some other constraint
                raise
    intent.fee_payment_id = existing.id
    intent.provider_payment_id = verified.provider_payment_id
    intent.status = IntentStatus.SUCCEEDED
    intent.failure_reason = None
    intent.verified_at = utcnow()
    await audit.record(
        db,
        actor,
        "complete",
        "payment_intent",
        intent.id,
        {"fee_payment_id": existing.id, "receipt_no": existing.receipt_no},
    )
    await db.commit()
    # Idempotent per payment (dedupe key), so replays and re-checks do not notify twice.
    await fee_notifications.notify_payment_received(
        db, existing.id, actor_id=actor.id if actor else None
    )
    return intent


# --- Webhooks ----------------------------------------------------------------------------------


async def _find_intent(db: AsyncSession, provider: str, verified: VerifiedPayment) -> int | None:
    if verified.reference:
        found = await db.scalar(
            select(PaymentIntent.id).where(
                PaymentIntent.public_ref == verified.reference, PaymentIntent.provider == provider
            )
        )
        if found:
            return int(found)
    if verified.provider_order_id:
        found = await db.scalar(
            select(PaymentIntent.id).where(
                PaymentIntent.provider_order_id == verified.provider_order_id,
                PaymentIntent.provider == provider,
            )
        )
        if found:
            return int(found)
    return None


async def handle_webhook(
    db: AsyncSession, provider_name: str, body: bytes, headers: Mapping[str, str]
) -> str:
    if provider_name not in PROVIDERS:
        raise NotFound("Unknown payment provider")
    try:
        provider = providers.build_provider(provider_name)
        event = await provider.parse_webhook(body, headers)
    except ProviderNotConfigured as exc:
        raise ServiceUnavailable("Gateway not configured", code="gateway_unavailable") from exc
    except PaymentVerificationError as exc:
        logger.warning("webhook_rejected", provider=provider_name, error=str(exc))
        raise BadRequest("Invalid webhook signature", code="invalid_signature") from exc
    except (ValueError, UnicodeDecodeError) as exc:
        raise BadRequest("Malformed webhook body", code="invalid_payload") from exc

    event_id = event.event_id or f"noid-{secrets.token_hex(8)}"
    inserted = await db.execute(
        pg_insert(PaymentWebhookEvent)
        .values(provider=provider_name, event_id=event_id[:150], event_type=event.event_type[:100])
        .on_conflict_do_nothing(index_elements=["provider", "event_id"])
        .returning(PaymentWebhookEvent.id)
    )
    event_row_id = inserted.scalar_one_or_none()
    if event_row_id is None:
        await db.commit()
        return "duplicate"
    outcome = "ignored"
    intent_id: int | None = None
    if event.payment is not None:
        intent_id = await _find_intent(db, provider_name, event.payment)
        if intent_id is None:
            outcome = "unknown_intent"
        else:
            # Never trust the event body alone: re-fetch from the provider API.
            try:
                fetched = await provider.fetch_payment(event.payment.provider_payment_id)
            except PaymentVerificationError:
                fetched = None
            if fetched is None:
                outcome = "not_found_at_provider"
            else:
                intent = await complete(db, intent_id, fetched, actor=None, raise_on_mismatch=False)
                outcome = (
                    "recorded"
                    if intent.status is IntentStatus.SUCCEEDED
                    else (intent.failure_reason or intent.status.value)
                )
    row = await db.get(PaymentWebhookEvent, event_row_id)
    if row is not None:
        row.outcome = outcome[:50]
        row.payment_intent_id = intent_id
    await db.commit()
    return outcome


# --- Reconciliation ----------------------------------------------------------------------------


async def recheck_intent(db: AsyncSession, intent: PaymentIntent) -> IntentStatus:
    intent.last_checked_at = utcnow()
    intent.check_count += 1
    await db.commit()
    provider = providers.build_provider(intent.provider.value)
    verified: VerifiedPayment | None = None
    try:
        if intent.provider is GatewayProvider.STRIPE and intent.provider_order_id:
            verified = await provider.verify_callback({"session_id": intent.provider_order_id}, {})
        elif intent.provider is GatewayProvider.PAYPAL and intent.provider_order_id:
            verified = await provider.verify_callback({"order_id": intent.provider_order_id}, {})
        elif intent.provider_payment_id:
            verified = await provider.fetch_payment(intent.provider_payment_id)
    except PaymentVerificationError:
        verified = None  # not paid / not approved yet
    if verified is not None:
        intent = await complete(db, intent.id, verified, actor=None, raise_on_mismatch=False)
    return intent.status


async def reconcile_pending(db: AsyncSession) -> ReconcileResult:
    now = utcnow()
    rows = (
        (
            await db.execute(
                select(PaymentIntent)
                .where(
                    PaymentIntent.status == IntentStatus.PENDING,
                    PaymentIntent.created_at < now - RECHECK_AFTER,
                    PaymentIntent.check_count < MAX_CHECKS,
                )
                .order_by(PaymentIntent.id)
                .limit(200)
            )
        )
        .scalars()
        .all()
    )
    result = ReconcileResult(checked=0, succeeded=0, failed=0, expired=0)
    for intent in rows:
        result.checked += 1
        try:
            status = await recheck_intent(db, intent)
        except (PaymentError, ServiceUnavailable) as exc:
            logger.warning("reconcile_failed", intent_id=intent.id, error=str(exc))
            await db.rollback()
            continue
        if status is IntentStatus.SUCCEEDED:
            result.succeeded += 1
        elif status is IntentStatus.FAILED:
            result.failed += 1
        elif intent.expires_at < now:
            intent.status = IntentStatus.EXPIRED
            await db.commit()
            result.expired += 1
    return result


async def reconcile_one(db: AsyncSession, actor: CurrentUser, intent_id: int) -> PaymentIntentRead:
    intent = await db.get(PaymentIntent, intent_id)
    if intent is None:
        raise NotFound("Payment intent not found")
    if intent.status is not IntentStatus.PENDING:
        raise Conflict("Only pending payments can be re-checked", code="not_pending")
    try:
        await recheck_intent(db, intent)
    except ProviderNotConfigured as exc:
        raise ServiceUnavailable("Gateway not configured", code="gateway_unavailable") from exc
    except PaymentProviderError as exc:
        raise ServiceUnavailable(
            "The payment provider is unavailable", code="gateway_error"
        ) from exc
    await audit.record(db, actor, "recheck", "payment_intent", intent_id, None)
    await db.commit()
    page = await list_intents(db, PageParams(page=1, size=1, q=intent.public_ref), None, None, None)
    return page.items[0]


async def ensure_gateway_rows(db: AsyncSession) -> int:
    """One ``payment_gateway_settings`` row per provider, **disabled** (enabling still
    requires credentials). Idempotent; no commit. Returns the number created."""
    existing = await _gateway_rows(db)
    created = 0
    for order, provider in enumerate(GatewayProvider):
        if provider in existing:
            continue
        db.add(
            PaymentGatewaySetting(
                provider=provider,
                is_enabled=False,
                display_name=_DEFAULT_NAMES.get(provider),
                sort_order=order,
            )
        )
        created += 1
    if created:
        await db.flush()
    return created
