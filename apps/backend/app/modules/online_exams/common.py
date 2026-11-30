"""Helpers shared by the online-exam services: clock, HTML cleaning, lookups, file refs,
exam status and the per-exam counters."""

from __future__ import annotations

from collections.abc import Iterable
from datetime import datetime, timedelta
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db import utcnow
from app.core.errors import NotFound, ValidationFailed
from app.modules.communications.sanitizer import sanitize_html, strip_tags
from app.modules.core_academics.models import SchoolClass, Subject
from app.modules.files import service as file_service
from app.modules.files.models import StoredFile
from app.modules.online_exams.models import (
    OnlineExam,
    OnlineExamAttempt,
    OnlineExamItem,
    OnlineExamQuestion,
    OnlineExamStudent,
)
from app.modules.online_exams.schemas import OnlineExamFileRef, OnlineExamRead, OnlineExamStatus

# Autosave/submit requests that arrive this long after the deadline are still accepted
# (network latency); after that the attempt is closed and auto-submitted.
GRACE = timedelta(seconds=15)
QUESTION_IMAGE_CATEGORY = "online_exam_question"
ANSWER_FILE_CATEGORY = "online_exam_answer"
ANSWER_FILE_EXTENSIONS = {"pdf", "jpg", "jpeg", "png", "webp", "doc", "docx", "txt"}


def now() -> datetime:
    """The service clock (tests monkeypatch this)."""
    return utcnow()


# --- HTML ---------------------------------------------------------------------------------------


def clean_html(value: str | None, *, field: str, required: bool = False) -> str | None:
    """Allowlist-sanitise rich text; an empty result is ``None`` (or 422 when required)."""
    cleaned = sanitize_html(value or "")
    has_content = bool(strip_tags(cleaned).strip()) or "<img" in cleaned
    if not has_content:
        if required:
            raise ValidationFailed(
                "This field is required", details=[{"loc": ["body", field], "msg": "required"}]
            )
        return None
    return cleaned


# --- Lookups ------------------------------------------------------------------------------------


async def subject_names(db: AsyncSession, ids: Iterable[int]) -> dict[int, str]:
    wanted = set(ids)
    if not wanted:
        return {}
    rows = await db.execute(select(Subject.id, Subject.name).where(Subject.id.in_(wanted)))
    return {r.id: r.name for r in rows}


async def class_names(db: AsyncSession, ids: Iterable[int | None]) -> dict[int, str]:
    wanted = {i for i in ids if i is not None}
    if not wanted:
        return {}
    rows = await db.execute(
        select(SchoolClass.id, SchoolClass.name).where(SchoolClass.id.in_(wanted))
    )
    return {r.id: r.name for r in rows}


async def ensure_subject(db: AsyncSession, subject_id: int) -> None:
    subject = await db.get(Subject, subject_id)
    if subject is None or subject.deleted_at is not None:
        raise ValidationFailed(
            "Unknown subject", details=[{"loc": ["body", "subject_id"], "msg": "not found"}]
        )


async def ensure_class(db: AsyncSession, class_id: int | None) -> None:
    if class_id is None:
        return
    school_class = await db.get(SchoolClass, class_id)
    if school_class is None or school_class.deleted_at is not None:
        raise ValidationFailed(
            "Unknown class", details=[{"loc": ["body", "class_id"], "msg": "not found"}]
        )


# --- Files --------------------------------------------------------------------------------------


def file_ref(stored: StoredFile | None) -> OnlineExamFileRef | None:
    if stored is None or stored.deleted_at is not None:
        return None
    url, _ = file_service.signed_url(stored.id)
    return OnlineExamFileRef(
        file_id=stored.id,
        original_name=stored.original_name,
        content_type=stored.content_type,
        size_bytes=stored.size_bytes,
        url=url,
    )


def image_url(file_id: int | None) -> str | None:
    if file_id is None:
        return None
    url, _ = file_service.signed_url(file_id)
    return url


async def files_by_id(db: AsyncSession, ids: Iterable[int | None]) -> dict[int, StoredFile]:
    wanted = {i for i in ids if i is not None}
    if not wanted:
        return {}
    rows = await db.execute(select(StoredFile).where(StoredFile.id.in_(wanted)))
    return {f.id: f for f in rows.scalars()}


async def owned_upload(
    db: AsyncSession, file_id: int, *, user_id: int, category: str, field: str
) -> StoredFile:
    """A file this user uploaded through this module's upload endpoint (else 422)."""
    stored = await db.get(StoredFile, file_id)
    if (
        stored is None
        or stored.deleted_at is not None
        or stored.category != category
        or stored.uploaded_by_id != user_id
    ):
        raise ValidationFailed(
            "Unknown file", details=[{"loc": ["body", field], "msg": "not found"}]
        )
    return stored


# --- Exams --------------------------------------------------------------------------------------


async def get_exam_or_404(db: AsyncSession, exam_id: int, *, lock: bool = False) -> OnlineExam:
    stmt = select(OnlineExam).where(OnlineExam.id == exam_id, OnlineExam.deleted_at.is_(None))
    if lock:
        stmt = stmt.with_for_update()
    exam = (await db.execute(stmt)).scalar_one_or_none()
    if exam is None:
        raise NotFound("Online exam not found")
    return exam


async def get_question_or_404(db: AsyncSession, question_id: int) -> OnlineExamQuestion:
    question = await db.get(OnlineExamQuestion, question_id)
    if question is None or question.deleted_at is not None:
        raise NotFound("Question not found")
    return question


def exam_status(exam: OnlineExam, at: datetime) -> OnlineExamStatus:
    if exam.results_published_at is not None:
        return OnlineExamStatus.RESULTS_PUBLISHED
    if not exam.is_published:
        return OnlineExamStatus.DRAFT
    if at < exam.starts_at:
        return OnlineExamStatus.SCHEDULED
    if at < exam.ends_at:
        return OnlineExamStatus.OPEN
    return OnlineExamStatus.CLOSED


class ExamCounters:
    def __init__(self) -> None:
        self.questions: dict[int, int] = {}
        self.marks: dict[int, Decimal] = {}
        self.students: dict[int, int] = {}
        self.attempts: dict[int, int] = {}


async def exam_counters(db: AsyncSession, exam_ids: Iterable[int]) -> ExamCounters:
    ids = list(set(exam_ids))
    counters = ExamCounters()
    if not ids:
        return counters
    items = await db.execute(
        select(
            OnlineExamItem.exam_id, func.count(), func.coalesce(func.sum(OnlineExamItem.marks), 0)
        )
        .where(OnlineExamItem.exam_id.in_(ids))
        .group_by(OnlineExamItem.exam_id)
    )
    for exam_id, count, marks in items:
        counters.questions[exam_id] = int(count)
        counters.marks[exam_id] = Decimal(marks)
    students = await db.execute(
        select(OnlineExamStudent.exam_id, func.count())
        .where(OnlineExamStudent.exam_id.in_(ids))
        .group_by(OnlineExamStudent.exam_id)
    )
    counters.students = {exam_id: int(count) for exam_id, count in students}
    attempts = await db.execute(
        select(OnlineExamStudent.exam_id, func.count(OnlineExamAttempt.id))
        .join(OnlineExamAttempt, OnlineExamAttempt.exam_student_id == OnlineExamStudent.id)
        .where(OnlineExamStudent.exam_id.in_(ids))
        .group_by(OnlineExamStudent.exam_id)
    )
    counters.attempts = {exam_id: int(count) for exam_id, count in attempts}
    return counters


def exam_read(exam: OnlineExam, counters: ExamCounters, at: datetime) -> OnlineExamRead:
    return OnlineExamRead(
        id=exam.id,
        academic_year_id=exam.academic_year_id,
        title=exam.title,
        instructions_html=exam.instructions_html,
        starts_at=exam.starts_at,
        ends_at=exam.ends_at,
        duration_minutes=exam.duration_minutes,
        attempts_allowed=exam.attempts_allowed,
        passing_percent=exam.passing_percent,
        negative_marking=exam.negative_marking,
        shuffle_questions=exam.shuffle_questions,
        shuffle_options=exam.shuffle_options,
        is_published=exam.is_published,
        results_published=exam.results_published,
        results_published_at=exam.results_published_at,
        status=exam_status(exam, at),
        question_count=counters.questions.get(exam.id, 0),
        total_marks=counters.marks.get(exam.id, Decimal("0.00")).quantize(Decimal("0.01")),
        student_count=counters.students.get(exam.id, 0),
        attempt_count=counters.attempts.get(exam.id, 0),
        created_at=exam.created_at,
        updated_at=exam.updated_at,
    )


async def read_exam(db: AsyncSession, exam: OnlineExam) -> OnlineExamRead:
    return exam_read(exam, await exam_counters(db, [exam.id]), now())


async def exam_has_attempts(db: AsyncSession, exam_id: int) -> bool:
    stmt = (
        select(OnlineExamAttempt.id)
        .join(OnlineExamStudent, OnlineExamStudent.id == OnlineExamAttempt.exam_student_id)
        .where(OnlineExamStudent.exam_id == exam_id)
        .limit(1)
    )
    return (await db.execute(stmt)).first() is not None


async def exam_items(db: AsyncSession, exam_id: int) -> list[OnlineExamItem]:
    stmt = (
        select(OnlineExamItem)
        .where(OnlineExamItem.exam_id == exam_id)
        .order_by(OnlineExamItem.sort_order, OnlineExamItem.id)
    )
    return list((await db.execute(stmt)).scalars())
