"""Copy old lessons and topics into the selected academic year (legacy ``saveCopyLesson``).

Preview first (``copy_old_lesson:view``), then apply (``copy_old_lesson:add``). Applying is
idempotent: lessons are matched by name (case-insensitive) in the target class-section and
subject; a matched lesson only receives the topics it does not have yet, so running the same
copy twice creates nothing the second time. Completion dates and lesson plans are not copied.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import audit
from app.core.deps import CurrentUser
from app.core.errors import Conflict, ValidationFailed
from app.modules.academic_years.models import AcademicYear
from app.modules.academics import service as academics_service
from app.modules.lesson_plan import common
from app.modules.lesson_plan.models import LessonPlanLesson, LessonPlanTopic
from app.modules.lesson_plan.schemas import (
    LessonCopyLesson,
    LessonCopyRequest,
    LessonCopyResult,
    LessonCopyTopic,
    LessonCopyYear,
)
from app.modules.lesson_plan.service import lessons_stmt


@dataclass
class _Plan:
    result: LessonCopyResult
    group_id: int | None
    # source lesson id -> existing target lesson (None = create)
    targets: dict[int, LessonPlanLesson | None] = field(default_factory=dict)


async def _topics(db: AsyncSession, lesson_ids: list[int]) -> dict[int, list[LessonPlanTopic]]:
    result: dict[int, list[LessonPlanTopic]] = {i: [] for i in lesson_ids}
    if not lesson_ids:
        return result
    stmt = (
        select(LessonPlanTopic)
        .where(LessonPlanTopic.lesson_id.in_(lesson_ids), LessonPlanTopic.deleted_at.is_(None))
        .order_by(LessonPlanTopic.sort_order, LessonPlanTopic.id)
    )
    for topic in (await db.execute(stmt)).scalars():
        result[topic.lesson_id].append(topic)
    return result


async def _plan(db: AsyncSession, target_year: AcademicYear, data: LessonCopyRequest) -> _Plan:
    source_year = await db.get(AcademicYear, data.source_academic_year_id)
    if source_year is None:
        message = "Unknown academic year"
        raise ValidationFailed(message, details={"source_academic_year_id": message})
    await academics_service.get_class_section_or_error(
        db, data.source_class_section_id, field="source_class_section_id"
    )
    target_cs = await academics_service.get_class_section_or_error(
        db, data.target_class_section_id, field="target_class_section_id"
    )
    group_id, _ = await common.check_subject(
        db, target_year.id, target_cs.id, data.target_subject_id
    )
    if (source_year.id, data.source_class_section_id, data.source_subject_id) == (
        target_year.id,
        target_cs.id,
        data.target_subject_id,
    ):
        message = "The source and the target are the same"
        raise ValidationFailed(message, details={"target_class_section_id": message})
    stmt = lessons_stmt(
        source_year.id,
        class_section_id=data.source_class_section_id,
        subject_id=data.source_subject_id,
    ).order_by(LessonPlanLesson.sort_order, LessonPlanLesson.name, LessonPlanLesson.id)
    sources = list((await db.execute(stmt)).scalars())
    if data.lesson_ids is not None:
        wanted = set(data.lesson_ids)
        unknown = wanted - {s.id for s in sources}
        if unknown:
            message = "Some lessons are not part of the source"
            raise ValidationFailed(message, details={"lesson_ids": sorted(unknown)})
        sources = [s for s in sources if s.id in wanted]
    target_stmt = lessons_stmt(
        target_year.id, class_section_id=target_cs.id, subject_id=data.target_subject_id
    )
    existing = {t.name.lower(): t for t in (await db.execute(target_stmt)).scalars()}
    source_topics = await _topics(db, [s.id for s in sources])
    target_topics = await _topics(db, [t.id for t in existing.values()])
    plan = _Plan(
        result=LessonCopyResult(
            applied=False,
            target_academic_year_id=target_year.id,
            lessons=[],
            lessons_to_create=0,
            topics_to_create=0,
        ),
        group_id=group_id,
    )
    for source in sources:
        target = existing.get(source.name.lower())
        have = {t.name.lower() for t in target_topics.get(target.id, [])} if target else set()
        topics = [
            LessonCopyTopic(name=t.name, action="skip" if t.name.lower() in have else "create")
            for t in source_topics[source.id]
        ]
        creating = sum(1 for t in topics if t.action == "create")
        action = "create" if target is None else ("merge" if creating else "skip")
        plan.result.lessons.append(
            LessonCopyLesson(
                source_lesson_id=source.id, name=source.name, action=action, topics=topics
            )
        )
        plan.result.lessons_to_create += 1 if target is None else 0
        plan.result.topics_to_create += creating
        plan.targets[source.id] = target
    return plan


async def years(db: AsyncSession) -> list[LessonCopyYear]:
    """Academic years to copy from (newest first)."""
    stmt = select(AcademicYear).order_by(AcademicYear.start_date.desc())
    return [
        LessonCopyYear(id=y.id, name=y.name, start_date=y.start_date, end_date=y.end_date)
        for y in (await db.execute(stmt)).scalars()
    ]


async def preview(
    db: AsyncSession, target_year: AcademicYear, data: LessonCopyRequest
) -> LessonCopyResult:
    return (await _plan(db, target_year, data)).result


async def apply(
    db: AsyncSession, actor: CurrentUser, target_year: AcademicYear, data: LessonCopyRequest
) -> LessonCopyResult:
    plan = await _plan(db, target_year, data)
    order_stmt = select(func.coalesce(func.max(LessonPlanLesson.sort_order), 0)).where(
        LessonPlanLesson.academic_year_id == target_year.id,
        LessonPlanLesson.class_section_id == data.target_class_section_id,
        LessonPlanLesson.subject_id == data.target_subject_id,
        LessonPlanLesson.deleted_at.is_(None),
    )
    next_order = int((await db.execute(order_stmt)).scalar_one()) + 1
    try:
        for item in plan.result.lessons:
            target = plan.targets[item.source_lesson_id]
            if target is None:
                target = LessonPlanLesson(
                    academic_year_id=target_year.id,
                    class_section_id=data.target_class_section_id,
                    subject_id=data.target_subject_id,
                    subject_group_id=plan.group_id,
                    name=item.name,
                    sort_order=next_order,
                    created_by_id=actor.id,
                )
                next_order += 1
                db.add(target)
                await db.flush()
            new_topics = [t for t in item.topics if t.action == "create"]
            if not new_topics:
                continue
            topic_order_stmt = select(func.coalesce(func.max(LessonPlanTopic.sort_order), 0)).where(
                LessonPlanTopic.lesson_id == target.id, LessonPlanTopic.deleted_at.is_(None)
            )
            topic_order = int((await db.execute(topic_order_stmt)).scalar_one()) + 1
            for offset, topic in enumerate(new_topics):
                db.add(
                    LessonPlanTopic(
                        lesson_id=target.id, name=topic.name, sort_order=topic_order + offset
                    )
                )
            await db.flush()
    except IntegrityError as exc:  # a concurrent copy created the same names
        raise Conflict(
            "The lessons changed meanwhile; preview again", code="copy_conflict"
        ) from exc
    await audit.record(
        db,
        actor,
        "copy",
        "lesson",
        None,
        {
            "source": {
                "academic_year_id": data.source_academic_year_id,
                "class_section_id": data.source_class_section_id,
                "subject_id": data.source_subject_id,
            },
            "target": {
                "academic_year_id": target_year.id,
                "class_section_id": data.target_class_section_id,
                "subject_id": data.target_subject_id,
            },
            "lessons_created": plan.result.lessons_to_create,
            "topics_created": plan.result.topics_to_create,
        },
    )
    await db.commit()
    return plan.result.model_copy(update={"applied": True})
