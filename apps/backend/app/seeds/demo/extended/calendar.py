"""Calendar: holiday types, annual calendar (holidays sync into attendance through the
module's own flow), events for every audience, and personal to-dos.

Holidays core already created (attendance holidays or annual entries with the same title)
are skipped, so no date is entered twice.
"""

from __future__ import annotations

from datetime import date, time, timedelta

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.attendance.models import AttendanceHoliday
from app.modules.calendar import annual_service
from app.modules.calendar import service as svc
from app.modules.calendar.models import (
    CalendarAnnualEntry,
    CalendarHolidayType,
    EntryAudience,
    EventAudience,
)
from app.modules.calendar.schemas import (
    CalendarAnnualEntryCreate,
    CalendarEventCreate,
    CalendarHolidayTypeCreate,
    CalendarTodoCreate,
)
from app.modules.roles.models import Role
from app.seeds.demo.context import DemoContext
from app.seeds.demo.extended._common import actor_for, admin_actor, current_year, has_user

# (title, type, month, day, length in days, public on the website)
ANNUAL = [
    ("Independence Day", "Holiday", 8, 15, 1, True),
    ("Gandhi Jayanti", "Holiday", 10, 2, 1, True),
    ("Diwali break", "Vacation", 11, 9, 4, True),
    ("Guru Nanak Jayanti", "Holiday", 11, 24, 1, True),
    ("Christmas", "Holiday", 12, 25, 1, True),
    ("Winter vacation", "Vacation", 12, 28, 5, True),
    ("Republic Day", "Holiday", 1, 26, 1, True),
    ("Holi", "Holiday", 3, 4, 1, True),
    ("Annual sports day", "Activity", 12, 12, 1, True),
    ("Science exhibition", "Activity", 11, 20, 1, False),
    ("Half-yearly examinations", "Examination", 9, 15, 8, False),
    ("Final examinations", "Examination", 3, 9, 10, False),
]


async def seed_calendar(db: AsyncSession, ctx: DemoContext) -> dict[str, int]:
    admin = await admin_actor(db, ctx)
    year = await current_year(db, ctx)
    await annual_service.ensure_default_types(db)
    types = {
        t.name: t.id
        for t in (
            await db.scalars(
                select(CalendarHolidayType).where(CalendarHolidayType.deleted_at.is_(None))
            )
        ).all()
    }
    created_types = 0
    for name, color, counts in (
        ("Examination", "#7c3aed", False),
        ("Staff only", "#ea580c", False),
    ):
        if name not in types:
            read = await annual_service.create_type(
                db,
                admin,
                CalendarHolidayTypeCreate(
                    name=name, color=color, counts_as_holiday=counts, sort_order=10
                ),
            )
            types[name] = read.id
            created_types += 1

    taken = set(
        (
            await db.scalars(
                select(AttendanceHoliday.date).where(AttendanceHoliday.class_section_id.is_(None))
            )
        ).all()
    )
    existing_titles = {
        t.lower()
        for t in (
            await db.scalars(
                select(CalendarAnnualEntry.title).where(
                    CalendarAnnualEntry.academic_year_id == year.id,
                    CalendarAnnualEntry.deleted_at.is_(None),
                )
            )
        ).all()
    }
    entries = skipped = 0
    for title, type_name, month, day, length, public in ANNUAL:
        start = _in_year(year.start_date, year.end_date, month, day)
        if start is None or title.lower() in existing_titles or type_name not in types:
            skipped += 1
            continue
        end = min(year.end_date, start + timedelta(days=length - 1))
        span = {start + timedelta(days=i) for i in range((end - start).days + 1)}
        if type_name in ("Holiday", "Vacation") and span & taken:
            skipped += 1  # core already marked (some of) these days off
            continue
        await annual_service.create_entry(
            db,
            admin,
            year,
            CalendarAnnualEntryCreate(
                holiday_type_id=types[type_name],
                title=title,
                description=f"{title} ({type_name.lower()})",
                start_date=start,
                end_date=end,
                is_public=public,
            ),
        )
        entries += 1
    # A class-section-only day off (Class 10 board practical).
    cs10 = [v for k, v in ctx.class_section_ids.items() if k[0] == "Class 10"]
    future = ctx.today + timedelta(days=12)
    while future.weekday() >= 5 or future in taken:
        future += timedelta(days=1)
    if cs10 and "Holiday" in types and future <= year.end_date:
        await annual_service.create_entry(
            db,
            admin,
            year,
            CalendarAnnualEntryCreate(
                holiday_type_id=types["Holiday"],
                title="Class 10 study leave",
                start_date=future,
                audience=EntryAudience.CLASS_SECTIONS,
                class_section_ids=cs10,
            ),
        )
        entries += 1

    # --- Events ------------------------------------------------------------------------------
    teacher_role = await db.scalar(select(Role.id).where(Role.name == "Teacher"))
    cs5 = ctx.class_section_ids.get(("Class 5", "A"))
    cs9 = ctx.class_section_ids.get(("Class 9", "A"))
    t = ctx.today
    events = [
        (
            "Staff meeting",
            EventAudience.STAFF,
            t + timedelta(days=1),
            time(15, 30),
            time(16, 30),
            [],
            [],
        ),
        (
            "Parent-teacher meeting",
            EventAudience.PUBLIC,
            t + timedelta(days=5),
            time(10, 0),
            time(13, 0),
            [],
            [],
        ),
        (
            "Inter-house quiz",
            EventAudience.STUDENTS,
            t + timedelta(days=3),
            time(11, 0),
            time(12, 0),
            [],
            [],
        ),
        (
            "Class 5-A picnic",
            EventAudience.CLASS_SECTIONS,
            t + timedelta(days=9),
            None,
            None,
            [],
            [cs5] if cs5 else [],
        ),
        (
            "Class 9-A lab visit",
            EventAudience.CLASS_SECTIONS,
            t - timedelta(days=2),
            time(9, 0),
            time(12, 0),
            [],
            [cs9] if cs9 else [],
        ),
        (
            "Teachers' workshop: digital classrooms",
            EventAudience.ROLES,
            t + timedelta(days=7),
            time(14, 0),
            time(16, 0),
            [teacher_role] if teacher_role else [],
            [],
        ),
        (
            "Fire drill",
            EventAudience.STAFF,
            t - timedelta(days=6),
            time(10, 0),
            time(10, 30),
            [],
            [],
        ),
    ]
    made_events = 0
    for title, audience, day, start_t, end_t, roles, sections in events:
        if audience is EventAudience.CLASS_SECTIONS and not sections:
            continue
        if audience is EventAudience.ROLES and not roles:
            continue
        await svc.create_event(
            db,
            admin,
            CalendarEventCreate(
                title=title,
                description=f"{title} - see the notice board for details.",
                start_date=day,
                start_time=start_t,
                end_time=end_t,
                audience=audience,
                role_ids=roles,
                class_section_ids=sections,
                color="#0891b2" if audience is EventAudience.STAFF else "#2563eb",
            ),
        )
        made_events += 1

    # --- Personal to-dos and a private event ---------------------------------------------------
    todos = 0
    for username, items in (
        (
            "demo.teacher",
            [
                ("Correct Class 5-A worksheets", 0, False),
                ("Prepare unit test paper", 3, False),
                ("Submit lesson plan for next week", -1, True),
                ("Call parent of roll no. 7", -2, False),
            ],
        ),
        (
            "demo.admin",
            [
                ("Approve leave requests", 0, False),
                ("Review fee defaulters list", 2, False),
                ("Sign transfer certificates", -1, True),
            ],
        ),
    ):
        if not has_user(ctx, username):
            continue
        owner = await actor_for(db, ctx.user(username).user_id)
        for title, offset, done in items:
            await svc.create_todo(
                db,
                owner,
                CalendarTodoCreate(title=title, due_date=t + timedelta(days=offset), is_done=done),
            )
            todos += 1
        await svc.create_event(
            db,
            owner,
            CalendarEventCreate(
                title="Personal: doctor's appointment"
                if username == "demo.teacher"
                else "Personal: bank visit",
                start_date=t + timedelta(days=4),
                start_time=time(17, 0),
                end_time=time(18, 0),
                audience=EventAudience.PRIVATE,
            ),
        )
        made_events += 1
    await db.commit()
    holidays = int(
        await db.scalar(
            select(func.count())
            .select_from(AttendanceHoliday)
            .where(AttendanceHoliday.date.notin_(taken))
        )
        or 0
    )
    return {
        "holiday_types_added": created_types,
        "annual_entries": entries,
        "annual_skipped_existing": skipped,
        "attendance_holidays_added": holidays,
        "events": made_events,
        "todos": todos,
    }


def _in_year(start: date, end: date, month: int, day: int) -> date | None:
    for y in (start.year, start.year + 1):
        try:
            candidate = date(y, month, day)
        except ValueError:
            continue
        if start <= candidate <= end:
            return candidate
    return None
