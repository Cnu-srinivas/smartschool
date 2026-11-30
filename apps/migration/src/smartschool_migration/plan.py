"""``migrate plan``: what exists in legacy, where it goes, and what is already migrated."""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from smartschool_migration.config import MigrationSettings
from smartschool_migration.legacy import LegacyDB
from smartschool_migration.steps import STEPS
from smartschool_migration.target import make_engine

# Read by a step although not named in its PLAN rows.
INDIRECT = {
    "users", "sch_settings", "sessions", "fees_discounts", "staff_roles", "currencies",
    "permission_category", "custom_fields", "student_fees_discounts",
    "student_applied_discounts", "attendence_type", "staff_attendance_type",
}  # fmt: skip
# Installer seed / configuration tables: rows here are expected even in an empty school.
SEED_TABLES = {
    "addons", "captcha", "certificates", "email_config", "fees_reminder", "filetypes",
    "front_cms_menu_items", "front_cms_menus", "front_cms_pages", "front_cms_settings",
    "holiday_type", "id_card", "languages", "online_admission_fields", "permission_group",
    "permission_student", "print_headerfooter", "resume_additional_fields_settings",
    "resume_settings_fields", "sidebar_menus", "sidebar_sub_menus",
    "student_dashboard_settings", "staff_id_card", "template_admitcards",
    "template_marksheets", "roles_permissions", "sms_config", "payment_settings",
}  # fmt: skip


@dataclass
class PlanRow:
    step: str
    legacy: str
    rows: int | None
    target: str
    note: str


@dataclass
class Plan:
    rows: list[PlanRow] = field(default_factory=list)
    # (table, rows, "data" | "config"): legacy rows that no step migrates
    unmapped: list[tuple[str, int, str]] = field(default_factory=list)
    target_ok: bool = False
    target_note: str = ""
    mapped: dict[str, int] = field(default_factory=dict)


def _tables_in(label: str) -> list[str]:
    return re.findall(r"[a-z_]+", label.split("(")[0])


async def build_plan(settings: MigrationSettings) -> Plan:
    legacy = LegacyDB(settings.legacy_mysql_url.get_secret_value())
    plan = Plan()
    try:
        covered: set[str] = set()
        for module in STEPS:
            for legacy_label, target, note in module.PLAN:
                names = [t for t in _tables_in(legacy_label) if legacy.has_table(t)]
                covered.update(names)
                rows = legacy.count(names[0]) if len(names) == 1 else None
                plan.rows.append(PlanRow(module.STEP, legacy_label, rows, target, note))
        covered.update(INDIRECT)
        for table in sorted(legacy.tables() - covered):
            n = legacy.count(table)
            if n:
                plan.unmapped.append((table, n, "config" if table in SEED_TABLES else "data"))
    finally:
        legacy.close()

    engine = make_engine(settings.target_database_url.get_secret_value())
    try:
        async with AsyncSession(engine) as session:
            try:
                await session.execute(text("SELECT 1 FROM roles LIMIT 1"))
                plan.target_ok = True
            except Exception as exc:  # schema missing
                plan.target_note = f"target schema not ready: {type(exc).__name__}"
                await session.rollback()
            try:
                rows = await session.execute(
                    text("SELECT entity, count(*) FROM legacy_id_map GROUP BY entity ORDER BY 1")
                )
                plan.mapped = {str(e): int(n) for e, n in rows}
            except Exception:  # never migrated: no bookkeeping table yet
                await session.rollback()
    finally:
        await engine.dispose()
    return plan
