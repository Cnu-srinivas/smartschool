"""Lesson plan and syllabus status in the student / parent portal.

- ``lesson_plan`` portal feature: the plans of the student's class-section (a date range,
  default the current week), plan detail with attachments, and the comment thread; students
  and parents comment as themselves and can delete only their own comments;
- ``syllabus_status`` portal feature: lessons / topics completion of the class-section.
Ownership is checked first (404); plans are visible only to students of their class-section
in their academic year.
"""

from __future__ import annotations

from datetime import date, timedelta

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.deps import CurrentUser
from app.core.errors import NotFound
from app.core.ownership import ensure_student_access
from app.core.pagination import Page, PageParams, paginate
from app.modules.academic_years.models import AcademicYear
from app.modules.core_students.models import Enrollment
from app.modules.files.models import StoredFile
from app.modules.homework.common import enrollment_for
from app.modules.lesson_plan import common, entries, service
from app.modules.lesson_plan.models import LessonPlanComment, LessonPlanEntry
from app.modules.lesson_plan.schemas import (
    LessonPlanCommentCreate,
    LessonPlanCommentRead,
    PortalLessonPlanDetail,
    PortalLessonPlanEntry,
    SyllabusStatus,
)
from app.modules.portal import service as portal_service

FEATURE_PLAN = "lesson_plan"
FEATURE_SYLLABUS = "syllabus_status"
MODULE = "lesson_plan"


async def _enrollment(
    db: AsyncSession, current: CurrentUser, student_id: int, year: AcademicYear, feature: str
) -> Enrollment | None:
    await portal_service.ensure_feature(db, current, feature, MODULE)
    await ensure_student_access(db, current, student_id)
    return await enrollment_for(db, student_id, year.id)


def _entry(row: LessonPlanEntry, comments: int) -> PortalLessonPlanEntry:
    return PortalLessonPlanEntry(
        id=row.id,
        subject=common.subject_ref(row.subject),
        lesson_name=row.lesson.name,
        topic_name=row.topic.name,
        topic_completed_on=row.topic.completed_on,
        staff_name=row.staff.full_name if row.staff else None,
        plan_date=row.plan_date,
        time_from=row.time_from,
        time_to=row.time_to,
        sub_topic=row.sub_topic,
        teaching_method=row.teaching_method,
        general_objectives=row.general_objectives,
        previous_knowledge=row.previous_knowledge,
        comprehensive_questions=row.comprehensive_questions,
        presentation=row.presentation,
        lecture_video_url=row.lecture_video_url,
        lecture_video_embed_url=common.embed_url(row.lecture_video_url),
        attachments=[common.file_read(a.file) for a in row.attachments],
        comments_count=comments,
    )


async def list_plans(
    db: AsyncSession,
    current: CurrentUser,
    student_id: int,
    year: AcademicYear,
    params: PageParams,
    *,
    date_from: date | None,
    date_to: date | None,
    subject_id: int | None,
) -> Page[PortalLessonPlanEntry]:
    enrollment = await _enrollment(db, current, student_id, year, FEATURE_PLAN)
    if date_from is None and date_to is None:
        today = await common.today(db)
        date_from = today - timedelta(days=today.weekday())
        date_to = date_from + timedelta(days=6)
    entries.check_range(date_from, date_to)
    if enrollment is None:
        return Page[PortalLessonPlanEntry](items=[], total=0, page=params.page, size=params.size)
    stmt = entries.entries_stmt(
        year.id,
        class_section_id=enrollment.class_section_id,
        subject_id=subject_id,
        date_from=date_from,
        date_to=date_to,
    ).order_by(LessonPlanEntry.plan_date, LessonPlanEntry.time_from, LessonPlanEntry.id)
    rows, total = await paginate(db, stmt, params)
    counts = await entries.comment_counts(db, [r.id for r in rows])
    return Page[PortalLessonPlanEntry](
        items=[_entry(r, counts.get(r.id, 0)) for r in rows],
        total=total,
        page=params.page,
        size=params.size,
    )


async def _visible(
    db: AsyncSession, current: CurrentUser, student_id: int, entry_id: int
) -> LessonPlanEntry:
    await portal_service.ensure_feature(db, current, FEATURE_PLAN, MODULE)
    await ensure_student_access(db, current, student_id)
    entry = await db.get(LessonPlanEntry, entry_id)
    if entry is None or entry.deleted_at is not None:
        raise NotFound("Lesson plan not found")
    enrollment = await enrollment_for(db, student_id, entry.academic_year_id)
    if enrollment is None or enrollment.class_section_id != entry.class_section_id:
        raise NotFound("Lesson plan not found")
    return entry


async def read_plan(
    db: AsyncSession, current: CurrentUser, student_id: int, entry_id: int
) -> PortalLessonPlanDetail:
    entry = await _visible(db, current, student_id, entry_id)
    comments = list((await db.execute(entries.comments_stmt(entry.id))).scalars())
    base = _entry(entry, len(comments))
    return PortalLessonPlanDetail(
        **base.model_dump(),
        comments=await entries.comment_reads(db, comments, current.id),
    )


async def attachment(
    db: AsyncSession, current: CurrentUser, student_id: int, entry_id: int, file_id: int
) -> StoredFile:
    return entries.attachment_of(await _visible(db, current, student_id, entry_id), file_id)


async def add_comment(
    db: AsyncSession,
    current: CurrentUser,
    student_id: int,
    entry_id: int,
    data: LessonPlanCommentCreate,
) -> LessonPlanCommentRead:
    entry = await _visible(db, current, student_id, entry_id)
    return await entries.add_comment(db, current, entry, data, student_id=student_id)


async def delete_comment(
    db: AsyncSession, current: CurrentUser, student_id: int, entry_id: int, comment_id: int
) -> None:
    await _visible(db, current, student_id, entry_id)
    comment = await db.get(LessonPlanComment, comment_id)
    if comment is None or comment.entry_id != entry_id:
        raise NotFound("Comment not found")
    await entries.delete_comment(db, current, comment_id, own_only=True)


async def syllabus(
    db: AsyncSession, current: CurrentUser, student_id: int, year: AcademicYear
) -> SyllabusStatus | None:
    enrollment = await _enrollment(db, current, student_id, year, FEATURE_SYLLABUS)
    if enrollment is None:
        return None
    return await service.syllabus_status(db, year, enrollment.class_section_id, None)
