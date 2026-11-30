"""Online payments API: gateway settings, portal checkout, public webhooks, admin monitoring."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Query, Request

from app.core.deps import (
    CurrentUser,
    DbSession,
    require_any_permission,
    require_permission,
    require_portal_user,
)
from app.core.errors import BadRequest
from app.core.pagination import Page, PageParams, page_params
from app.modules.fees import portal as fees_portal
from app.modules.payments import service
from app.modules.payments.models import GatewayProvider, IntentStatus
from app.modules.payments.schemas import (
    CheckoutRead,
    CheckoutStart,
    CheckoutVerify,
    GatewayRead,
    GatewayUpdate,
    PaymentIntentRead,
    PortalGateway,
    WebhookAck,
)

router = APIRouter()
admin = APIRouter(prefix="/payments", tags=["payments"])
portal = APIRouter(prefix="/portal/fees", tags=["portal"])
Params = Annotated[PageParams, Depends(page_params)]

CanViewMethods = Annotated[CurrentUser, Depends(require_permission("payment_method", "view"))]
CanEditMethods = Annotated[CurrentUser, Depends(require_permission("payment_method", "edit"))]
CanViewOnline = Annotated[
    CurrentUser,
    Depends(
        require_any_permission("search_fees_payment:view", "online_fees_collection_report:view")
    ),
]
CanCollect = Annotated[CurrentUser, Depends(require_permission("collect_fees", "add"))]
PortalUser = Annotated[CurrentUser, Depends(require_portal_user())]
MAX_WEBHOOK_BYTES = 256 * 1024


@admin.get("/gateways", response_model=list[GatewayRead], summary="Payment gateways")
async def list_gateways(db: DbSession, _: CanViewMethods) -> list[GatewayRead]:
    return await service.list_gateways(db)


@admin.patch("/gateways/{provider}", response_model=GatewayRead, summary="Enable/disable a gateway")
async def update_gateway(
    db: DbSession, actor: CanEditMethods, provider: GatewayProvider, body: GatewayUpdate
) -> GatewayRead:
    return await service.update_gateway(db, actor, provider, body)


@admin.get("/intents", response_model=Page[PaymentIntentRead], summary="Online payment attempts")
async def list_intents(
    db: DbSession,
    _: CanViewOnline,
    params: Params,
    intent_status: Annotated[IntentStatus | None, Query(alias="status")] = None,
    provider: GatewayProvider | None = None,
    student_id: int | None = None,
) -> Page[PaymentIntentRead]:
    return await service.list_intents(db, params, intent_status, provider, student_id)


@admin.post(
    "/intents/{intent_id}/recheck",
    response_model=PaymentIntentRead,
    summary="Re-check a pending online payment with the provider",
)
async def recheck_intent(db: DbSession, actor: CanCollect, intent_id: int) -> PaymentIntentRead:
    return await service.reconcile_one(db, actor, intent_id)


@admin.post(
    "/webhooks/{provider}",
    response_model=WebhookAck,
    summary="Provider webhook (public; signature required)",
)
async def webhook(db: DbSession, provider: str, request: Request) -> WebhookAck:
    body = await request.body()
    if len(body) > MAX_WEBHOOK_BYTES:
        raise BadRequest("Payload too large", code="payload_too_large")
    outcome = await service.handle_webhook(db, provider, body, dict(request.headers))
    return WebhookAck(status=outcome)


@portal.get("/gateways", response_model=list[PortalGateway], summary="Available online methods")
async def portal_gateways(db: DbSession, current: PortalUser) -> list[PortalGateway]:
    await fees_portal.ensure_fees_enabled(db, current)
    return await service.enabled_gateways(db)


@portal.post(
    "/checkout",
    response_model=CheckoutRead,
    status_code=201,
    summary="Start an online payment for chosen lines (amount computed by the server)",
)
async def start_checkout(db: DbSession, current: PortalUser, body: CheckoutStart) -> CheckoutRead:
    return await service.start_checkout(db, current, body)


@portal.get("/checkout/{public_ref}", response_model=CheckoutRead, summary="Checkout status")
async def get_checkout(db: DbSession, current: PortalUser, public_ref: str) -> CheckoutRead:
    return await service.get_checkout(db, current, public_ref)


@portal.post(
    "/checkout/{public_ref}/verify",
    response_model=CheckoutRead,
    summary="Verify the provider's return parameters server-side and record the payment",
)
async def verify_checkout(
    db: DbSession, current: PortalUser, public_ref: str, body: CheckoutVerify
) -> CheckoutRead:
    return await service.verify_checkout(db, current, public_ref, body)


router.include_router(admin)
router.include_router(portal)
