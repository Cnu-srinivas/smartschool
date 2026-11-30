"""Syllabus status report and teacher syllabus status report (JSON or CSV).

- Syllabus status (legacy ``report/lesson_plan``): per subject of a class-section, lessons,
  topics, completed topics and completion % (completed / topics x 100, two decimals).
- Teacher syllabus status (legacy ``report/teachersyllabusstatus``): per teacher, class-section
  and subject, the number of lesson plans, distinct topics planned, the subject's topics and
  completed topics, completion % and the last plan date (optionally within a date range).
"""

from __future__ import annotations

from datetime import date

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.academic_years.models import AcademicYear
from app.modules.academics import service as academics_service
from app.modules.core_academics.models import ClassSection, Subject
from app.modules.core_staff.models import Staff
from app.modules.lesson_plan import common, entries, service
from app.modules.lesson_plan.models import LessonPlanEntry, LessonPlanLesson, LessonPlanTopic
from app.modules.lesson_plan.schemas import (
    SyllabusReport,
    SyllabusReportRow,
    TeacherSyllabusReport,
    TeacherSyllabusRow,
)

SYLLABUS_HEADERS = ("Subject", "Lessons", "Topics", "Completed", "Completion %")
SYLLABUS_TOPIC_HEADERS = ("Subject", "Lesson", "Topic", "Status", "Completed on")
TEACHER_HEADERS = (
    "Teacher", "Class", "Subject", "Plans", "Topics planned", "Topics", "Completed",
    "Completion %", "Last plan",
)  # fmt: skip


async def syllabus_report(
    db: AsyncSession, year: AcademicYear, cs_id: int, subject_id: int | None
) -> SyllabusReport:
    status = await service.syllabus_status(db, year, cs_id, subject_id)
    return SyllabusReport(
        academic_year_id=year.id,
        class_section=status.class_section,
        rows=[
            SyllabusReportRow(
                subject_id=s.subject.id,
                subject_name=s.subject.name,
                lessons=s.lessons_total,
                topics=s.topics_total,
                completed=s.topics_completed,
                percentage=s.percentage,
            )
            for s in status.subjects
        ],
        detail=status.subjects,
    )


def syllabus_csv_rows(report: SyllabusReport, *, topics: bool) -> list[list[object]]:
    if not topics:
        return [
            [r.subject_name, r.lessons, r.topics, r.completed, r.percentage] for r in report.rows
        ]
    return [
        [
            subject.subject.name,
            lesson.name,
            topic.name,
            "completed" if topic.is_completed else "pending",
            topic.completed_on,
        ]
        for subject in report.detail
        for lesson in subject.lessons
        for topic in lesson.topics
    ]


async def teacher_report(
    db: AsyncSession,
    year: AcademicYear,
    *,
    class_section_id: int | None,
    subject_id: int | None,
    staff_id: int | None,
    date_from: date | None,
    date_to: date | None,
) -> TeacherSyllabusReport:
    entries.check_range(date_from, date_to)
    plan_stmt = (
        select(
            LessonPlanEntry.staff_id,
            LessonPlanEntry.class_section_id,
            LessonPlanEntry.subject_id,
            func.count(),
            func.count(func.distinct(LessonPlanEntry.topic_id)),
            func.max(LessonPlanEntry.plan_date),
        )
        .join(LessonPlanTopic, LessonPlanTopic.id == LessonPlanEntry.topic_id)
        .where(
            LessonPlanEntry.deleted_at.is_(None),
            LessonPlanTopic.deleted_at.is_(None),
            LessonPlanEntry.academic_year_id == year.id,
        )
        .group_by(
            LessonPlanEntry.staff_id, LessonPlanEntry.class_section_id, LessonPlanEntry.subject_id
        )
    )
    for column, value in (
        (LessonPlanEntry.class_section_id, class_section_id),
        (LessonPlanEntry.subject_id, subject_id),
        (LessonPlanEntry.staff_id, staff_id),
    ):
        if value is not None:
            plan_stmt = plan_stmt.where(column == value)
    if date_from is not None:
        plan_stmt = plan_stmt.where(LessonPlanEntry.plan_date >= date_from)
    if date_to is not None:
        plan_stmt = plan_stmt.where(LessonPlanEntry.plan_date <= date_to)
    groups = list((await db.execute(plan_stmt)).all())
    scopes = {(cs, subj) for _, cs, subj, *_ in groups}
    totals: dict[tuple[int, int], tuple[int, int]] = {}
    if scopes:
        topic_stmt = (
            select(
                LessonPlanLesson.class_section_id,
                LessonPlanLesson.subject_id,
                func.count(),
                func.count().filter(LessonPlanTopic.completed_on.is_not(None)),
            )
            .join(LessonPlanLesson, LessonPlanLesson.id == LessonPlanTopic.lesson_id)
            .where(
                LessonPlanTopic.deleted_at.is_(None),
                LessonPlanLesson.deleted_at.is_(None),
                LessonPlanLesson.academic_year_id == year.id,
            )
            .group_by(LessonPlanLesson.class_section_id, LessonPlanLesson.subject_id)
        )
        totals = {
            (cs, subj): (int(n), int(done))
            for cs, subj, n, done in (await db.execute(topic_stmt)).all()
        }
    staff_ids = {sid for sid, *_ in groups if sid is not None}
    staff = (
        {
            s.id: s
            for s in (await db.execute(select(Staff).where(Staff.id.in_(staff_ids)))).scalars()
        }
        if staff_ids
        else {}
    )
    cs_ids = {cs for _, cs, *_ in groups}
    sections: dict[int, ClassSection] = {}
    for cs_id in cs_ids:
        sections[cs_id] = await academics_service.get_class_section_or_error(db, cs_id)
    subject_ids = {subj for _, _, subj, *_ in groups}
    subjects = (
        {
            s.id: s
            for s in (
                await db.execute(select(Subject).where(Subject.id.in_(subject_ids)))
            ).scalars()
        }
        if subject_ids
        else {}
    )
    rows: list[TeacherSyllabusRow] = []
    for sid, cs_id, subj_id, plans, planned, last in groups:
        total, done = totals.get((cs_id, subj_id), (0, 0))
        teacher = staff.get(sid) if sid is not None else None
        rows.append(
            TeacherSyllabusRow(
                staff_id=sid,
                staff_name=teacher.full_name if teacher else None,
                class_section_id=cs_id,
                class_section=sections[cs_id].label,
                subject_id=subj_id,
                subject_name=subjects[subj_id].name,
                plans=int(plans),
                topics_planned=int(planned),
                topics_total=total,
                topics_completed=done,
                percentage=common.rate(done, total),
                last_plan_date=last,
            )
        )
    rows.sort(key=lambda r: ((r.staff_name or "~").lower(), r.class_section, r.subject_name))
    return TeacherSyllabusReport(academic_year_id=year.id, rows=rows)


def teacher_csv_rows(report: TeacherSyllabusReport) -> list[list[object]]:
    return [
        [
            r.staff_name or "", r.class_section, r.subject_name, r.plans, r.topics_planned,
            r.topics_total, r.topics_completed, r.percentage, r.last_plan_date,
        ]
        for r in report.rows
    ]  # fmt: skip
