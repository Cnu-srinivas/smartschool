"""Helpers shared by the lesson plan services."""

from __future__ import annotations

from collections.abc import Iterable

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.deps import CurrentUser
from app.core.errors import NotFound, ValidationFailed
from app.modules.communications.sanitizer import sanitize_html
from app.modules.core_academics.models import ClassSection, Subject
from app.modules.core_staff.models import Staff
from app.modules.downloads.video_urls import UnsupportedVideoUrl, parse_video_url
from app.modules.files.models import StoredFile
from app.modules.homework.common import (  # generic helpers shared by my packages
    check_staff,
    check_subject,
    class_section_or_422,
    csv_response,
    rate,
    today,
    user_names,
)
from app.modules.lesson_plan.models import (
    LessonPlanEntry,
    LessonPlanLesson,
    LessonPlanTopic,
)
from app.modules.lesson_plan.schemas import (
    LessonPlanClassSectionRef,
    LessonPlanFileRead,
    LessonPlanStaffRef,
    LessonPlanSubjectRef,
)

__all__ = [
    "ATTACHMENT_CATEGORY",
    "ATTACHMENT_EXTENSIONS",
    "check_staff",
    "check_subject",
    "class_section_or_422",
    "csv_response",
    "rate",
    "today",
    "user_names",
]

ATTACHMENT_CATEGORY = "lesson_plan_attachment"
ATTACHMENT_EXTENSIONS = {
    "pdf", "jpg", "jpeg", "png", "gif", "webp", "doc", "docx", "xls", "xlsx", "ppt", "pptx",
    "odt", "ods", "txt",
}  # fmt: skip


def cs_ref(cs: ClassSection) -> LessonPlanClassSectionRef:
    return LessonPlanClassSectionRef(id=cs.id, label=cs.label)


def subject_ref(subject: Subject) -> LessonPlanSubjectRef:
    return LessonPlanSubjectRef(id=subject.id, name=subject.name, code=subject.code)


def staff_ref(staff: Staff | None) -> LessonPlanStaffRef | None:
    return LessonPlanStaffRef(id=staff.id, name=staff.full_name) if staff is not None else None


def file_read(stored: StoredFile) -> LessonPlanFileRead:
    return LessonPlanFileRead(
        file_id=stored.id,
        original_name=stored.original_name,
        content_type=stored.content_type,
        size_bytes=stored.size_bytes,
    )


def rich_text(value: str | None) -> str | None:
    """Allowlist-sanitised HTML, or ``None`` when nothing is left."""
    if value is None:
        return None
    cleaned = sanitize_html(value)
    return cleaned or None


def video_url(value: str | None) -> str | None:
    """Normalised YouTube / Vimeo URL (or ``None``); anything else is a 422."""
    if value is None or not value.strip():
        return None
    try:
        return parse_video_url(value).url
    except UnsupportedVideoUrl as exc:
        raise ValidationFailed(str(exc), details={"lecture_video_url": str(exc)}) from exc


def embed_url(value: str | None) -> str | None:
    if not value:
        return None
    try:
        return parse_video_url(value).embed_url
    except UnsupportedVideoUrl:  # pragma: no cover - stored values are validated
        return None


async def lesson_or_404(db: AsyncSession, lesson_id: int) -> LessonPlanLesson:
    lesson = await db.get(LessonPlanLesson, lesson_id)
    if lesson is None or lesson.deleted_at is not None:
        raise NotFound("Lesson not found")
    return lesson


async def topic_or_404(db: AsyncSession, topic_id: int) -> LessonPlanTopic:
    topic = await db.get(LessonPlanTopic, topic_id)
    if topic is None or topic.deleted_at is not None or topic.lesson.deleted_at is not None:
        raise NotFound("Topic not found")
    return topic


async def topic_counts(db: AsyncSession, lesson_ids: Iterable[int]) -> dict[int, tuple[int, int]]:
    """``lesson_id -> (topics, completed topics)`` for active topics."""
    ids = list(lesson_ids)
    if not ids:
        return {}
    stmt = (
        select(
            LessonPlanTopic.lesson_id,
            func.count(),
            func.count().filter(LessonPlanTopic.completed_on.is_not(None)),
        )
        .where(LessonPlanTopic.lesson_id.in_(ids), LessonPlanTopic.deleted_at.is_(None))
        .group_by(LessonPlanTopic.lesson_id)
    )
    return {lid: (int(n), int(done)) for lid, n, done in (await db.execute(stmt)).all()}


async def entry_or_404(db: AsyncSession, entry_id: int) -> LessonPlanEntry:
    entry = await db.get(LessonPlanEntry, entry_id)
    if entry is None or entry.deleted_at is not None:
        raise NotFound("Lesson plan not found")
    return entry


async def check_staff_files(
    db: AsyncSession, actor: CurrentUser, file_ids: Iterable[int], *, keep: set[int]
) -> None:
    for file_id in file_ids:
        if file_id in keep:
            continue
        stored = await db.get(StoredFile, file_id)
        if (
            stored is None
            or stored.deleted_at is not None
            or stored.category != ATTACHMENT_CATEGORY
            or (stored.uploaded_by_id != actor.id and not actor.is_superadmin)
        ):
            raise ValidationFailed(
                "Unknown attachment",
                details={"attachment_file_ids": f"Unknown attachment {file_id}"},
            )
