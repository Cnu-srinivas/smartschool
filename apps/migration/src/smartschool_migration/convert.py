"""Value conversions from legacy MySQL values to the rewrite's types.

Legacy quirks handled here: ``'yes'/'no'`` and ``0/1`` flags, ``'0000-00-00'`` dates (pymysql
returns them as strings or ``None``), ``time`` columns returned as ``timedelta``, money in
``float(10,2)`` columns (converted through ``str`` to ``Decimal`` and rounded half-up to cents,
never through binary float arithmetic), and free-text enums.
"""

from __future__ import annotations

import calendar
import re
from datetime import UTC, date, datetime, time, timedelta
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from typing import Any
from zoneinfo import ZoneInfo

CENT = Decimal("0.01")
ZERO = Decimal("0.00")


def money(value: Any) -> Decimal:
    """Legacy amount -> ``Decimal`` with 2 places. ``None``/garbage -> 0.00."""
    if value is None or value == "":
        return ZERO
    if isinstance(value, Decimal):
        dec = value
    else:
        try:
            # str() first: float(10,2) values come back as Python floats (e.g. 0.1 + 0.2).
            dec = Decimal(str(value).strip().replace(",", ""))
        except (InvalidOperation, ValueError):
            return ZERO
    if not dec.is_finite():
        return ZERO
    return dec.quantize(CENT, rounding=ROUND_HALF_UP)


def decimal_or_none(value: Any, places: str = "0.01") -> Decimal | None:
    if value is None or str(value).strip() == "":
        return None
    try:
        dec = Decimal(str(value).strip())
    except (InvalidOperation, ValueError):
        return None
    if not dec.is_finite():
        return None
    return dec.quantize(Decimal(places), rounding=ROUND_HALF_UP)


def text(value: Any, max_len: int | None = None) -> str | None:
    """Trimmed string or ``None`` for empty. Truncated to ``max_len``."""
    if value is None:
        return None
    if isinstance(value, bytes):
        value = value.decode("utf-8", "replace")
    s = str(value).strip()
    if not s:
        return None
    return s[:max_len] if max_len else s


def truncated(value: Any, max_len: int) -> bool:
    s = text(value)
    return s is not None and len(s) > max_len


def yes(value: Any) -> bool:
    """Legacy flag: ``'yes'``, ``'enabled'``, ``1``, ``'1'`` -> True."""
    if value is None:
        return False
    if isinstance(value, int | float | Decimal):
        return value != 0
    return str(value).strip().lower() in {"yes", "y", "1", "true", "enabled", "active", "on"}


def to_date(value: Any) -> date | None:
    """``date``/``datetime``/``'YYYY-MM-DD'`` -> ``date``; zero dates and garbage -> ``None``."""
    if value is None:
        return None
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    s = str(value).strip()
    if not s or s.startswith("0000"):
        return None
    for fmt in ("%Y-%m-%d", "%d-%m-%Y", "%d/%m/%Y", "%m/%d/%Y"):
        try:
            parsed = datetime.strptime(s[:10], fmt).date()
        except ValueError:
            continue
        return parsed if parsed.year >= 1900 else None
    return None


def to_time(value: Any) -> time | None:
    """MySQL ``time`` (pymysql gives ``timedelta``) or ``'HH:MM[:SS]'`` -> ``time``."""
    if value is None:
        return None
    if isinstance(value, time):
        return value
    if isinstance(value, timedelta):
        secs = int(value.total_seconds())
        if secs < 0 or secs >= 86400:
            return None
        return time(secs // 3600, (secs % 3600) // 60, secs % 60)
    m = re.match(r"^\s*(\d{1,2}):(\d{2})(?::(\d{2}))?\s*([AaPp][Mm])?\s*$", str(value))
    if not m:
        return None
    hour, minute, sec = int(m.group(1)), int(m.group(2)), int(m.group(3) or 0)
    if m.group(4):
        hour = hour % 12 + (12 if m.group(4).lower() == "pm" else 0)
    if hour > 23 or minute > 59 or sec > 59:
        return None
    return time(hour, minute, sec)


def local_to_utc(day: date, tz: ZoneInfo, at: time = time(12, 0)) -> datetime:
    """A legacy local calendar date -> an aware UTC instant.

    Dates without a time (payment dates) use local noon: finance reports group
    ``fee_payments.paid_at`` by UTC calendar day, and noon keeps the legacy date for every
    zone within +/-12 h of UTC.
    """
    return datetime.combine(day, at, tzinfo=tz).astimezone(UTC)


def naive_local_to_utc(value: Any, tz: ZoneInfo) -> datetime | None:
    """A legacy naive ``datetime``/``timestamp`` (school local time) -> aware UTC."""
    if value is None:
        return None
    if isinstance(value, datetime):
        dt = value
    else:
        d = to_date(value)
        if d is None:
            return None
        dt = datetime.combine(d, time(0, 0))
    if dt.year < 1900:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=tz)
    return dt.astimezone(UTC)


_MONTHS = {name.lower(): i for i, name in enumerate(calendar.month_name) if name}
_MONTHS.update({name.lower(): i for i, name in enumerate(calendar.month_abbr) if name})


def month_number(value: Any) -> int | None:
    s = text(value)
    if s is None:
        return None
    if s.isdigit():
        n = int(s)
        return n if 1 <= n <= 12 else None
    return _MONTHS.get(s.lower())


def int_or_none(value: Any) -> int | None:
    if value is None:
        return None
    try:
        return int(str(value).strip())
    except ValueError:
        return None


def gender(value: Any) -> str | None:
    s = (text(value) or "").lower()
    if s in {"male", "m", "boy"}:
        return "male"
    if s in {"female", "f", "girl"}:
        return "female"
    if s:
        return "other"
    return None


_BLOOD = {"A+", "A-", "B+", "B-", "AB+", "AB-", "O+", "O-"}


def blood_group(value: Any) -> str | None:
    s = (text(value) or "").upper().replace(" ", "")
    s = s.replace("VE", "").replace("POSITIVE", "+").replace("NEGATIVE", "-")
    return s if s in _BLOOD else None


_MARITAL = {
    "single": "single",
    "unmarried": "single",
    "married": "married",
    "widowed": "widowed",
    "widow": "widowed",
    "separated": "separated",
    "divorced": "separated",
    "not specified": "not_specified",
}


def marital_status(value: Any) -> str | None:
    s = (text(value) or "").lower()
    return _MARITAL.get(s) if s else None


_CONTRACT = {"permanent", "probation", "contract", "temporary"}


def contract_type(value: Any) -> str | None:
    s = (text(value) or "").lower()
    if not s:
        return None
    return s if s in _CONTRACT else "other"


def slug(value: str, max_len: int = 30) -> str:
    s = re.sub(r"[^A-Za-z0-9_-]+", "-", value.strip()).strip("-")
    return (s or "x")[:max_len]


def measurement(value: Any) -> Decimal | None:
    """Height/weight free text ("132", "132 cm", "32.5kg") -> Numeric(5,1)."""
    s = text(value)
    if s is None:
        return None
    m = re.search(r"\d+(?:\.\d+)?", s)
    if not m:
        return None
    dec = Decimal(m.group(0)).quantize(Decimal("0.1"), rounding=ROUND_HALF_UP)
    return dec if dec < Decimal("10000") else None


def weekdays_in_month(year: int, month: int, weekend: tuple[int, ...] = (5, 6)) -> int:
    days = calendar.monthrange(year, month)[1]
    return sum(1 for d in range(1, days + 1) if date(year, month, d).weekday() not in weekend)
