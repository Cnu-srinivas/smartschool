"""Multi-class (an extra class-section for demo.student.multiclass, if core did not add one)
and teacher ratings from students/parents (approved, pending, one hidden)."""

from __future__ import annotations

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import AppError
from app.modules.multi_class import service as multi_class
from app.modules.multi_class.schemas import MultiClassEnrollmentCreate
from app.modules.settings import service as settings_service
from app.modules.settings.schemas import ModuleSettingsUpdate
from app.modules.teacher_ratings import service as ratings
from app.modules.teacher_ratings.models import TeacherRatingStatus
from app.modules.teacher_ratings.schemas import TeacherRatingCreate
from app.seeds.demo.context import DemoContext
from app.seeds.demo.extended._common import (
    actor_for,
    admin_actor,
    current_year,
    has_user,
    student_login,
)
from app.seeds.demo.extended._people import pupil_of, pupils

COMMENTS = [
    (5, "Explains every topic patiently. Best teacher!"),
    (4, "Very helpful, classes are interesting."),
    (4, None),
    (3, "Good, but moves a little fast."),
    (5, "Always available for doubts after class."),
    (2, "Homework is too much some weeks."),
]


async def seed_multi_class(db: AsyncSession, ctx: DemoContext) -> dict[str, int]:
    if not has_user(ctx, "demo.student.multiclass"):
        return {"extra_sections": 0}
    actor = await admin_actor(db, ctx)
    year = await current_year(db, ctx)
    if not await multi_class.is_enabled(db):
        await settings_service.update_modules(
            db, actor, ModuleSettingsUpdate(modules={multi_class.MODULE: True})
        )
    sid = ctx.user("demo.student.multiclass").student_id
    if sid is None:
        return {"extra_sections": 0}
    existing = await multi_class.extra_class_section_ids(db, sid, year.id)
    if existing:
        return {"extra_sections": 0, "already_had": len(existing)}
    pupil = pupil_of(await pupils(db, ctx), sid)
    primary = pupil.class_section_id if pupil else None
    # Prefer the other section of the same class, else the next class's section A.
    candidates = []
    if pupil:
        candidates += [
            v for k, v in ctx.class_section_ids.items() if k[0] == pupil.class_name and v != primary
        ]
    candidates += [v for v in ctx.class_section_ids.values() if v != primary]
    await multi_class.add_enrollment(
        db,
        actor,
        year,
        MultiClassEnrollmentCreate(
            student_id=sid, class_section_id=candidates[0], note="Attends the elective here"
        ),
    )
    await db.commit()
    return {"extra_sections": 1}


async def seed_teacher_ratings(db: AsyncSession, ctx: DemoContext) -> dict[str, int]:
    admin = await admin_actor(db, ctx)
    year = await current_year(db, ctx)
    raters = []
    if has_user(ctx, "demo.student") and ctx.user("demo.student").student_id:
        raters.append(
            (
                await actor_for(db, ctx.user("demo.student").user_id),
                ctx.user("demo.student").student_id,
            )
        )
    if has_user(ctx, "demo.parent") and raters:
        raters.append((await actor_for(db, ctx.user("demo.parent").user_id), raters[0][1]))
    rows = await pupils(db, ctx)
    demo_cs = (
        pupil_of(rows, raters[0][1]).class_section_id
        if raters and pupil_of(rows, raters[0][1])
        else None
    )
    classmates = [
        p
        for p in rows
        if p.class_section_id == demo_cs and (not raters or p.student_id != raters[0][1])
    ]
    for pupil in classmates[:4]:
        login = await student_login(db, pupil.student_id, create=True, ctx=ctx)
        if login is not None:
            raters.append((login, pupil.student_id))

    made: list[int] = []
    n = 0
    for current, sid in raters:
        try:
            listing = await ratings.portal_teachers(db, current, sid, year)
        except AppError:
            continue
        for teacher in listing.teachers[:3]:
            stars, comment = COMMENTS[n % len(COMMENTS)]
            n += 1
            try:
                mine = await ratings.portal_rate(
                    db,
                    current,
                    sid,
                    year,
                    TeacherRatingCreate(staff_id=teacher.staff_id, rating=stars, comment=comment),
                )
            except AppError:
                continue  # e.g. already rated by this account
            made.append(mine.id)
    # Moderation: most approved, one hidden (the 2-star rant), the last two left pending.
    approved = hidden = 0
    for i, rating_id in enumerate(made[:-2] if len(made) > 2 else made):
        status = TeacherRatingStatus.HIDDEN if i == 5 else TeacherRatingStatus.APPROVED
        await ratings.moderate(db, admin, rating_id, status)
        if status is TeacherRatingStatus.HIDDEN:
            hidden += 1
        else:
            approved += 1
    await db.commit()
    return {
        "ratings": len(made),
        "approved": approved,
        "hidden": hidden,
        "pending": len(made) - approved - hidden,
    }
