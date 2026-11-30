"""Shared contract between the demo-data seeders (``python -m app.seeds.demo``).

The *core* seeders (``app/seeds/demo/core/*``) fill a :class:`DemoContext`; the *extended*
seeders (``app/seeds/demo/extended/*``) only read it. Every seeder is an
``async def seed_<area>(db: AsyncSession, ctx: DemoContext) -> dict[str, int]`` that returns
counts for the summary, goes through the modules' public **service** functions (so business
rules, audit logs and invariants hold), and is deterministic: ``ctx.rng`` is seeded and
``ctx.today`` is fixed for the run, so two runs on an empty database produce the same data.

Demo data is DEV/STAGING ONLY. The runner refuses to start when ``APP_ENV=production``.
"""

from __future__ import annotations

import random
from dataclasses import dataclass, field
from datetime import date
from typing import Any

# Every demo login shares this password (dev only). Printed by the runner and written to
# docs/rewrite/DEMO_DATA.md; never use it outside a local/staging database.
DEMO_PASSWORD = "Demo@12345"

# Usernames are prefixed so demo accounts are easy to spot and to remove.
DEMO_PREFIX = "demo."


@dataclass(slots=True)
class DemoUser:
    """A login created for the demo, listed in the summary / DEMO_DATA.md."""

    username: str
    user_type: str  # "staff" | "student" | "parent"
    role: str | None  # staff role name, e.g. "Teacher"
    full_name: str
    purpose: str  # what this account is meant to demonstrate
    user_id: int
    staff_id: int | None = None
    student_id: int | None = None
    guardian_id: int | None = None


@dataclass(slots=True)
class DemoContext:
    today: date
    rng: random.Random
    # Filled by core seeders -----------------------------------------------------------------
    academic_year_id: int = 0  # current year
    previous_academic_year_id: int = 0  # last year (promotion history, alumni, carry-forward)
    class_ids: dict[str, int] = field(default_factory=dict)  # "Class 1" -> id
    section_ids: dict[str, int] = field(default_factory=dict)  # "A" -> id
    # (class name, section name) -> class_section id
    class_section_ids: dict[tuple[str, str], int] = field(default_factory=dict)
    subject_ids: dict[str, int] = field(default_factory=dict)  # "Mathematics" -> id
    department_ids: dict[str, int] = field(default_factory=dict)
    designation_ids: dict[str, int] = field(default_factory=dict)
    # role name ("Admin", "Teacher", "Accountant", "Librarian", "Receptionist") -> staff ids
    staff_ids_by_role: dict[str, list[int]] = field(default_factory=dict)
    teacher_ids: list[int] = field(default_factory=list)
    # class_section id -> list of (student_id, enrollment_id) in the current year
    students_by_class_section: dict[int, list[tuple[int, int]]] = field(default_factory=dict)
    student_ids: list[int] = field(default_factory=list)  # all current students
    alumni_student_ids: list[int] = field(default_factory=list)
    guardian_ids: list[int] = field(default_factory=list)
    users: list[DemoUser] = field(default_factory=list)
    # Free-form references a later seeder may want (e.g. "fee_type.tuition" -> id).
    refs: dict[str, Any] = field(default_factory=dict)

    def user(self, username: str) -> DemoUser:
        for u in self.users:
            if u.username == username:
                return u
        raise KeyError(username)

    def any_user_of(self, role: str) -> DemoUser:
        return next(u for u in self.users if u.role == role)
