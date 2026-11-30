"""System settings endpoints: email/SMS delivery, print header/footer, currencies, file types."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, File, Query, UploadFile

from app.core.deps import CurrentUser, CurrentUserDep, DbSession, require_permission
from app.core.errors import PermissionDenied
from app.core.pagination import Page, PageParams, page_params
from app.core.storage import Storage, get_storage
from app.modules.system_config import currencies, messaging, print_templates, upload_rules
from app.modules.system_config.schemas import (
    ActiveSystemCurrencies,
    EffectiveUploadRules,
    EmailSettingsRead,
    EmailSettingsUpdate,
    EmailTestRequest,
    MessagingTestResult,
    PrintHeaderFooterRead,
    PrintHeaderFooterUpdate,
    SmsSettingsRead,
    SmsSettingsUpdate,
    SmsTestRequest,
    SystemCurrencyRead,
    SystemCurrencyUpdate,
    UploadRuleRead,
    UploadRuleUpdate,
)

router = APIRouter(tags=["system-settings"])
Params = Annotated[PageParams, Depends(page_params)]
StorageDep = Annotated[Storage, Depends(get_storage)]

EmailView = Annotated[CurrentUser, Depends(require_permission("email_setting", "view"))]
EmailEdit = Annotated[CurrentUser, Depends(require_permission("email_setting", "edit"))]
SmsView = Annotated[CurrentUser, Depends(require_permission("sms_setting", "view"))]
SmsEdit = Annotated[CurrentUser, Depends(require_permission("sms_setting", "edit"))]
PrintView = Annotated[CurrentUser, Depends(require_permission("print_header_footer", "view"))]
PrintEdit = Annotated[CurrentUser, Depends(require_permission("print_header_footer", "edit"))]
CurrencyView = Annotated[CurrentUser, Depends(require_permission("currency", "view"))]
CurrencyEdit = Annotated[CurrentUser, Depends(require_permission("currency", "edit"))]
FileView = Annotated[CurrentUser, Depends(require_permission("file", "view"))]
FileAdd = Annotated[CurrentUser, Depends(require_permission("file", "add"))]
FileDelete = Annotated[CurrentUser, Depends(require_permission("file", "delete"))]


async def _currency_switcher_user(current: CurrentUserDep) -> CurrentUser:
    """Portal users, or staff allowed to switch (``currency_switcher``) or manage currencies."""
    if current.is_portal_user or current.has("currency_switcher", "view"):
        return current
    if current.has("currency", "view"):
        return current
    raise PermissionDenied(details={"required_any": ["currency_switcher:view", "currency:view"]})


SwitcherUser = Annotated[CurrentUser, Depends(_currency_switcher_user)]


# --- Email -------------------------------------------------------------------------------------


@router.get("/email-settings", response_model=EmailSettingsRead, summary="Email (SMTP) settings")
async def get_email_settings(db: DbSession, _: EmailView) -> EmailSettingsRead:
    return await messaging.read_email_settings(db)


@router.put(
    "/email-settings",
    response_model=EmailSettingsRead,
    summary="Save the SMTP account (password is write-only)",
)
async def put_email_settings(
    db: DbSession, actor: EmailEdit, body: EmailSettingsUpdate
) -> EmailSettingsRead:
    return await messaging.update_email_settings(db, actor, body)


@router.post(
    "/email-settings/test",
    response_model=MessagingTestResult,
    summary="Send a test email through the active account",
)
async def test_email_settings(
    db: DbSession, actor: EmailEdit, body: EmailTestRequest
) -> MessagingTestResult:
    return await messaging.send_test_email(db, actor, body)


# --- SMS ---------------------------------------------------------------------------------------


@router.get("/sms-settings", response_model=SmsSettingsRead, summary="SMS gateway settings")
async def get_sms_settings(db: DbSession, _: SmsView) -> SmsSettingsRead:
    return await messaging.read_sms_settings(db)


@router.put(
    "/sms-settings",
    response_model=SmsSettingsRead,
    summary="Save the SMS gateway (secret fields are write-only)",
)
async def put_sms_settings(
    db: DbSession, actor: SmsEdit, body: SmsSettingsUpdate
) -> SmsSettingsRead:
    return await messaging.update_sms_settings(db, actor, body)


@router.post(
    "/sms-settings/test",
    response_model=MessagingTestResult,
    summary="Send a test SMS through the active gateway",
)
async def test_sms_settings(
    db: DbSession, actor: SmsEdit, body: SmsTestRequest
) -> MessagingTestResult:
    return await messaging.send_test_sms(db, actor, body)


# --- Print header / footer ---------------------------------------------------------------------


@router.get(
    "/print-templates",
    response_model=list[PrintHeaderFooterRead],
    summary="Print header/footer of every document kind",
)
async def list_print_templates(db: DbSession, _: PrintView) -> list[PrintHeaderFooterRead]:
    return await print_templates.list_templates(db)


@router.get(
    "/print-templates/{kind}",
    response_model=PrintHeaderFooterRead,
    summary="Print header/footer of one document kind",
)
async def get_print_template(db: DbSession, _: PrintView, kind: str) -> PrintHeaderFooterRead:
    return await print_templates.read_template(db, kind)


@router.put(
    "/print-templates/{kind}",
    response_model=PrintHeaderFooterRead,
    summary="Save a print header/footer (HTML is sanitised)",
)
async def put_print_template(
    db: DbSession, actor: PrintEdit, kind: str, body: PrintHeaderFooterUpdate
) -> PrintHeaderFooterRead:
    return await print_templates.update_template(db, actor, kind, body)


@router.post(
    "/print-templates/{kind}/header-image",
    response_model=PrintHeaderFooterRead,
    summary="Upload the header image of a document kind",
)
async def upload_print_header_image(
    db: DbSession,
    storage: StorageDep,
    actor: PrintEdit,
    kind: str,
    file: Annotated[UploadFile, File(description="PNG/JPEG/GIF/WebP image")],
) -> PrintHeaderFooterRead:
    return await print_templates.upload_header_image(db, storage, actor, kind, file)


# --- Currencies --------------------------------------------------------------------------------


@router.get("/currencies", response_model=Page[SystemCurrencyRead], summary="Currencies")
async def list_currencies(
    db: DbSession,
    _: CurrencyView,
    params: Params,
    is_active: Annotated[bool | None, Query()] = None,
) -> Page[SystemCurrencyRead]:
    return await currencies.list_currencies(db, params, is_active=is_active)


@router.get(
    "/currencies/active",
    response_model=ActiveSystemCurrencies,
    summary="Base and active display currencies (currency switcher)",
)
async def active_currencies(db: DbSession, _: SwitcherUser) -> ActiveSystemCurrencies:
    return await currencies.active_currencies(db)


@router.get("/currencies/{currency_id}", response_model=SystemCurrencyRead, summary="A currency")
async def get_currency(db: DbSession, _: CurrencyView, currency_id: int) -> SystemCurrencyRead:
    return await currencies.get_currency(db, currency_id)


@router.patch(
    "/currencies/{currency_id}",
    response_model=SystemCurrencyRead,
    summary="Edit a currency (symbol, decimals, rate, active)",
)
async def patch_currency(
    db: DbSession, actor: CurrencyEdit, currency_id: int, body: SystemCurrencyUpdate
) -> SystemCurrencyRead:
    return await currencies.update_currency(db, actor, currency_id, body)


# --- File types --------------------------------------------------------------------------------


@router.get(
    "/upload-rules",
    response_model=list[UploadRuleRead],
    summary="Allowed file types and sizes per upload category",
)
async def list_upload_rules(db: DbSession, _: FileView) -> list[UploadRuleRead]:
    return await upload_rules.list_rules(db)


@router.get(
    "/upload-rules/effective",
    response_model=EffectiveUploadRules,
    summary="What uploads accept now (any signed-in user; hints for upload fields)",
)
async def effective_upload_rules(db: DbSession, _: CurrentUserDep) -> EffectiveUploadRules:
    return await upload_rules.effective_rules(db)


@router.put(
    "/upload-rules/{category}",
    response_model=UploadRuleRead,
    summary="Narrow the allowed types/size of a category",
)
async def put_upload_rule(
    db: DbSession, actor: FileAdd, category: str, body: UploadRuleUpdate
) -> UploadRuleRead:
    return await upload_rules.update_rule(db, actor, category, body)


@router.delete(
    "/upload-rules/{category}",
    response_model=UploadRuleRead,
    summary="Reset a category to the built-in defaults",
)
async def delete_upload_rule(db: DbSession, actor: FileDelete, category: str) -> UploadRuleRead:
    return await upload_rules.reset_rule(db, actor, category)
