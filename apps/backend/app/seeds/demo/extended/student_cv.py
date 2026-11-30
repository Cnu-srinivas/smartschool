"""Student CV: settings and CVs for three Class 9/10 students (incl. demo.student when the
demo student is in Class 9 or 10). demo.student's CV is saved through the portal."""

from __future__ import annotations

from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.student_cv import service as svc
from app.modules.student_cv.schemas import (
    CvAchievement,
    CvData,
    CvEducation,
    CvLanguage,
    CvReference,
    CvSection,
    CvSettingsUpdate,
    CvSkill,
)
from app.seeds.demo.context import DemoContext
from app.seeds.demo.extended._common import admin_actor, current_year, student_login
from app.seeds.demo.extended._people import demo_student_id, pupil_of, pupils


def _cv(name: str, cls: str, n: int) -> CvData:
    return CvData(
        objective=f"{name} is a curious {cls} student who wants to study engineering.",
        education=[
            CvEducation(
                course=cls,
                institution="Green Valley Public School",
                year="2026-27",
                detail="Current class",
            ),
            CvEducation(
                course="Class 8",
                institution="Green Valley Public School",
                year="2024-25",
                detail=f"{88 - n}% overall",
            ),
        ],
        skills=[
            CvSkill(name="Python basics"),
            CvSkill(name="Public speaking"),
            CvSkill(name="Chess", detail="District level"),
        ],
        achievements=[
            CvAchievement(title="Science olympiad - silver", year="2025"),
            CvAchievement(
                title="Inter-school debate - 2nd place",
                year="2026",
                detail="Topic: AI in education",
            ),
        ][: 2 - (n % 2)],
        languages=[
            CvLanguage(language="English", proficiency="Fluent"),
            CvLanguage(language="Hindi", proficiency="Native"),
        ],
        hobbies=["Reading", "Football", "Sketching"][: 2 + (n % 2)],
        references=[
            CvReference(
                name="Ms. Nisha Verma",
                relation="Class teacher",
                profession="Teacher",
                contact="office@greenvalley.example",
            )
        ],
    )


async def seed_student_cv(db: AsyncSession, ctx: DemoContext) -> dict[str, int]:
    actor = await admin_actor(db, ctx)
    year = await current_year(db, ctx)
    await svc.update_settings(
        db,
        actor,
        CvSettingsUpdate(
            sections=list(CvSection),
            show_photo=True,
            show_contact=True,
            show_guardian=False,
            portal_edit=True,
            portal_download=True,
        ),
    )
    rows = await pupils(db, ctx)
    senior = [p for p in rows if p.class_name in ("Class 9", "Class 10")]
    demo_sid = demo_student_id(ctx)
    demo = pupil_of(senior, demo_sid) if demo_sid else None
    chosen = ([demo] if demo else []) + [p for p in senior if p is not demo][
        : 3 - (1 if demo else 0)
    ]
    saved = 0
    for n, pupil in enumerate(chosen):
        data = _cv(pupil.name.split()[0], pupil.class_name, n)
        login = await student_login(db, pupil.student_id) if pupil is demo else None
        if login is not None:
            await svc.portal_save(db, login, pupil.student_id, year, data)
        else:
            await svc.save_cv(db, actor, pupil.student_id, year.id, data)
        saved += 1
    await db.commit()
    return {"cv_settings": 1, "cvs": saved}
