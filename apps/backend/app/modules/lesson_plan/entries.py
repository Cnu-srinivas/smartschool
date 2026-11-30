"""Lesson plan entries (legacy ``subject_syllabus``) and their comment threads.

Rules (docs/23 §2.3, quirk #2; fixes ACA-27):
- an entry plans one topic on a date inside the lesson's academic year; it may be linked to
  a timetable period of the lesson's class-section, which must fall on that weekday (the
  period gives the default times and teacher); otherwise both times are required;
- every rich-text field is sanitised with the allowlist (stored XSS towards students and
  parents was the legacy bug); the lecture video must be a YouTube / Vimeo link;
- attachments are validated uploads (``POST /lesson-plan/entries/attachments``) by the actor;
- there is no ``lesson_plan:delete`` key: removing a plan needs ``lesson_plan:edit`` and is
  refused while it has comments (409 ``in_use``);
- comments are plain text; staff with ``lesson_plan_comment:delete`` remove any comment.
"""

from __future__ import annotations

from datetime import date, time
from typing import Any

from fastapi import UploadFile
from sqlalchemy import Select, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import audit
from app.core.deps import CurrentUser
from app.core.errors import Conflict, NotFound, ValidationFailed
from app.core.pagination import Page, PageParams, apply_sort, paginate
from app.core.storage import FileKind, Storage
from app.modules.academic_years.models import AcademicYear
from app.modules.academics import service as academics_service
from app.modules.files import service as file_service
from app.modules.files.models import StoredFile
from app.modules.lesson_plan import common
from app.modules.lesson_plan.models import (
    LessonPlanComment,
    LessonPlanCommentAuthor,
    LessonPlanEntry,
    LessonPlanEntryAttachment,
    LessonPlanTopic,
)
from app.modules.lesson_plan.schemas import (
    LessonPlanCommentCreate,
    LessonPlanCommentRead,
    LessonPlanEntryCreate,
    LessonPlanEntryRead,
    LessonPlanEntryUpdate,
    LessonPlanUploadRead,
)
from app.modules.users.models import UserType

ENTRY_SORT = {
    "plan_date": LessonPlanEntry.plan_date,
    "time_from": LessonPlanEntry.time_from,
    "created_at": LessonPlanEntry.created_at,
    "id": LessonPlanEntry.id,
}
RICH_FIELDS = (
    "teaching_method", "general_objectives", "previous_knowledge", "comprehensive_questions",
    "presentation",
)  # fmt: skip
AUDIT_FIELDS = (
    "topic_id", "plan_date", "time_from", "time_to", "staff_id", "timetable_entry_id",
    "sub_topic", "lecture_video_url",
)  # fmt: skip
MAX_RANGE_DAYS = 366


# --- Reads -----------------------------------------------------------------------------------


async def comment_counts(db: AsyncSession, entry_ids: list[int]) -> dict[int, int]:
    if not entry_ids:
        return {}
    stmt = (
        select(LessonPlanComment.entry_id, func.count())
        .where(LessonPlanComment.entry_id.in_(entry_ids), LessonPlanComment.deleted_at.is_(None))
        .group_by(LessonPlanComment.entry_id)
    )
    return {eid: int(n) for eid, n in (await db.execute(stmt)).all()}


async def entry_reads(db: AsyncSession, rows: list[LessonPlanEntry]) -> list[LessonPlanEntryRead]:
    counts = await comment_counts(db, [r.id for r in rows])
    return [
        LessonPlanEntryRead(
            id=r.id,
            academic_year_id=r.academic_year_id,
            class_section=common.cs_ref(r.class_section),
            subject=common.subject_ref(r.subject),
            lesson_id=r.lesson_id,
            lesson_name=r.lesson.name,
            topic_id=r.topic_id,
            topic_name=r.topic.name,
            topic_completed_on=r.topic.completed_on,
            staff=common.staff_ref(r.staff),
            timetable_entry_id=r.timetable_entry_id,
            plan_date=r.plan_date,
            time_from=r.time_from,
            time_to=r.time_to,
            sub_topic=r.sub_topic,
            teaching_method=r.teaching_method,
            general_objectives=r.general_objectives,
            previous_knowledge=r.previous_knowledge,
            comprehensive_questions=r.comprehensive_questions,
            presentation=r.presentation,
            lecture_video_url=r.lecture_video_url,
            lecture_video_embed_url=common.embed_url(r.lecture_video_url),
            attachments=[common.file_read(a.file) for a in r.attachments],
            comments_count=counts.get(r.id, 0),
            created_at=r.created_at,
            updated_at=r.updated_at,
        )
        for r in rows
    ]


def check_range(date_from: date | None, date_to: date | None) -> None:
    if date_from and date_to:
        if date_from > date_to:
            message = "date_from must be on or before date_to"
            raise ValidationFailed(message, details={"date_to": message})
        if (date_to - date_from).days > MAX_RANGE_DAYS:
            message = f"The range can cover at most {MAX_RANGE_DAYS} days"
            raise ValidationFailed(message, details={"date_to": message})


def entries_stmt(
    year_id: int,
    *,
    class_section_id: int | None = None,
    subject_id: int | None = None,
    staff_id: int | None = None,
    lesson_id: int | None = None,
    topic_id: int | None = None,
    date_from: date | None = None,
    date_to: date | None = None,
) -> Select[Any]:
    stmt = select(LessonPlanEntry).where(
        LessonPlanEntry.deleted_at.is_(None), LessonPlanEntry.academic_year_id == year_id
    )
    for column, value in (
        (LessonPlanEntry.class_section_id, class_section_id),
        (LessonPlanEntry.subject_id, subject_id),
        (LessonPlanEntry.staff_id, staff_id),
        (LessonPlanEntry.lesson_id, lesson_id),
        (LessonPlanEntry.topic_id, topic_id),
    ):
        if value is not None:
            stmt = stmt.where(column == value)
    if date_from is not None:
        stmt = stmt.where(LessonPlanEntry.plan_date >= date_from)
    if date_to is not None:
        stmt = stmt.where(LessonPlanEntry.plan_date <= date_to)
    return stmt


async def list_entries(
    db: AsyncSession,
    year: AcademicYear,
    params: PageParams,
    **filters: Any,
) -> Page[LessonPlanEntryRead]:
    check_range(filters.get("date_from"), filters.get("date_to"))
    stmt = apply_sort(
        entries_stmt(year.id, **filters),
        params.sort,
        ENTRY_SORT,
        [LessonPlanEntry.plan_date, LessonPlanEntry.time_from, LessonPlanEntry.id],
    )
    rows, total = await paginate(db, stmt, params)
    return Page[LessonPlanEntryRead](
        items=await entry_reads(db, rows), total=total, page=params.page, size=params.size
    )


async def read_entry(db: AsyncSession, entry_id: int) -> LessonPlanEntryRead:
    return (await entry_reads(db, [await common.entry_or_404(db, entry_id)]))[0]


# --- Writes ----------------------------------------------------------------------------------


async def _resolve_period(
    db: AsyncSession,
    *,
    topic: LessonPlanTopic,
    plan_date: date,
    timetable_entry_id: int | None,
    time_from: time | None,
    time_to: time | None,
    staff_id: int | None,
    fallback_staff_id: int | None = None,
) -> tuple[time, time, int | None]:
    """Times and teacher: explicit values, else the period's, else the fallback teacher."""
    lesson = topic.lesson
    year = await db.get(AcademicYear, lesson.academic_year_id)
    if year is not None and not year.start_date <= plan_date <= year.end_date:
        message = f"The date must fall within the academic year {year.name}"
        raise ValidationFailed(message, details={"plan_date": message})
    if timetable_entry_id is not None:
        period = await academics_service.get_timetable_entry(db, timetable_entry_id)
        if (
            period is None
            or period.academic_year_id != lesson.academic_year_id
            or period.class_section_id != lesson.class_section_id
        ):
            message = "This period is not in the lesson's class timetable"
            raise ValidationFailed(message, details={"timetable_entry_id": message})
        if period.day_of_week != plan_date.weekday():
            message = "The period is on a different weekday than the plan date"
            raise ValidationFailed(message, details={"timetable_entry_id": message})
        time_from = time_from or period.start_time
        time_to = time_to or period.end_time
        staff_id = staff_id if staff_id is not None else period.staff_id
    if time_from is None or time_to is None:
        message = "Choose a timetable period or enter the start and end time"
        raise ValidationFailed(message, details={"time_from": message})
    if time_from >= time_to:
        message = "The end time must be after the start time"
        raise ValidationFailed(message, details={"time_to": message})
    if staff_id is None:
        staff_id = fallback_staff_id
    await common.check_staff(db, staff_id)
    return time_from, time_to, staff_id


async def _sync_attachments(
    db: AsyncSession, actor: CurrentUser, entry: LessonPlanEntry, wanted: list[int]
) -> None:
    wanted = list(dict.fromkeys(wanted))
    current = {a.file_id: a for a in entry.attachments}
    await common.check_staff_files(db, actor, wanted, keep=set(current))
    for file_id, link in current.items():
        if file_id not in wanted:
            await db.delete(link)
    for file_id in wanted:
        if file_id not in current:
            db.add(LessonPlanEntryAttachment(entry_id=entry.id, file_id=file_id))
    await db.flush()
    await db.refresh(entry, attribute_names=["attachments"])


async def create_entry(
    db: AsyncSession, actor: CurrentUser, data: LessonPlanEntryCreate
) -> LessonPlanEntryRead:
    topic = await common.topic_or_404(db, data.topic_id)
    lesson = topic.lesson
    time_from, time_to, staff_id = await _resolve_period(
        db,
        topic=topic,
        plan_date=data.plan_date,
        timetable_entry_id=data.timetable_entry_id,
        time_from=data.time_from,
        time_to=data.time_to,
        staff_id=data.staff_id,
        fallback_staff_id=actor.user.staff_id,
    )
    entry = LessonPlanEntry(
        academic_year_id=lesson.academic_year_id,
        class_section_id=lesson.class_section_id,
        subject_id=lesson.subject_id,
        lesson_id=lesson.id,
        topic_id=topic.id,
        staff_id=staff_id,
        timetable_entry_id=data.timetable_entry_id,
        plan_date=data.plan_date,
        time_from=time_from,
        time_to=time_to,
        sub_topic=data.sub_topic or None,
        lecture_video_url=common.video_url(data.lecture_video_url),
        created_by_id=actor.id,
        **{field: common.rich_text(getattr(data, field)) for field in RICH_FIELDS},
    )
    db.add(entry)
    await db.flush()
    await db.refresh(
        entry,
        attribute_names=["class_section", "subject", "lesson", "topic", "staff", "attachments"],
    )
    await _sync_attachments(db, actor, entry, data.attachment_file_ids)
    await audit.record(
        db,
        actor,
        "create",
        "lesson_plan",
        entry.id,
        {**audit.snapshot(entry, AUDIT_FIELDS), "attachments": data.attachment_file_ids},
    )
    await db.commit()
    return await read_entry(db, entry.id)


async def update_entry(
    db: AsyncSession, actor: CurrentUser, entry_id: int, data: LessonPlanEntryUpdate
) -> LessonPlanEntryRead:
    entry = await common.entry_or_404(db, entry_id)
    changes = data.model_dump(exclude_unset=True)
    before = audit.snapshot(entry, AUDIT_FIELDS)
    topic = entry.topic
    if changes.get("topic_id") is not None and changes["topic_id"] != entry.topic_id:
        topic = await common.topic_or_404(db, changes["topic_id"])
        if (topic.lesson.class_section_id, topic.lesson.subject_id) != (
            entry.class_section_id,
            entry.subject_id,
        ) or topic.lesson.academic_year_id != entry.academic_year_id:
            message = "The topic must belong to the same class section and subject"
            raise ValidationFailed(message, details={"topic_id": message})
    period_keys = {"plan_date", "timetable_entry_id", "time_from", "time_to", "staff_id"}
    if period_keys & changes.keys() or topic.id != entry.topic_id:
        period_id = changes.get("timetable_entry_id", entry.timetable_entry_id)
        # Explicit times win; a newly chosen period resets times and teacher to its own.
        new_period = "timetable_entry_id" in changes and period_id != entry.timetable_entry_id
        time_from, time_to, staff_id = await _resolve_period(
            db,
            topic=topic,
            plan_date=changes.get("plan_date") or entry.plan_date,
            timetable_entry_id=period_id,
            time_from=changes.get("time_from") or (None if new_period else entry.time_from),
            time_to=changes.get("time_to") or (None if new_period else entry.time_to),
            staff_id=(changes.get("staff_id", None if new_period else entry.staff_id)),
        )
        entry.plan_date = changes.get("plan_date") or entry.plan_date
        entry.timetable_entry_id = period_id
        entry.time_from, entry.time_to, entry.staff_id = time_from, time_to, staff_id
    if topic.id != entry.topic_id:
        entry.topic_id, entry.lesson_id = topic.id, topic.lesson_id
    if "sub_topic" in changes:
        entry.sub_topic = changes["sub_topic"] or None
    for field in RICH_FIELDS:
        if field in changes:
            setattr(entry, field, common.rich_text(changes[field]))
    if "lecture_video_url" in changes:
        entry.lecture_video_url = common.video_url(changes["lecture_video_url"])
    if changes.get("attachment_file_ids") is not None:
        await _sync_attachments(db, actor, entry, changes["attachment_file_ids"])
    await db.flush()
    await db.refresh(entry, attribute_names=["lesson", "topic", "staff"])
    diff = audit.diff(before, audit.snapshot(entry, AUDIT_FIELDS))
    for field in RICH_FIELDS:
        if field in changes:
            diff[field] = "changed"
    await audit.record(db, actor, "update", "lesson_plan", entry.id, diff)
    await db.commit()
    return await read_entry(db, entry.id)


async def delete_entry(db: AsyncSession, actor: CurrentUser, entry_id: int) -> None:
    entry = await common.entry_or_404(db, entry_id)
    if (await comment_counts(db, [entry.id])).get(entry.id):
        raise Conflict("Delete the plan's comments first", code="in_use")
    entry.soft_delete()
    # Release the timetable period so the timetable can be edited again.
    entry.timetable_entry_id = None
    await audit.record(
        db,
        actor,
        "delete",
        "lesson_plan",
        entry.id,
        {"topic_id": entry.topic_id, "plan_date": entry.plan_date},
    )
    await db.commit()


# --- Files -----------------------------------------------------------------------------------


async def upload_attachment(
    db: AsyncSession, storage: Storage, actor: CurrentUser, upload: UploadFile
) -> LessonPlanUploadRead:
    stored = await file_service.save_upload(
        db,
        storage,
        actor,
        upload,
        kind=FileKind.ANY,
        category=common.ATTACHMENT_CATEGORY,
        allowed_extensions=common.ATTACHMENT_EXTENSIONS,
    )
    await db.commit()
    return LessonPlanUploadRead(
        file_id=stored.id,
        original_name=stored.original_name,
        content_type=stored.content_type,
        size_bytes=stored.size_bytes,
    )


def attachment_of(entry: LessonPlanEntry, file_id: int) -> StoredFile:
    for link in entry.attachments:
        if link.file_id == file_id and link.file.deleted_at is None:
            return link.file
    raise NotFound("Attachment not found")


# --- Comments --------------------------------------------------------------------------------


async def comment_reads(
    db: AsyncSession, rows: list[LessonPlanComment], viewer_id: int
) -> list[LessonPlanCommentRead]:
    names = await common.user_names(db, (r.author_user_id for r in rows))
    return [
        LessonPlanCommentRead(
            id=r.id,
            entry_id=r.entry_id,
            author_kind=r.author_kind,
            author_name=names.get(r.author_user_id, ""),
            message=r.message,
            is_mine=r.author_user_id == viewer_id,
            created_at=r.created_at,
        )
        for r in rows
    ]


def comments_stmt(entry_id: int) -> Select[Any]:
    return (
        select(LessonPlanComment)
        .where(LessonPlanComment.entry_id == entry_id, LessonPlanComment.deleted_at.is_(None))
        .order_by(LessonPlanComment.created_at, LessonPlanComment.id)
    )


async def list_comments(
    db: AsyncSession, actor: CurrentUser, entry_id: int, params: PageParams
) -> Page[LessonPlanCommentRead]:
    await common.entry_or_404(db, entry_id)
    rows, total = await paginate(db, comments_stmt(entry_id), params)
    return Page[LessonPlanCommentRead](
        items=await comment_reads(db, rows, actor.id),
        total=total,
        page=params.page,
        size=params.size,
    )


async def add_comment(
    db: AsyncSession,
    actor: CurrentUser,
    entry: LessonPlanEntry,
    data: LessonPlanCommentCreate,
    *,
    student_id: int | None = None,
) -> LessonPlanCommentRead:
    kind = {
        UserType.STAFF: LessonPlanCommentAuthor.STAFF,
        UserType.STUDENT: LessonPlanCommentAuthor.STUDENT,
        UserType.PARENT: LessonPlanCommentAuthor.PARENT,
    }[actor.user_type]
    comment = LessonPlanComment(
        entry_id=entry.id,
        author_user_id=actor.id,
        author_kind=kind,
        student_id=student_id,
        message=data.message,
    )
    db.add(comment)
    await db.flush()
    await audit.record(
        db,
        actor,
        "create",
        "lesson_plan_comment",
        comment.id,
        {"entry_id": entry.id, "student_id": student_id},
    )
    await db.commit()
    return (await comment_reads(db, [comment], actor.id))[0]


async def delete_comment(
    db: AsyncSession, actor: CurrentUser, comment_id: int, *, own_only: bool = False
) -> None:
    comment = await db.get(LessonPlanComment, comment_id)
    if comment is None or comment.deleted_at is not None:
        raise NotFound("Comment not found")
    if own_only and comment.author_user_id != actor.id:
        raise NotFound("Comment not found")
    comment.soft_delete()
    await audit.record(
        db, actor, "delete", "lesson_plan_comment", comment.id, {"entry_id": comment.entry_id}
    )
    await db.commit()
