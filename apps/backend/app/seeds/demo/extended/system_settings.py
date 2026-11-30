"""System settings: dev e-mail settings (disabled = the console/Mailpit env config stays in
force, no secret stored), print header/footer templates, languages (English default, Arabic
and Hindi enabled with a few overrides) and currencies (base + 2 with rates).
File-type rules are left at their defaults; SMS settings are not touched."""

from __future__ import annotations

from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.languages import service as languages
from app.modules.languages.models import LanguageLocale
from app.modules.languages.schemas import LanguageCreate, LanguageUpdate, TranslationOverrideUpsert
from app.modules.system_config import currencies, messaging, print_templates
from app.modules.system_config.models import PrintKind, SmtpSecurity, SystemConfigCurrency
from app.modules.system_config.schemas import (
    EmailSettingsUpdate,
    PrintHeaderFooterUpdate,
    SystemCurrencyUpdate,
)
from app.seeds.demo.context import DemoContext
from app.seeds.demo.extended._common import admin_actor

# Units of each currency per 1 US dollar (demo rates).
PER_USD = {
    "USD": Decimal("1"),
    "INR": Decimal("83.20"),
    "EUR": Decimal("0.92"),
    "GBP": Decimal("0.79"),
    "AED": Decimal("3.6725"),
}
OVERRIDES = {
    "ar": [
        ("common", "app_name", "المدرسة الذكية"),
        ("nav", "groups.library", "المكتبة"),
        ("nav", "groups.transport", "النقل"),
    ],
    "hi": [
        ("common", "app_name", "स्मार्ट स्कूल"),
        ("nav", "groups.library", "पुस्तकालय"),
        ("nav", "groups.transport", "परिवहन"),
        ("nav", "groups.homework", "गृहकार्य"),
    ],
}
HEADER = (
    "<div style='text-align:center'><h2>Green Valley Public School</h2>"
    "<p>12 Lake View Road, Greenfield, Karnataka 560010 · +91 80 4000 1234</p></div>"
)


async def seed_system_settings(db: AsyncSession, ctx: DemoContext) -> dict[str, int]:
    actor = await admin_actor(db, ctx)
    counts: dict[str, int] = {}

    await messaging.update_email_settings(
        db,
        actor,
        EmailSettingsUpdate(
            enabled=False,  # disabled: the env (console / Mailpit) configuration is used
            host="localhost",
            port=1025,
            security=SmtpSecurity.NONE,
            username="",
            password=None,
            from_name="Green Valley Public School",
            from_address="no-reply@greenvalley.example",
        ),
    )
    counts["email_settings"] = 1

    templates = 0
    for kind, footer in (
        (
            PrintKind.FEE_RECEIPT,
            "This is a computer-generated receipt. Fees once paid are not refundable.",
        ),
        (PrintKind.PAYSLIP, "Confidential - for the employee only."),
        (
            PrintKind.MARKSHEET,
            "Result subject to verification. Contact the office for corrections.",
        ),
        (PrintKind.GENERAL, "Green Valley Public School · www.greenvalley.example"),
    ):
        await print_templates.update_template(
            db,
            actor,
            kind.value,
            PrintHeaderFooterUpdate(header_html=HEADER, footer_html=f"<p>{footer}</p>"),
        )
        templates += 1
    counts["print_templates"] = templates

    # --- Languages ------------------------------------------------------------------------------
    await languages.ensure_seeded(db)
    await db.commit()
    rows = {r.code: r for r in (await db.scalars(select(LanguageLocale))).all()}
    if "hi" not in rows:
        read = await languages.create_language(
            db, actor, LanguageCreate(code="hi", name="Hindi", native_name="हिन्दी", is_enabled=True)
        )
        rows["hi"] = await db.get(LanguageLocale, read.id)  # type: ignore[assignment]
    if "ar" in rows and not rows["ar"].is_enabled:
        await languages.update_language(db, actor, rows["ar"].id, LanguageUpdate(is_enabled=True))
    overrides = 0
    for code, items in OVERRIDES.items():
        row = rows.get(code)
        if row is None:
            continue
        for namespace, key, value in items:
            await languages.upsert_override(
                db,
                actor,
                row.id,
                TranslationOverrideUpsert(namespace=namespace, key=key, value=value),
            )
            overrides += 1
    counts["languages_enabled"] = sum(1 for c in ("en", "ar", "hi") if c in rows)
    counts["translation_overrides"] = overrides

    # --- Currencies: base + two others with rates ---------------------------------------------
    base = await currencies.ensure_seeded(db)
    await db.commit()
    others = [c for c in ("USD", "EUR", "GBP", "INR") if c != base][:2]
    activated = 0
    base_per_usd = PER_USD.get(base)
    for code in others:
        row = await db.scalar(select(SystemConfigCurrency).where(SystemConfigCurrency.code == code))
        if row is None or base_per_usd is None:
            continue
        rate = (PER_USD[code] / base_per_usd).quantize(Decimal("0.000001"))
        await currencies.update_currency(
            db, actor, row.id, SystemCurrencyUpdate(exchange_rate=rate, is_active=True)
        )
        activated += 1
    counts["currencies_active"] = 1 + activated
    await db.commit()
    return counts
