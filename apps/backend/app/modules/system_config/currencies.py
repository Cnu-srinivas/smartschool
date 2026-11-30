"""Currencies (legacy ``currencies`` + ``sch_settings.currency``).

- The **base currency** is always the school's ``school_settings.currency_code`` (changed in
  General Settings, not here). Every amount in the system is stored in it; its exchange rate
  is fixed at 1 and it cannot be deactivated.
- Other currencies only exist for *display*: ``exchange_rate`` = units of the currency per
  one unit of the base currency, and :func:`convert_from_base` turns a stored amount into a
  display amount. Nothing is ever stored in a converted currency.
- The list is seeded once (ISO 4217 subset, idempotent) and only edited afterwards: the
  catalog has no add/delete action for ``currency``.
"""

from __future__ import annotations

from decimal import ROUND_HALF_UP, Decimal
from typing import Any

from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import audit
from app.core.deps import CurrentUser, get_school_settings_row
from app.core.errors import NotFound, ValidationFailed
from app.core.pagination import Page, PageParams, apply_sort, paginate
from app.modules.settings.models import CurrencyPosition
from app.modules.system_config import repository as repo
from app.modules.system_config.models import SystemConfigCurrency
from app.modules.system_config.schemas import (
    ActiveSystemCurrencies,
    SystemCurrencyRead,
    SystemCurrencyUpdate,
)

ONE = Decimal("1")
B, A = CurrencyPosition.BEFORE, CurrencyPosition.AFTER

# code: (name, symbol, decimal places, symbol position)
SEED_CURRENCIES: dict[str, tuple[str, str, int, CurrencyPosition]] = {
    "USD": ("US Dollar", "$", 2, B),
    "EUR": ("Euro", "€", 2, B),
    "GBP": ("Pound Sterling", "£", 2, B),
    "INR": ("Indian Rupee", "₹", 2, B),
    "PKR": ("Pakistani Rupee", "Rs", 2, B),
    "BDT": ("Bangladeshi Taka", "৳", 2, B),
    "NPR": ("Nepalese Rupee", "Rs", 2, B),
    "LKR": ("Sri Lankan Rupee", "Rs", 2, B),
    "AED": ("UAE Dirham", "AED", 2, B),
    "SAR": ("Saudi Riyal", "SAR", 2, B),
    "QAR": ("Qatari Riyal", "QAR", 2, B),
    "KWD": ("Kuwaiti Dinar", "KD", 3, B),
    "BHD": ("Bahraini Dinar", "BD", 3, B),
    "OMR": ("Omani Rial", "OMR", 3, B),
    "JOD": ("Jordanian Dinar", "JD", 3, B),
    "EGP": ("Egyptian Pound", "E£", 2, B),
    "NGN": ("Nigerian Naira", "₦", 2, B),
    "GHS": ("Ghana Cedi", "GH₵", 2, B),
    "KES": ("Kenyan Shilling", "KSh", 2, B),
    "UGX": ("Ugandan Shilling", "USh", 0, B),
    "TZS": ("Tanzanian Shilling", "TSh", 2, B),
    "ZAR": ("South African Rand", "R", 2, B),
    "MAD": ("Moroccan Dirham", "MAD", 2, A),
    "TRY": ("Turkish Lira", "₺", 2, B),
    "CNY": ("Chinese Yuan", "¥", 2, B),
    "JPY": ("Japanese Yen", "¥", 0, B),
    "KRW": ("South Korean Won", "₩", 0, B),
    "SGD": ("Singapore Dollar", "S$", 2, B),
    "MYR": ("Malaysian Ringgit", "RM", 2, B),
    "IDR": ("Indonesian Rupiah", "Rp", 2, B),
    "PHP": ("Philippine Peso", "₱", 2, B),
    "THB": ("Thai Baht", "฿", 2, B),
    "VND": ("Vietnamese Dong", "₫", 0, A),
    "AUD": ("Australian Dollar", "A$", 2, B),
    "NZD": ("New Zealand Dollar", "NZ$", 2, B),
    "CAD": ("Canadian Dollar", "C$", 2, B),
    "MXN": ("Mexican Peso", "MX$", 2, B),
    "BRL": ("Brazilian Real", "R$", 2, B),
    "CHF": ("Swiss Franc", "CHF", 2, B),
    "SEK": ("Swedish Krona", "kr", 2, A),
    "NOK": ("Norwegian Krone", "kr", 2, A),
    "DKK": ("Danish Krone", "kr", 2, A),
    "PLN": ("Polish Zloty", "zł", 2, A),
    "RUB": ("Russian Ruble", "₽", 2, A),
}

SORTABLE = {
    "code": SystemConfigCurrency.code,
    "name": SystemConfigCurrency.name,
    "is_active": SystemConfigCurrency.is_active,
    "exchange_rate": SystemConfigCurrency.exchange_rate,
}


def convert_from_base(amount: Decimal, exchange_rate: Decimal, decimal_places: int) -> Decimal:
    """A base-currency amount in another currency, rounded half-up to its decimals."""
    quantum = Decimal(1).scaleb(-decimal_places)
    return (amount * exchange_rate).quantize(quantum, rounding=ROUND_HALF_UP)


async def base_currency_code(db: AsyncSession) -> str:
    row = await get_school_settings_row(db)
    return (row.currency_code if row else "USD").upper()


async def ensure_seeded(db: AsyncSession) -> str:
    """Insert the seed list and the school's base currency (idempotent). Returns the base."""
    base = await base_currency_code(db)
    existing = await repo.currency_codes(db)
    rows: list[dict[str, Any]] = []
    for code, (name, symbol, places, position) in SEED_CURRENCIES.items():
        if code not in existing:
            rows.append(
                {
                    "code": code,
                    "name": name,
                    "symbol": symbol,
                    "decimal_places": places,
                    "symbol_position": position,
                    "exchange_rate": ONE,
                    "is_active": code == base,
                }
            )
    if base not in existing and base not in SEED_CURRENCIES:
        school = await get_school_settings_row(db)
        rows.append(
            {
                "code": base,
                "name": base,
                "symbol": school.currency_symbol if school else base,
                "decimal_places": 2,
                "symbol_position": school.currency_position if school else B,
                "exchange_rate": ONE,
                "is_active": True,
            }
        )
    if rows:
        await db.execute(
            insert(SystemConfigCurrency)
            .values(rows)
            .on_conflict_do_nothing(index_elements=["code"])
        )
    base_row = await repo.get_currency_by_code(db, base)
    if base_row is not None and (not base_row.is_active or base_row.exchange_rate != ONE):
        base_row.is_active, base_row.exchange_rate = True, ONE
    await db.flush()
    return base


def _read(row: SystemConfigCurrency, base: str) -> SystemCurrencyRead:
    read = SystemCurrencyRead.model_validate(row)
    read.is_base = row.code == base
    return read


async def list_currencies(
    db: AsyncSession, params: PageParams, *, is_active: bool | None
) -> Page[SystemCurrencyRead]:
    base = await ensure_seeded(db)
    await db.commit()
    stmt = apply_sort(
        repo.currencies_stmt(params.search, is_active),
        params.sort,
        SORTABLE,
        [SystemConfigCurrency.code],
    )
    rows, total = await paginate(db, stmt, params)
    return Page[SystemCurrencyRead](
        items=[_read(r, base) for r in rows], total=total, page=params.page, size=params.size
    )


async def get_currency(db: AsyncSession, currency_id: int) -> SystemCurrencyRead:
    base = await base_currency_code(db)
    row = await repo.get_currency(db, currency_id)
    if row is None:
        raise NotFound("Currency not found")
    return _read(row, base)


UPDATABLE = ("name", "symbol", "decimal_places", "symbol_position", "exchange_rate", "is_active")


async def update_currency(
    db: AsyncSession, actor: CurrentUser, currency_id: int, data: SystemCurrencyUpdate
) -> SystemCurrencyRead:
    base = await ensure_seeded(db)
    row = await repo.get_currency(db, currency_id)
    if row is None:
        raise NotFound("Currency not found")
    changes = data.model_dump(exclude_unset=True)
    for field in ("name", "symbol", "decimal_places", "symbol_position", "exchange_rate"):
        if field in changes and changes[field] is None:
            raise ValidationFailed(f"{field} cannot be empty", details={"field": field})
    if row.code == base:
        if "exchange_rate" in changes and changes["exchange_rate"] != ONE:
            raise ValidationFailed(
                "The base currency's exchange rate is always 1",
                code="base_currency_rate",
                details={"field": "exchange_rate"},
            )
        if changes.get("is_active") is False:
            raise ValidationFailed(
                "The base currency cannot be deactivated (change it in General Settings)",
                code="base_currency_inactive",
                details={"field": "is_active"},
            )
    before = audit.snapshot(row, UPDATABLE)
    for field, value in changes.items():
        setattr(row, field, value)
    await audit.record(
        db, actor, "update", "currency", row.id, audit.diff(before, audit.snapshot(row, UPDATABLE))
    )
    await db.commit()
    return _read(row, base)


async def active_currencies(db: AsyncSession) -> ActiveSystemCurrencies:
    """The base currency plus every active display currency (for a currency switcher)."""
    base = await ensure_seeded(db)
    await db.commit()
    rows = await repo.active_currencies(db)
    items = [_read(r, base) for r in rows]
    base_read = next(item for item in items if item.is_base)
    return ActiveSystemCurrencies(base=base_read, items=items)


async def convert_amount(db: AsyncSession, amount: Decimal, code: str) -> Decimal:
    """Public helper: a stored (base) amount expressed in ``code`` (active currencies only)."""
    base = await base_currency_code(db)
    if code.upper() == base:
        return amount
    row = await repo.get_currency_by_code(db, code)
    if row is None or not row.is_active:
        raise NotFound("Currency not found or inactive")
    return convert_from_base(amount, row.exchange_rate, row.decimal_places)
