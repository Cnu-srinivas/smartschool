"""Lesson plan: lessons/topics for Class 5-A and 9-A, plan entries on timetable periods for
the last two weeks and next week, syllabus completion and comments."""

from __future__ import annotations

from datetime import time, timedelta

from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.lesson_plan import entries, portal_service
from app.modules.lesson_plan import service as svc
from app.modules.lesson_plan.models import LessonPlanEntry
from app.modules.lesson_plan.schemas import (
    LessonCreate,
    LessonPlanCommentCreate,
    LessonPlanEntryCreate,
    TopicCreate,
    TopicStatusUpdate,
)
from app.seeds.demo.context import DemoContext
from app.seeds.demo.extended._common import (
    actor_for,
    admin_actor,
    current_year,
    has_user,
    student_login,
)
from app.seeds.demo.extended._people import demo_student_id, pupil_of, pupils

LESSONS = {
    "default": [
        ("Introduction", ["Overview and key terms", "Warm-up activity", "Diagnostic quiz"]),
        ("Core concepts", ["Concept explanation", "Worked examples", "Guided practice"]),
        ("Applications", ["Real-life problems", "Group activity", "Chapter test"]),
    ],
    "Mathematics": [
        (
            "Number systems",
            ["Natural and whole numbers", "Integers on the number line", "Rational numbers"],
        ),
        (
            "Algebraic expressions",
            ["Terms and coefficients", "Like and unlike terms", "Simplification"],
        ),
        ("Geometry basics", ["Lines and angles", "Triangles", "Properties of quadrilaterals"]),
    ],
    "Science": [
        ("Matter around us", ["States of matter", "Changes of state", "Mixtures and separation"]),
        ("Living world", ["Cells", "Tissues", "Classification"]),
        ("Motion and force", ["Distance and displacement", "Speed and velocity", "Newton's laws"]),
    ],
    "English": [
        ("Prose", ["Reading comprehension", "Vocabulary in context", "Summary writing"]),
        ("Poetry", ["Reading aloud", "Figures of speech", "Theme and tone"]),
        ("Grammar", ["Tenses", "Active and passive voice", "Reported speech"]),
    ],
}


async def seed_lesson_plan(db: AsyncSession, ctx: DemoContext) -> dict[str, int]:
    year = await current_year(db, ctx)
    teacher = (
        await actor_for(db, ctx.user("demo.teacher").user_id)
        if has_user(ctx, "demo.teacher")
        else await admin_actor(db, ctx)
    )
    rows = await pupils(db, ctx)
    demo_sid = demo_student_id(ctx)
    demo_pupil = pupil_of(rows, demo_sid) if demo_sid else None
    targets = [
        ctx.class_section_ids[k]
        for k in (("Class 5", "A"), ("Class 9", "A"))
        if k in ctx.class_section_ids
    ]
    if demo_pupil and demo_pupil.class_section_id not in targets:
        targets.append(demo_pupil.class_section_id)

    counts = dict.fromkeys(("lessons", "topics", "entries", "completed_topics", "comments"), 0)
    window = [ctx.today + timedelta(days=d) for d in range(-14, 8)]
    window = [d for d in window if d.weekday() < 5 and year.start_date <= d <= year.end_date]
    demo_entries: list[int] = []
    for cs_id in targets:
        options = await svc.subject_options(db, year.id, cs_id)
        topics_by_subject: dict[int, list[int]] = {}
        for subject in options[:5]:
            plan = LESSONS.get(subject.name, LESSONS["default"])
            lessons = await svc.create_lessons(
                db,
                teacher,
                year,
                LessonCreate(
                    class_section_id=cs_id, subject_id=subject.id, names=[n for n, _ in plan]
                ),
            )
            counts["lessons"] += len(lessons)
            ids: list[int] = []
            for lesson, (_, topic_names) in zip(lessons, plan, strict=True):
                topics = await svc.create_topics(
                    db, teacher, TopicCreate(lesson_id=lesson.id, names=topic_names)
                )
                ids += [t.id for t in topics]
                counts["topics"] += len(topics)
            topics_by_subject[subject.id] = ids

        periods = await svc.periods(db, year, class_section_id=cs_id, staff_id=None, on=None)
        cursor = dict.fromkeys(topics_by_subject, 0)
        completed: set[int] = set()
        for day in window:
            todays = sorted(
                (
                    p
                    for p in periods
                    if p.day_of_week == day.weekday() and p.subject.id in topics_by_subject
                ),
                key=lambda p: p.start_time,
            )[:3]
            slots: list[tuple[int | None, int, time | None, time | None]]
            if todays:
                slots = [(p.id, p.subject.id, None, None) for p in todays]
            else:  # no timetable for this class: plan the first two subjects at fixed times
                first = list(topics_by_subject)[:2]
                slots = [
                    (None, sid, time(9 + i, 0), time(9 + i, 40)) for i, sid in enumerate(first)
                ]
            for period_id, subject_id, t_from, t_to in slots:
                topic_ids = topics_by_subject[subject_id]
                topic_id = topic_ids[cursor[subject_id] % len(topic_ids)]
                cursor[subject_id] += 1
                entry = await entries.create_entry(
                    db,
                    teacher,
                    LessonPlanEntryCreate(
                        topic_id=topic_id,
                        plan_date=day,
                        timetable_entry_id=period_id,
                        time_from=t_from,
                        time_to=t_to,
                        staff_id=None if period_id else teacher.user.staff_id,
                        sub_topic="Recap of the previous class, then new material",
                        teaching_method="<p>Lecture, discussion and board work</p>",
                        general_objectives="<p>Students can explain the topic.</p>",
                        previous_knowledge="<p>Previous chapter</p>",
                        comprehensive_questions="<ol><li>Define it.</li><li>An example?</li></ol>",
                        lecture_video_url="https://www.youtube.com/watch?v=dQw4w9WgXcQ"
                        if counts["entries"] % 5 == 0
                        else None,
                    ),
                )
                counts["entries"] += 1
                if demo_pupil and cs_id == demo_pupil.class_section_id and day <= ctx.today:
                    demo_entries.append(entry.id)
                # Syllabus progress: topics taught at least 3 days ago are marked complete
                # for the first subjects only, so the status shows partial percentages.
                subject_rank = list(topics_by_subject).index(subject_id)
                if (
                    day <= ctx.today - timedelta(days=3)
                    and subject_rank < 3
                    and topic_id not in completed
                ):
                    await svc.set_topic_status(
                        db, teacher, topic_id, TopicStatusUpdate(completed_on=day)
                    )
                    completed.add(topic_id)
                    counts["completed_topics"] += 1

    # Comments: teacher notes, a student question and a parent remark on demo.student's plans.
    for i, entry_id in enumerate(demo_entries[-4:]):
        model = await db.get(LessonPlanEntry, entry_id)
        if model is None:
            continue
        await entries.add_comment(
            db,
            teacher,
            model,
            LessonPlanCommentCreate(message="Homework for this topic is on the portal."),
        )
        counts["comments"] += 1
        if demo_sid and i % 2 == 0:
            login = await student_login(db, demo_sid)
            if login is not None:
                await portal_service.add_comment(
                    db,
                    login,
                    demo_sid,
                    entry_id,
                    LessonPlanCommentCreate(message="Could we get one more worked example?"),
                )
                counts["comments"] += 1
        if demo_sid and i == 1 and has_user(ctx, "demo.parent"):
            parent = await actor_for(db, ctx.user("demo.parent").user_id)
            await portal_service.add_comment(
                db,
                parent,
                demo_sid,
                entry_id,
                LessonPlanCommentCreate(message="Thank you - we revised this at home."),
            )
            counts["comments"] += 1
    await db.commit()
    return counts
