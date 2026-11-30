"""Extended demo seeders (operations, portal extras, website, settings), in run order.

They only *read* the :class:`~app.seeds.demo.context.DemoContext` filled by the core
seeders. Keys they add to ``ctx.refs`` for later seeders / tests:

- ``transport.full_vehicle_id``, ``transport.expired_doc_vehicle_id``,
  ``transport.route_ids``, ``transport.changed_student``;
- ``hostel.full_room_id``;
- ``library.all_issued_book_id``;
- ``downloads.public_link_url`` (the one-time public share link of this run);
- ``online_exams.open_exam_id``, ``online_exams.completed_exam_id``;
- ``_ext.*``: private caches.

What each seeder creates and where to see it: ``docs/rewrite/demo/extended.md``.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable

from sqlalchemy.ext.asyncio import AsyncSession

from app.seeds.demo.context import DemoContext
from app.seeds.demo.extended.alumni import seed_alumni
from app.seeds.demo.extended.calendar import seed_calendar
from app.seeds.demo.extended.certificates import seed_certificates
from app.seeds.demo.extended.chat import seed_chat
from app.seeds.demo.extended.cms import seed_cms
from app.seeds.demo.extended.custom_fields import seed_custom_fields
from app.seeds.demo.extended.downloads import seed_downloads
from app.seeds.demo.extended.front_office import seed_front_office
from app.seeds.demo.extended.homework import seed_homework
from app.seeds.demo.extended.hostel import seed_hostel
from app.seeds.demo.extended.inventory import seed_inventory
from app.seeds.demo.extended.lesson_plan import seed_lesson_plan
from app.seeds.demo.extended.library import seed_library
from app.seeds.demo.extended.online_exams import seed_online_exams
from app.seeds.demo.extended.people_extras import seed_multi_class, seed_teacher_ratings
from app.seeds.demo.extended.student_cv import seed_student_cv
from app.seeds.demo.extended.system_settings import seed_system_settings
from app.seeds.demo.extended.transport import seed_transport

Seeder = Callable[[AsyncSession, DemoContext], Awaitable[dict[str, int]]]

SEEDERS: list[Seeder] = [
    seed_system_settings,
    seed_custom_fields,
    seed_multi_class,
    seed_calendar,
    seed_transport,
    seed_hostel,
    seed_library,
    seed_inventory,
    seed_homework,
    seed_lesson_plan,
    seed_downloads,
    seed_online_exams,
    seed_teacher_ratings,
    seed_chat,
    seed_front_office,
    seed_certificates,
    seed_alumni,
    seed_student_cv,
    seed_cms,
]

__all__ = ["SEEDERS", "Seeder"]
