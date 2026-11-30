"""Sections, classes, class-sections, subjects and one subject group per class."""

from __future__ import annotations

from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.academics import service as academics_service
from app.modules.academics.schemas import (
    ClassCreate,
    SectionCreate,
    SubjectCreate,
    SubjectGroupCreate,
)
from app.seeds.demo.context import DemoContext
from app.seeds.demo.core import plan
from app.seeds.demo.core._common import current_year, superadmin_actor


async def seed_academics(db: AsyncSession, ctx: DemoContext) -> dict[str, int]:
    actor = await superadmin_actor(db, ctx)
    year = await current_year(db, ctx)
    for name in ("A", "B"):
        section = await academics_service.create_section(db, actor, SectionCreate(name=name))
        ctx.section_ids[name] = section.id
    for order, class_name in enumerate(plan.CLASSES, start=1):
        klass = await academics_service.create_class(
            db,
            actor,
            ClassCreate(
                name=class_name,
                sort_order=order * 10,
                section_ids=[ctx.section_ids[s] for s in plan.sections_of(class_name)],
            ),
        )
        ctx.class_ids[class_name] = klass.id
        for link in klass.sections:
            ctx.class_section_ids[(class_name, link.name)] = link.class_section_id
    for name, (code, kind) in plan.SUBJECTS.items():
        subject = await academics_service.create_subject(
            db, actor, SubjectCreate(name=name, code=code, type=kind)
        )
        ctx.subject_ids[name] = subject.id

    groups = 0
    for class_name in plan.CLASSES:
        cs_ids = [ctx.class_section_ids[(class_name, s)] for s in plan.sections_of(class_name)]
        group = await academics_service.create_subject_group(
            db,
            actor,
            year,
            SubjectGroupCreate(
                name=f"{class_name} Subjects",
                description=f"Subjects taught in {class_name} ({year.name})",
                subject_ids=[ctx.subject_ids[s] for s in plan.class_subjects(class_name)],
                class_section_ids=cs_ids,
            ),
        )
        ctx.refs[f"subject_group.{class_name}"] = group.id
        groups += 1
    return {
        "classes": len(ctx.class_ids),
        "sections": len(ctx.section_ids),
        "class_sections": len(ctx.class_section_ids),
        "subjects": len(ctx.subject_ids),
        "subject_groups": groups,
    }
