"""Step ``settings``: legacy ``sessions`` -> ``academic_years`` and ``sch_settings`` ->
``school_settings`` (+ the students module's admission-number settings)."""

from __future__ import annotations

import re
from datetime import date, timedelta
from typing import Any

from sqlalchemy import select

from smartschool_migration import convert as cv
from smartschool_migration.context import Context
from smartschool_migration.steps.common import existing_by_lower

STEP = "settings"
PLAN = [
    ("sessions", "academic_years", "only sessions referenced by data (or current)"),
    ("sch_settings", "school_settings", "profile, timezone, currency, current year, mode"),
    ("sch_settings", "student_module_settings", "admission number generator"),
]

# Tables whose session_id marks a session as "in use".
_SESSION_REFS = (
    ("student_session", "session_id"),
    ("subject_groups", "session_id"),
    ("fee_session_groups", "session_id"),
    ("exam_group_class_batch_exams", "session_id"),
    ("class_teacher", "session_id"),
    ("fees_discounts", "session_id"),
)


def legacy_settings(ctx: Context) -> dict[str, Any]:
    if "sch_settings" not in ctx.cache:
        rows = ctx.legacy.all("sch_settings")
        ctx.cache["sch_settings"] = rows[0] if rows else {}
    return ctx.cache["sch_settings"]


def start_month(ctx: Context) -> int:
    return cv.month_number(legacy_settings(ctx).get("start_month")) or 4


def year_dates(name: str, month: int) -> tuple[date, date] | None:
    """``"2024-25"`` / ``"2024-2025"`` / ``"2024"`` -> (start, end) using the start month."""
    m = re.match(r"^\s*(\d{4})", name)
    if not m:
        return None
    start = date(int(m.group(1)), month, 1)
    end = date(start.year + 1, month, 1) - timedelta(days=1)
    return start, end


async def run(ctx: Context) -> None:
    from app.modules.academic_years.models import AcademicYear

    settings = legacy_settings(ctx)
    used: set[int] = set()
    for table, col in _SESSION_REFS:
        if ctx.legacy.has_table(table):
            used.update(
                int(r["sid"])
                for r in ctx.legacy.query(
                    f"SELECT DISTINCT {col} AS sid FROM {table} WHERE {col} IS NOT NULL"
                )
            )
    current = cv.int_or_none(settings.get("session_id"))
    if current:
        used.add(current)

    month = start_month(ctx)
    existing = await existing_by_lower(ctx, AcademicYear)
    items: list[tuple[Any, dict[str, Any]]] = []
    for row in ctx.legacy.all("sessions"):
        sid = int(row["id"])
        name = cv.text(row.get("session"), 20)
        if sid not in used:
            ctx.issue("academic_year", "sessions", sid, "unused", "Session has no data", "info")
            continue
        dates = year_dates(name or "", month)
        if not name or dates is None:
            ctx.skip("academic_year", "sessions", sid, "invalid_name", "Unparseable session name")
            continue
        items.append(
            (sid, {"name": name, "start_date": dates[0], "end_date": dates[1], "is_active": True})
        )
    await ctx.upsert(
        "academic_year",
        AcademicYear,
        items,
        adopt=existing,
        adopt_key=lambda v: v["name"].lower(),
    )
    await _school_settings(ctx, settings, current)
    await ctx.commit()


async def _school_settings(ctx: Context, legacy: dict[str, Any], current: int | None) -> None:
    from app.modules.settings.models import AttendanceMode, CurrencyPosition, SchoolSettings
    from app.modules.students.models import StudentModuleSettings

    row = (await ctx.session.execute(select(SchoolSettings).limit(1))).scalar_one_or_none()
    if row is None:
        ctx.skip(
            "school_settings",
            "sch_settings",
            1,
            "target_not_seeded",
            "school_settings row missing: run `migrate prepare-target` (or the backend seeds)",
        )
        return
    if not legacy:
        return
    name = cv.text(legacy.get("name"), 200)
    if name and name.lower() != "your school name":
        row.name = name
    row.email = cv.text(legacy.get("email"), 255) or row.email
    row.phone = cv.text(legacy.get("phone"), 50) or row.phone
    row.address = cv.text(legacy.get("address")) or row.address
    row.code = cv.text(legacy.get("dise_code"), 50) or row.code
    row.timezone = ctx.tz.key
    row.start_month = start_month(ctx)
    row.is_rtl = cv.yes(legacy.get("is_rtl"))
    row.attendance_mode = (
        AttendanceMode.PERIOD
        if cv.int_or_none(legacy.get("attendence_type")) == 1
        else AttendanceMode.DAILY
    )
    symbol = cv.text(legacy.get("currency_symbol"), 8)
    if symbol:
        row.currency_symbol = symbol
    row.currency_position = (
        CurrencyPosition.AFTER
        if (cv.text(legacy.get("currency_place")) or "").startswith("after")
        else CurrencyPosition.BEFORE
    )
    currency_id = cv.int_or_none(legacy.get("currency"))
    if currency_id and ctx.legacy.has_table("currencies"):
        code = ctx.legacy.scalar(
            "SELECT short_name FROM currencies WHERE id = :i", {"i": currency_id}
        )
        code = cv.text(code)
        if code and len(code) == 3:
            row.currency_code = code.upper()
    year_id = await ctx.idmap.get("academic_year", current)
    if year_id:
        row.current_academic_year_id = year_id
    row.student_panel_login = cv.yes(legacy.get("student_panel_login", 1))
    row.parent_panel_login = cv.yes(legacy.get("parent_panel_login", 1))
    ctx.count("school_settings", "updated")

    adm = (await ctx.session.execute(select(StudentModuleSettings).limit(1))).scalar_one_or_none()
    if adm is None:
        adm = StudentModuleSettings(singleton=True)
        ctx.session.add(adm)
    adm.auto_admission_no = cv.yes(legacy.get("adm_auto_insert"))
    adm.admission_no_prefix = cv.text(legacy.get("adm_prefix"), 20) or ""
    digits = cv.int_or_none(legacy.get("adm_no_digit")) or 5
    adm.admission_no_digits = min(max(digits, 1), 12)
    adm.admission_no_next = max(cv.int_or_none(legacy.get("adm_start_from")) or 1, 1)
    await ctx.session.flush()
    ctx.count("student_module_settings", "updated")
