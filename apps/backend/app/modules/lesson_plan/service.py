"""Lessons, topics, syllabus status and the lookups used by the lesson plan pages.

Rules (docs/23 §2; fixes ACA-27):
- a lesson belongs to one academic year, class-section and subject (the subject must be
  taught in the class-section); names are unique per scope, case-insensitively;
- several lessons (or topics) can be created at once; duplicates give 409 ``name_taken``;
- a lesson with topics, or a topic with lesson plans, cannot be deleted (409 ``in_use``);
- syllabus status: a topic is completed when it has a completion date (today or earlier,
  inside the academic year); clearing the date marks it pending again
  (``syllabus_status:edit``). Completion % = completed topics / topics x 100 (2 dp).
"""

from __future__ import annotations

from collections import defaultdict
from datetime import date
from typing import Any

from sqlalchemy import Select, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import audit
from app.core.deps import CurrentUser
from app.core.errors import Conflict, ValidationFailed
from app.core.pagination import Page, PageParams, apply_sort, like_pattern, paginate
from app.modules.academic_years.models import AcademicYear
from app.modules.academics import service as academics_service
from app.modules.academics.schemas import StaffOption
from app.modules.lesson_plan import common
from app.modules.lesson_plan.models import LessonPlanEntry, LessonPlanLesson, LessonPlanTopic
from app.modules.lesson_plan.schemas import (
    LessonCreate,
    LessonPlanPeriod,
    LessonPlanSubjectOption,
    LessonRead,
    LessonUpdate,
    SyllabusLesson,
    SyllabusStatus,
    SyllabusSubject,
    SyllabusTopic,
    TopicCreate,
    TopicRead,
    TopicStatusUpdate,
    TopicUpdate,
)

LESSON_SORT = {
    "name": LessonPlanLesson.name,
    "sort_order": LessonPlanLesson.sort_order,
    "created_at": LessonPlanLesson.created_at,
    "id": LessonPlanLesson.id,
}
TOPIC_SORT = {
    "name": LessonPlanTopic.name,
    "sort_order": LessonPlanTopic.sort_order,
    "completed_on": LessonPlanTopic.completed_on,
    "created_at": LessonPlanTopic.created_at,
    "id": LessonPlanTopic.id,
}


# =========================================================================================
# Lookups
# =========================================================================================


async def subject_options(
    db: AsyncSession, year_id: int, cs_id: int
) -> list[LessonPlanSubjectOption]:
    await academics_service.get_class_section_or_error(db, cs_id, not_found=True)
    _, subjects = await academics_service.offered_subjects(db, year_id, cs_id)
    return [LessonPlanSubjectOption(id=s.id, name=s.name, code=s.code) for s in subjects]


async def staff_options(db: AsyncSession, params: PageParams) -> Page[StaffOption]:
    return await academics_service.list_staff_options(db, params, include_inactive=False)


async def periods(
    db: AsyncSession,
    year: AcademicYear,
    *,
    class_section_id: int | None,
    staff_id: int | None,
    on: date | None,
) -> list[LessonPlanPeriod]:
    if class_section_id is None and staff_id is None:
        message = "Choose a class section or a teacher"
        raise ValidationFailed(message, details={"class_section_id": message})
    if class_section_id is not None:
        rows = await academics_service.class_timetable_entries(db, year.id, class_section_id)
        if staff_id is not None:
            rows = [r for r in rows if r.staff_id == staff_id]
    else:
        assert staff_id is not None  # noqa: S101 - checked above
        rows = await academics_service.staff_timetable_entries(db, year.id, staff_id)
    if on is not None:
        rows = [r for r in rows if r.day_of_week == on.weekday()]
    return [
        LessonPlanPeriod(
            id=r.id,
            class_section=common.cs_ref(r.class_section),
            day_of_week=r.day_of_week,
            start_time=r.start_time,
            end_time=r.end_time,
            subject=common.subject_ref(r.subject),
            staff=common.staff_ref(r.staff),
            room=r.room,
        )
        for r in rows
    ]


# =========================================================================================
# Lessons
# =========================================================================================


async def lesson_reads(db: AsyncSession, rows: list[LessonPlanLesson]) -> list[LessonRead]:
    counts = await common.topic_counts(db, [r.id for r in rows])
    return [
        LessonRead(
            id=r.id,
            academic_year_id=r.academic_year_id,
            class_section=common.cs_ref(r.class_section),
            subject=common.subject_ref(r.subject),
            subject_group_id=r.subject_group_id,
            name=r.name,
            sort_order=r.sort_order,
            topics_total=counts.get(r.id, (0, 0))[0],
            topics_completed=counts.get(r.id, (0, 0))[1],
            created_at=r.created_at,
            updated_at=r.updated_at,
        )
        for r in rows
    ]


def lessons_stmt(
    year_id: int,
    *,
    search: str | None = None,
    class_section_id: int | None = None,
    subject_id: int | None = None,
) -> Select[Any]:
    stmt = select(LessonPlanLesson).where(
        LessonPlanLesson.deleted_at.is_(None), LessonPlanLesson.academic_year_id == year_id
    )
    if search:
        stmt = stmt.where(LessonPlanLesson.name.ilike(like_pattern(search), escape="\\"))
    if class_section_id is not None:
        stmt = stmt.where(LessonPlanLesson.class_section_id == class_section_id)
    if subject_id is not None:
        stmt = stmt.where(LessonPlanLesson.subject_id == subject_id)
    return stmt


async def list_lessons(
    db: AsyncSession,
    year: AcademicYear,
    params: PageParams,
    *,
    class_section_id: int | None,
    subject_id: int | None,
) -> Page[LessonRead]:
    stmt = lessons_stmt(
        year.id, search=params.search, class_section_id=class_section_id, subject_id=subject_id
    )
    stmt = apply_sort(
        stmt,
        params.sort,
        LESSON_SORT,
        [
            LessonPlanLesson.class_section_id,
            LessonPlanLesson.subject_id,
            LessonPlanLesson.sort_order,
            LessonPlanLesson.name,
            LessonPlanLesson.id,
        ],
    )
    rows, total = await paginate(db, stmt, params)
    return Page[LessonRead](
        items=await lesson_reads(db, rows), total=total, page=params.page, size=params.size
    )


async def _taken_lesson_names(
    db: AsyncSession,
    year_id: int,
    cs_id: int,
    subject_id: int,
    names: list[str],
    exclude_id: int | None = None,
) -> list[str]:
    lowered = [n.lower() for n in names]
    stmt = lessons_stmt(year_id, class_section_id=cs_id, subject_id=subject_id).where(
        func.lower(LessonPlanLesson.name).in_(lowered)
    )
    if exclude_id is not None:
        stmt = stmt.where(LessonPlanLesson.id != exclude_id)
    return [r.name for r in (await db.execute(stmt)).scalars()]


async def create_lessons(
    db: AsyncSession, actor: CurrentUser, year: AcademicYear, data: LessonCreate
) -> list[LessonRead]:
    cs = await common.class_section_or_422(db, data.class_section_id)
    group_id, subject = await common.check_subject(db, year.id, cs.id, data.subject_id)
    taken = await _taken_lesson_names(db, year.id, cs.id, subject.id, data.names)
    if taken:
        raise Conflict(
            "A lesson with this name already exists", code="name_taken", details={"names": taken}
        )
    order_stmt = select(func.coalesce(func.max(LessonPlanLesson.sort_order), 0)).where(
        LessonPlanLesson.academic_year_id == year.id,
        LessonPlanLesson.class_section_id == cs.id,
        LessonPlanLesson.subject_id == subject.id,
        LessonPlanLesson.deleted_at.is_(None),
    )
    next_order = int((await db.execute(order_stmt)).scalar_one()) + 1
    created: list[LessonPlanLesson] = []
    for offset, name in enumerate(data.names):
        lesson = LessonPlanLesson(
            academic_year_id=year.id,
            class_section_id=cs.id,
            subject_id=subject.id,
            subject_group_id=group_id,
            name=name,
            sort_order=next_order + offset,
            created_by_id=actor.id,
        )
        db.add(lesson)
        created.append(lesson)
    await db.flush()
    for lesson in created:
        await db.refresh(lesson, attribute_names=["class_section", "subject"])
        await audit.record(
            db,
            actor,
            "create",
            "lesson",
            lesson.id,
            {"name": lesson.name, "class_section_id": cs.id, "subject_id": subject.id},
        )
    await db.commit()
    return await lesson_reads(db, created)


async def update_lesson(
    db: AsyncSession, actor: CurrentUser, lesson_id: int, data: LessonUpdate
) -> LessonRead:
    lesson = await common.lesson_or_404(db, lesson_id)
    before = audit.snapshot(lesson, ["name", "sort_order"])
    if data.name is not None and data.name.lower() != lesson.name.lower():
        taken = await _taken_lesson_names(
            db,
            lesson.academic_year_id,
            lesson.class_section_id,
            lesson.subject_id,
            [data.name],
            exclude_id=lesson.id,
        )
        if taken:
            raise Conflict("A lesson with this name already exists", code="name_taken")
    if data.name is not None:
        lesson.name = data.name
    if data.sort_order is not None:
        lesson.sort_order = data.sort_order
    await audit.record(
        db,
        actor,
        "update",
        "lesson",
        lesson.id,
        audit.diff(before, audit.snapshot(lesson, ["name", "sort_order"])),
    )
    await db.commit()
    return (await lesson_reads(db, [lesson]))[0]


async def delete_lesson(db: AsyncSession, actor: CurrentUser, lesson_id: int) -> None:
    lesson = await common.lesson_or_404(db, lesson_id)
    has_topics = (
        await db.execute(
            select(LessonPlanTopic.id)
            .where(LessonPlanTopic.lesson_id == lesson.id, LessonPlanTopic.deleted_at.is_(None))
            .limit(1)
        )
    ).first()
    if has_topics is not None:
        raise Conflict("Delete the lesson's topics first", code="in_use")
    lesson.soft_delete()
    await audit.record(db, actor, "delete", "lesson", lesson.id, {"name": lesson.name})
    await db.commit()


# =========================================================================================
# Topics
# =========================================================================================


def topic_read(topic: LessonPlanTopic) -> TopicRead:
    lesson = topic.lesson
    return TopicRead(
        id=topic.id,
        lesson_id=lesson.id,
        lesson_name=lesson.name,
        class_section=common.cs_ref(lesson.class_section),
        subject=common.subject_ref(lesson.subject),
        name=topic.name,
        sort_order=topic.sort_order,
        is_completed=topic.completed_on is not None,
        completed_on=topic.completed_on,
        created_at=topic.created_at,
        updated_at=topic.updated_at,
    )


async def list_topics(
    db: AsyncSession,
    year: AcademicYear,
    params: PageParams,
    *,
    lesson_id: int | None,
    class_section_id: int | None,
    subject_id: int | None,
    completed: bool | None,
) -> Page[TopicRead]:
    stmt = (
        select(LessonPlanTopic)
        .join(LessonPlanLesson, LessonPlanLesson.id == LessonPlanTopic.lesson_id)
        .where(
            LessonPlanTopic.deleted_at.is_(None),
            LessonPlanLesson.deleted_at.is_(None),
            LessonPlanLesson.academic_year_id == year.id,
        )
    )
    if params.search:
        stmt = stmt.where(LessonPlanTopic.name.ilike(like_pattern(params.search), escape="\\"))
    if lesson_id is not None:
        stmt = stmt.where(LessonPlanTopic.lesson_id == lesson_id)
    if class_section_id is not None:
        stmt = stmt.where(LessonPlanLesson.class_section_id == class_section_id)
    if subject_id is not None:
        stmt = stmt.where(LessonPlanLesson.subject_id == subject_id)
    if completed is True:
        stmt = stmt.where(LessonPlanTopic.completed_on.is_not(None))
    elif completed is False:
        stmt = stmt.where(LessonPlanTopic.completed_on.is_(None))
    stmt = apply_sort(
        stmt,
        params.sort,
        TOPIC_SORT,
        [
            LessonPlanLesson.sort_order,
            LessonPlanLesson.id,
            LessonPlanTopic.sort_order,
            LessonPlanTopic.id,
        ],
    )
    rows, total = await paginate(db, stmt, params)
    return Page[TopicRead](
        items=[topic_read(t) for t in rows], total=total, page=params.page, size=params.size
    )


async def _taken_topic_names(
    db: AsyncSession, lesson_id: int, names: list[str], exclude_id: int | None = None
) -> list[str]:
    stmt = select(LessonPlanTopic.name).where(
        LessonPlanTopic.lesson_id == lesson_id,
        LessonPlanTopic.deleted_at.is_(None),
        func.lower(LessonPlanTopic.name).in_([n.lower() for n in names]),
    )
    if exclude_id is not None:
        stmt = stmt.where(LessonPlanTopic.id != exclude_id)
    return list((await db.execute(stmt)).scalars())


async def create_topics(db: AsyncSession, actor: CurrentUser, data: TopicCreate) -> list[TopicRead]:
    lesson = await common.lesson_or_404(db, data.lesson_id)
    taken = await _taken_topic_names(db, lesson.id, data.names)
    if taken:
        raise Conflict(
            "A topic with this name already exists", code="name_taken", details={"names": taken}
        )
    order_stmt = select(func.coalesce(func.max(LessonPlanTopic.sort_order), 0)).where(
        LessonPlanTopic.lesson_id == lesson.id, LessonPlanTopic.deleted_at.is_(None)
    )
    next_order = int((await db.execute(order_stmt)).scalar_one()) + 1
    created: list[LessonPlanTopic] = []
    for offset, name in enumerate(data.names):
        topic = LessonPlanTopic(lesson_id=lesson.id, name=name, sort_order=next_order + offset)
        db.add(topic)
        created.append(topic)
    await db.flush()
    for topic in created:
        await db.refresh(topic, attribute_names=["lesson"])
        await audit.record(
            db, actor, "create", "topic", topic.id, {"name": topic.name, "lesson_id": lesson.id}
        )
    await db.commit()
    return [topic_read(t) for t in created]


async def update_topic(
    db: AsyncSession, actor: CurrentUser, topic_id: int, data: TopicUpdate
) -> TopicRead:
    topic = await common.topic_or_404(db, topic_id)
    before = audit.snapshot(topic, ["name", "sort_order"])
    renamed = data.name is not None and data.name.lower() != topic.name.lower()
    if renamed and await _taken_topic_names(
        db, topic.lesson_id, [str(data.name)], exclude_id=topic.id
    ):
        raise Conflict("A topic with this name already exists", code="name_taken")
    if data.name is not None:
        topic.name = data.name
    if data.sort_order is not None:
        topic.sort_order = data.sort_order
    await audit.record(
        db,
        actor,
        "update",
        "topic",
        topic.id,
        audit.diff(before, audit.snapshot(topic, ["name", "sort_order"])),
    )
    await db.commit()
    return topic_read(topic)


async def delete_topic(db: AsyncSession, actor: CurrentUser, topic_id: int) -> None:
    topic = await common.topic_or_404(db, topic_id)
    used = (
        await db.execute(
            select(LessonPlanEntry.id)
            .where(LessonPlanEntry.topic_id == topic.id, LessonPlanEntry.deleted_at.is_(None))
            .limit(1)
        )
    ).first()
    if used is not None:
        raise Conflict("This topic has lesson plans and cannot be deleted", code="in_use")
    topic.soft_delete()
    await audit.record(db, actor, "delete", "topic", topic.id, {"name": topic.name})
    await db.commit()


async def set_topic_status(
    db: AsyncSession, actor: CurrentUser, topic_id: int, data: TopicStatusUpdate
) -> TopicRead:
    topic = await common.topic_or_404(db, topic_id)
    if data.completed_on is not None:
        year = await db.get(AcademicYear, topic.lesson.academic_year_id)
        today = await common.today(db)
        if data.completed_on > today or (
            year is not None and not year.start_date <= data.completed_on <= year.end_date
        ):
            message = "The completion date must be today or earlier, inside the academic year"
            raise ValidationFailed(message, details={"completed_on": message})
    before = topic.completed_on
    topic.completed_on = data.completed_on
    topic.completed_by_id = actor.id if data.completed_on is not None else None
    await audit.record(
        db,
        actor,
        "update_status",
        "topic",
        topic.id,
        {"completed_on": {"from": before, "to": topic.completed_on}},
    )
    await db.commit()
    return topic_read(topic)


# =========================================================================================
# Syllabus status
# =========================================================================================


async def build_syllabus(
    db: AsyncSession, year_id: int, cs_id: int, subject_id: int | None = None
) -> list[SyllabusSubject]:
    """Lessons and topics with completion, grouped by subject (subjects in name order)."""
    lessons = list(
        (
            await db.execute(
                lessons_stmt(year_id, class_section_id=cs_id, subject_id=subject_id).order_by(
                    LessonPlanLesson.sort_order, LessonPlanLesson.name, LessonPlanLesson.id
                )
            )
        ).scalars()
    )
    topics_by_lesson: dict[int, list[LessonPlanTopic]] = defaultdict(list)
    if lessons:
        topic_stmt = (
            select(LessonPlanTopic)
            .where(
                LessonPlanTopic.lesson_id.in_([lesson.id for lesson in lessons]),
                LessonPlanTopic.deleted_at.is_(None),
            )
            .order_by(LessonPlanTopic.sort_order, LessonPlanTopic.id)
        )
        for topic in (await db.execute(topic_stmt)).scalars():
            topics_by_lesson[topic.lesson_id].append(topic)
    by_subject: dict[int, list[LessonPlanLesson]] = defaultdict(list)
    for lesson in lessons:
        by_subject[lesson.subject_id].append(lesson)
    result: list[SyllabusSubject] = []
    for group in by_subject.values():
        subject = group[0].subject
        syllabus_lessons: list[SyllabusLesson] = []
        for lesson in group:
            topics = topics_by_lesson.get(lesson.id, [])
            done = sum(1 for t in topics if t.completed_on is not None)
            syllabus_lessons.append(
                SyllabusLesson(
                    id=lesson.id,
                    name=lesson.name,
                    topics_total=len(topics),
                    topics_completed=done,
                    percentage=common.rate(done, len(topics)),
                    topics=[
                        SyllabusTopic(
                            id=t.id,
                            name=t.name,
                            is_completed=t.completed_on is not None,
                            completed_on=t.completed_on,
                        )
                        for t in topics
                    ],
                )
            )
        total = sum(sl.topics_total for sl in syllabus_lessons)
        completed = sum(sl.topics_completed for sl in syllabus_lessons)
        result.append(
            SyllabusSubject(
                subject=common.subject_ref(subject),
                lessons_total=len(syllabus_lessons),
                topics_total=total,
                topics_completed=completed,
                percentage=common.rate(completed, total),
                lessons=syllabus_lessons,
            )
        )
    return sorted(result, key=lambda s: s.subject.name.lower())


async def syllabus_status(
    db: AsyncSession, year: AcademicYear, cs_id: int, subject_id: int | None
) -> SyllabusStatus:
    cs = await academics_service.get_class_section_or_error(db, cs_id, not_found=True)
    return SyllabusStatus(
        academic_year_id=year.id,
        class_section=common.cs_ref(cs),
        subjects=await build_syllabus(db, year.id, cs.id, subject_id),
    )
