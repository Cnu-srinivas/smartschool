"""Core demo seeders, in run order. Each one fills part of the :class:`DemoContext` that the
later (and the extended) seeders read; see ``docs/rewrite/DEMO_DATA.md``.

``ctx.refs`` keys set here (besides the typed ``DemoContext`` fields):

- ``queue`` / ``storage``: the runner's inline job queue and file storage;
- ``staff_keys``: staff key (``demo.teacher``, ``t.ritu``, ...) -> staff id;
- ``subject_group.<Class N>``: subject group id per class;
- ``student``, ``student.fees``, ``student.weak``, ``student.multiclass``,
  ``student.transport``, ``student.disabled``, ``sibling.of.demo.student``,
  ``parent2.child``, ``late_joiner``, ``repeater.4``, ``repeater.7``: student ids, and
  ``enrollment.<same key>``: their current-year enrollment ids;
- ``left_student_ids``, ``repeater_student_ids``, ``sibling_family_guardian_ids``;
- ``student_category_ids``, ``student_house_ids``, ``disable_reason_ids``;
- ``holidays`` (date -> name), ``attendance_days`` (marked dates), ``exam.<name>`` ids,
  ``exam_group.<name>`` ids, ``fee_type.<code>`` ids, ``fee_group.<name>`` ids,
  ``income_head.<name>`` / ``expense_head.<name>`` ids, ``leave_type.<name>`` ids.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable

from sqlalchemy.ext.asyncio import AsyncSession

from app.seeds.demo.context import DemoContext
from app.seeds.demo.core.academics import seed_academics
from app.seeds.demo.core.admissions import seed_admissions
from app.seeds.demo.core.attendance import seed_attendance
from app.seeds.demo.core.communications import seed_communications
from app.seeds.demo.core.exams import seed_exams
from app.seeds.demo.core.fees import seed_fees
from app.seeds.demo.core.hr import seed_hr
from app.seeds.demo.core.school import seed_school
from app.seeds.demo.core.staff import seed_staff
from app.seeds.demo.core.students import seed_students
from app.seeds.demo.core.teaching import seed_teaching

Seeder = Callable[[AsyncSession, DemoContext], Awaitable[dict[str, int]]]

SEEDERS: list[Seeder] = [
    seed_school,
    seed_academics,
    seed_staff,
    seed_teaching,
    seed_students,
    seed_admissions,
    seed_attendance,
    seed_exams,
    seed_fees,
    seed_hr,
    seed_communications,
]

__all__ = ["SEEDERS", "Seeder"]
