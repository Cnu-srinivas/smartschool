"""Alumni profiles for core's alumni students, and two alumni events (past, upcoming)."""

from __future__ import annotations

from datetime import timedelta

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import NotFound
from app.modules.alumni import events_service, service
from app.modules.alumni.schemas import AlumniEventCreate, AlumniProfileUpdate
from app.seeds.demo.context import DemoContext
from app.seeds.demo.extended._common import admin_actor, png_bytes, storage, upload

JOBS = [
    ("Software engineer", "Infosys", "Bengaluru"),
    ("Medical student", "AIIMS New Delhi", "New Delhi"),
    ("Chartered accountant (articleship)", "Deloitte", "Mumbai"),
    ("B.Tech student", "IIT Madras", "Chennai"),
    ("Design student", "NID Ahmedabad", "Ahmedabad"),
    ("Army officer cadet", "Indian Military Academy", "Dehradun"),
    ("Entrepreneur", "Self-employed (bakery)", "Pune"),
    ("Journalism student", "IIMC", "New Delhi"),
]


async def seed_alumni(db: AsyncSession, ctx: DemoContext) -> dict[str, int]:
    actor = await admin_actor(db, ctx)
    profiles = 0
    for i, sid in enumerate(ctx.alumni_student_ids):
        if i % 4 == 3:  # leave a few without a profile (the list shows them as "no details")
            continue
        occupation, organisation, city = JOBS[i % len(JOBS)]
        try:
            await service.upsert_profile(
                db,
                actor,
                sid,
                AlumniProfileUpdate(
                    current_email=f"alumnus{sid}@mail.example",
                    current_phone=f"+91 97000 {10000 + i:05d}",
                    occupation=occupation,
                    organisation=organisation,
                    address=city,
                    notes="Happy to mentor current students." if i % 2 == 0 else None,
                ),
            )
        except NotFound:
            continue  # not (yet) an alumnus in the module's sense
        profiles += 1
    await db.commit()

    past = await events_service.create_event(
        db,
        actor,
        AlumniEventCreate(
            title="Alumni homecoming 2026",
            event_date=ctx.today - timedelta(days=40),
            venue="School auditorium",
            description_html="<p>Memories, music and dinner with former teachers.</p>",
        ),
    )
    await events_service.add_photo(
        db,
        storage(ctx),
        actor,
        past.id,
        upload("homecoming.png", png_bytes(24, 16, (200, 120, 40)), "image/png"),
        "Group photo",
    )
    await events_service.create_event(
        db,
        actor,
        AlumniEventCreate(
            title="Career talk: alumni in medicine and engineering",
            event_date=ctx.today + timedelta(days=21),
            end_date=ctx.today + timedelta(days=21),
            venue="Seminar hall",
            description_html="<p>Alumni speak to Class 9 and 10 students about their careers.</p>",
            pass_out_year_id=ctx.previous_academic_year_id or None,
        ),
    )
    await db.commit()
    return {"alumni_profiles": profiles, "alumni_events": 2, "event_photos": 1}
