"""Unit tests for value conversions and the amount_detail parser (no database)."""

from __future__ import annotations

from datetime import date, time, timedelta
from decimal import Decimal
from zoneinfo import ZoneInfo

from smartschool_migration import convert as cv
from smartschool_migration.steps.fees import parse_amount_detail, payment_method
from smartschool_migration.steps.settings import year_dates


def test_money_is_decimal_and_rounded_half_up() -> None:
    assert cv.money(0.1 + 0.2) == Decimal("0.30")
    assert cv.money("1,234.565") == Decimal("1234.57")
    assert cv.money(None) == Decimal("0.00")
    assert cv.money("abc") == Decimal("0.00")
    assert cv.money(Decimal("2.005")) == Decimal("2.01")


def test_dates_times_and_flags() -> None:
    assert cv.to_date("0000-00-00") is None
    assert cv.to_date("2025-03-01") == date(2025, 3, 1)
    assert cv.to_date("15/08/2024") == date(2024, 8, 15)
    assert cv.to_time(timedelta(hours=8, minutes=5)) == time(8, 5)
    assert cv.to_time("02:30 PM") == time(14, 30)
    assert cv.to_time(timedelta(hours=30)) is None
    assert cv.yes("yes") and cv.yes(1) and not cv.yes("no") and not cv.yes(None)
    assert cv.month_number("April") == 4 and cv.month_number("sep") == 9
    assert cv.blood_group("o +ve") == "O+"
    assert cv.measurement("132 cm") == Decimal("132.0")


def test_local_dates_become_utc_noon() -> None:
    utc = cv.local_to_utc(date(2025, 6, 1), ZoneInfo("Asia/Kolkata"))
    assert utc.isoformat() == "2025-06-01T06:30:00+00:00"
    utc = cv.local_to_utc(date(2025, 6, 1), ZoneInfo("America/Los_Angeles"))
    assert utc.date() == date(2025, 6, 1)


def test_parse_amount_detail() -> None:
    raw = (
        '{"2": {"amount": "250.00", "amount_discount": "50", "amount_fine": "20",'
        ' "date": "2025-05-15", "payment_mode": "upi", "received_by": "12", "inv_no": 2},'
        ' "1": {"amount": "500.00", "amount_discount": "0", "amount_fine": "0",'
        ' "date": "2025-04-10", "payment_mode": "Cash", "received_by": "12", "inv_no": 1}}'
    )
    entries = parse_amount_detail(raw)
    assert entries is not None
    assert [e.inv_no for e in entries] == [1, 2]  # chronological
    assert entries[1].discount == Decimal("50.00") and entries[1].fine == Decimal("20.00")
    assert parse_amount_detail("{broken") is None
    assert parse_amount_detail("") == []
    assert parse_amount_detail('[{"amount": "10", "date": "2025-01-01"}]')[0].inv_no == 1


def test_payment_method_mapping() -> None:
    assert payment_method("Cash") == ("cash", "counter")
    assert payment_method("DD") == ("cheque", "counter")
    assert payment_method("bank_payment") == ("bank_transfer", "offline")
    assert payment_method("Razorpay") == ("online", "online")
    assert payment_method("upi") == ("upi", "counter")


def test_year_dates() -> None:
    assert year_dates("2024-25", 4) == (date(2024, 4, 1), date(2025, 3, 31))
    assert year_dates("2025", 1) == (date(2025, 1, 1), date(2025, 12, 31))
    assert year_dates("current", 4) is None
