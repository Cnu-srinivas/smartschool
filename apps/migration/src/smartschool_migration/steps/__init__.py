"""Migration steps in dependency order. Each module has ``STEP``, ``PLAN`` and ``run(ctx)``."""

from __future__ import annotations

from types import ModuleType

from smartschool_migration.steps import (
    academics,
    attendance,
    communications,
    exams,
    fees,
    finance,
    payroll,
    settings,
    staff,
    students,
    users,
)

STEPS: tuple[ModuleType, ...] = (
    settings,
    academics,
    staff,
    students,
    users,
    attendance,
    exams,
    fees,
    finance,
    payroll,
    communications,
)
STEP_NAMES: tuple[str, ...] = tuple(m.STEP for m in STEPS)

# What each step needs from earlier steps (checked through the id map, so a prerequisite
# only has to have run once, in this or an earlier run).
REQUIRES: dict[str, tuple[str, ...]] = {
    "settings": (),
    "academics": ("settings",),
    "staff": ("settings", "academics"),
    "students": ("settings", "academics"),
    "users": ("staff", "students"),
    "attendance": ("students", "staff"),
    "exams": ("students", "academics"),
    "fees": ("students", "academics"),
    "finance": (),
    "payroll": ("staff",),
    "communications": (),
}
# The id-map entity that proves a step ran (used for the prerequisite warning).
MARKER: dict[str, str] = {
    "settings": "academic_year",
    "academics": "class",
    "staff": "staff",
    "students": "student",
    "users": "user_staff",
}
