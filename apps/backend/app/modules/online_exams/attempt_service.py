"""Taking an exam (portal) and evaluating attempts (staff).

Legacy bugs fixed (docs/22 §11.5, quirks 7-9):
- the attempt is created when the student **starts** (and counts then), with a server-side
  ``deadline_at = min(start + duration, ends_at)``; an abandoned attempt stays visible and is
  auto-submitted at its deadline (cron job, or lazily on the next access);
- every call checks ownership (the student's own assigned exam), the window, the attempt
  limit and the deadline; ``exam_from`` is enforced server-side;
- the paper never contains correct answers; answers are an idempotent upsert per question;
- objective answers are graded on the server at submit; descriptive attachments go through
  the validated upload pipeline.
"""

from __future__ import annotations

import secrets
from collections.abc import Sequence
from datetime import datetime, timedelta
from decimal import Decimal
from typing import Any

from fastapi import UploadFile
from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import audit
from app.core.deps import CurrentUser
from app.core.errors import Conflict, NotFound, PermissionDenied, ValidationFailed
from app.core.ownership import ensure_student_access
from app.core.pagination import Page, PageParams, apply_sort, paginate
from app.core.storage import FileKind, Storage
from app.modules.core_students.models import Enrollment
from app.modules.files import service as file_service
from app.modules.files.models import StoredFile
from app.modules.online_exams.common import (
    ANSWER_FILE_CATEGORY,
    ANSWER_FILE_EXTENSIONS,
    GRACE,
    exam_counters,
    exam_items,
    file_ref,
    files_by_id,
    get_exam_or_404,
    image_url,
    now,
    owned_upload,
)
from app.modules.online_exams.grading import (
    answer_input,
    answers_by_attempt,
    expire_overdue,
    finalize,
    recompute,
    spec_for,
)
from app.modules.online_exams.models import (
    OBJECTIVE_TYPES,
    OnlineAttemptStatus,
    OnlineExam,
    OnlineExamAnswer,
    OnlineExamAttempt,
    OnlineExamItem,
    OnlineExamStudent,
    OnlineQuestionType,
)
from app.modules.online_exams.results_service import (
    FINAL,
    attempt_read,
    attempt_rows_stmt,
    attempts_by_student,
    filter_attempts,
    student_result,
)
from app.modules.online_exams.schemas import (
    OnlineAttemptDetail,
    OnlineAttemptRead,
    OnlineEvaluationInput,
    OnlineExamFileRef,
    OnlineReviewItem,
    OnlineReviewOption,
    PortalOnlineAnswerSave,
    PortalOnlineAnswerSaved,
    PortalOnlineAttemptBrief,
    PortalOnlineAttemptPaper,
    PortalOnlineAttemptSubmitted,
    PortalOnlineExam,
    PortalOnlineExamDetail,
    PortalOnlineExamResult,
    PortalOnlineExamState,
    PortalOnlinePaperOption,
    PortalOnlinePaperQuestion,
    PortalOnlineResultBrief,
    PortalOnlineSavedAnswer,
)
from app.modules.online_exams.scoring import ZERO, is_answered, outcome, q2, word_count
from app.modules.users.models import UserType

PORTAL_FEATURE = "online_examination"
PORTAL_MODULE = "online_examination"


# --- Shared builders ----------------------------------------------------------------------------


def _ordered_items(
    attempt: OnlineExamAttempt, items: Sequence[OnlineExamItem]
) -> list[OnlineExamItem]:
    by_id = {i.id: i for i in items}
    ordered = [by_id[i] for i in attempt.question_order if i in by_id]
    seen = {i.id for i in ordered}
    return ordered + [i for i in items if i.id not in seen]


def _option_order(attempt: OnlineExamAttempt, item: OnlineExamItem) -> list[int]:
    options = [o.id for o in item.question.options]
    stored = [int(i) for i in (attempt.option_orders or {}).get(str(item.id), [])]
    ordered = [i for i in stored if i in options]
    return ordered + [i for i in options if i not in ordered]


def review_items(
    attempt: OnlineExamAttempt,
    exam: OnlineExam,
    items: Sequence[OnlineExamItem],
    answers: dict[int, OnlineExamAnswer],
    files: dict[int, StoredFile],
    *,
    include_explanations: bool,
) -> list[OnlineReviewItem]:
    result: list[OnlineReviewItem] = []
    for position, item in enumerate(_ordered_items(attempt, items), start=1):
        question = item.question
        spec = spec_for(item)
        answer = answers.get(item.id)
        selected = set(answer.selected_option_ids or []) if answer else set()
        options_by_id = {o.id: o for o in question.options}
        answered = is_answered(spec, answer_input(spec, answer) if answer else None)
        submitted = attempt.status is OnlineAttemptStatus.SUBMITTED
        marks_awarded: Decimal | None
        if answer is not None and answer.marks_awarded is not None:
            marks_awarded = answer.marks_awarded
        elif submitted and not answered:
            # Unanswered: what the server rules give (0, never a negative mark).
            marks_awarded = outcome(spec, None, exam.negative_marking).marks_awarded
        else:
            marks_awarded = None
        needs_evaluation = (
            question.question_type is OnlineQuestionType.DESCRIPTIVE
            and answered
            and (answer is None or answer.marks_awarded is None)
            and submitted
        )
        result.append(
            OnlineReviewItem(
                item_id=item.id,
                answer_id=answer.id if answer else None,
                position=position,
                question_type=question.question_type,
                question_html=question.question_html,
                image_url=image_url(question.image_file_id),
                explanation_html=question.explanation_html if include_explanations else None,
                marks=item.marks,
                negative_marks=item.negative_marks,
                word_limit=question.word_limit,
                options=[
                    OnlineReviewOption(
                        id=oid,
                        text=options_by_id[oid].text,
                        is_correct=options_by_id[oid].is_correct,
                        selected=oid in selected,
                    )
                    for oid in _option_order(attempt, item)
                ],
                answered=answered,
                answer_text=answer.answer_text if answer else None,
                attachment=file_ref(files.get(answer.attachment_file_id))
                if answer and answer.attachment_file_id
                else None,
                marks_awarded=marks_awarded,
                is_correct=answer.is_correct if answer else None,
                remark=answer.remark if answer else None,
                evaluated_at=answer.evaluated_at if answer else None,
                needs_evaluation=needs_evaluation,
            )
        )
    return result


def _saved(answer: OnlineExamAnswer, files: dict[int, StoredFile]) -> PortalOnlineSavedAnswer:
    return PortalOnlineSavedAnswer(
        selected_option_ids=list(answer.selected_option_ids or []),
        answer_text=answer.answer_text,
        attachment=file_ref(files.get(answer.attachment_file_id))
        if answer.attachment_file_id
        else None,
        saved_at=answer.updated_at,
    )


def _remaining(attempt: OnlineExamAttempt, at: datetime) -> int:
    if attempt.status is not OnlineAttemptStatus.IN_PROGRESS:
        return 0
    return max(0, int((attempt.deadline_at - at).total_seconds()))


# --- Portal guards ------------------------------------------------------------------------------


async def _portal(
    db: AsyncSession, current: CurrentUser, student_id: int, *, take: bool = False
) -> None:
    from app.modules.portal.service import ensure_feature

    await ensure_feature(db, current, PORTAL_FEATURE, PORTAL_MODULE)
    await ensure_student_access(db, current, student_id)
    if take and current.user_type is not UserType.STUDENT:
        raise PermissionDenied("Only the student can take an online exam", code="students_only")


async def _assignment(
    db: AsyncSession, student_id: int, exam_id: int, *, lock: bool = False
) -> tuple[OnlineExam, OnlineExamStudent]:
    stmt = (
        select(OnlineExam, OnlineExamStudent)
        .join(OnlineExamStudent, OnlineExamStudent.exam_id == OnlineExam.id)
        .join(Enrollment, Enrollment.id == OnlineExamStudent.enrollment_id)
        .where(
            OnlineExam.id == exam_id,
            OnlineExam.deleted_at.is_(None),
            OnlineExam.is_published.is_(True),
            Enrollment.student_id == student_id,
        )
        .limit(1)
    )
    if lock:
        stmt = stmt.with_for_update(of=OnlineExamStudent)
    row = (await db.execute(stmt)).first()
    if row is None:
        raise NotFound("Online exam not found")
    return row[0], row[1]


async def _attempt(
    db: AsyncSession, es: OnlineExamStudent, attempt_id: int, *, lock: bool = False
) -> OnlineExamAttempt:
    stmt = select(OnlineExamAttempt).where(
        OnlineExamAttempt.id == attempt_id, OnlineExamAttempt.exam_student_id == es.id
    )
    if lock:
        stmt = stmt.with_for_update()
    attempt = (await db.execute(stmt)).scalar_one_or_none()
    if attempt is None:
        raise NotFound("Attempt not found")
    return attempt


def _state(
    exam: OnlineExam, attempts: Sequence[OnlineExamAttempt], at: datetime
) -> tuple[PortalOnlineExamState, bool, int | None]:
    active = next((a for a in attempts if a.status is OnlineAttemptStatus.IN_PROGRESS), None)
    if active is not None:
        return PortalOnlineExamState.IN_PROGRESS, False, active.id
    if at < exam.starts_at:
        return PortalOnlineExamState.UPCOMING, False, None
    open_window = at < exam.ends_at and exam.results_published_at is None
    if open_window and len(attempts) < exam.attempts_allowed:
        return PortalOnlineExamState.OPEN, True, None
    if attempts:
        return PortalOnlineExamState.COMPLETED, False, None
    return PortalOnlineExamState.MISSED, False, None


async def _result_brief(
    db: AsyncSession, exam: OnlineExam, es: OnlineExamStudent
) -> PortalOnlineResultBrief | None:
    if exam.results_published_at is None:
        return None
    row = await student_result(db, exam, es.id)
    if row is None:  # pragma: no cover - assigned students always have a row
        return None
    passed = None if row.status not in FINAL else row.status.value == "pass"
    return PortalOnlineResultBrief(
        score=row.score,
        max_score=row.max_score,
        percentage=row.percentage,
        passed=passed,
        rank=row.rank,
        status=row.status,
    )


async def _portal_exam(
    db: AsyncSession,
    exam: OnlineExam,
    es: OnlineExamStudent,
    attempts: Sequence[OnlineExamAttempt],
    at: datetime,
) -> PortalOnlineExam:
    counters = await exam_counters(db, [exam.id])
    state, can_start, active_id = _state(exam, attempts, at)
    return PortalOnlineExam(
        id=exam.id,
        title=exam.title,
        starts_at=exam.starts_at,
        ends_at=exam.ends_at,
        duration_minutes=exam.duration_minutes,
        attempts_allowed=exam.attempts_allowed,
        attempts_used=len(attempts),
        question_count=counters.questions.get(exam.id, 0),
        total_marks=counters.marks.get(exam.id, ZERO),
        passing_percent=exam.passing_percent,
        negative_marking=exam.negative_marking,
        state=state,
        can_start=can_start,
        active_attempt_id=active_id,
        results_published=exam.results_published,
        result=await _result_brief(db, exam, es),
    )


# --- Portal: list / detail ----------------------------------------------------------------------


async def portal_list(
    db: AsyncSession, current: CurrentUser, student_id: int, params: PageParams
) -> Page[PortalOnlineExam]:
    await _portal(db, current, student_id)
    stmt = (
        select(OnlineExam, OnlineExamStudent)
        .join(OnlineExamStudent, OnlineExamStudent.exam_id == OnlineExam.id)
        .join(Enrollment, Enrollment.id == OnlineExamStudent.enrollment_id)
        .where(
            OnlineExam.deleted_at.is_(None),
            OnlineExam.is_published.is_(True),
            Enrollment.student_id == student_id,
        )
    )
    stmt = apply_sort(
        stmt,
        params.sort or "-starts_at",
        {"starts_at": OnlineExam.starts_at, "title": OnlineExam.title},
        [OnlineExam.id.desc()],
    )
    rows, total = await paginate(db, stmt, params, scalars=False)
    es_ids = [r[1].id for r in rows]
    if await expire_overdue(db, exam_student_ids=es_ids):
        await db.commit()
    attempts = await attempts_by_student(db, es_ids)
    at = now()
    items = [await _portal_exam(db, exam, es, attempts.get(es.id, []), at) for exam, es in rows]
    return Page[PortalOnlineExam](items=items, total=total, page=params.page, size=params.size)


async def portal_detail(
    db: AsyncSession, current: CurrentUser, student_id: int, exam_id: int
) -> PortalOnlineExamDetail:
    await _portal(db, current, student_id)
    exam, es = await _assignment(db, student_id, exam_id)
    if await expire_overdue(db, exam_student_ids=[es.id]):
        await db.commit()
    attempts = (await attempts_by_student(db, [es.id]))[es.id]
    base = await _portal_exam(db, exam, es, attempts, now())
    return PortalOnlineExamDetail(
        **base.model_dump(),
        instructions_html=exam.instructions_html,
        attempts=[
            PortalOnlineAttemptBrief(
                id=a.id,
                attempt_no=a.attempt_no,
                status=a.status,
                started_at=a.started_at,
                deadline_at=a.deadline_at,
                submitted_at=a.submitted_at,
                auto_submitted=a.auto_submitted,
            )
            for a in attempts
        ],
    )


# --- Portal: taking -----------------------------------------------------------------------------


async def _paper(
    db: AsyncSession, exam: OnlineExam, attempt: OnlineExamAttempt
) -> PortalOnlineAttemptPaper:
    items = await exam_items(db, exam.id)
    answers = (await answers_by_attempt(db, [attempt.id]))[attempt.id]
    files = await files_by_id(db, (a.attachment_file_id for a in answers.values()))
    at = now()
    questions: list[PortalOnlinePaperQuestion] = []
    for position, item in enumerate(_ordered_items(attempt, items), start=1):
        question = item.question
        by_id = {o.id: o for o in question.options}
        answer = answers.get(item.id)
        questions.append(
            PortalOnlinePaperQuestion(
                item_id=item.id,
                position=position,
                question_type=question.question_type,
                question_html=question.question_html,
                image_url=image_url(question.image_file_id),
                marks=item.marks,
                negative_marks=item.negative_marks if exam.negative_marking else ZERO,
                word_limit=question.word_limit,
                # Never the is_correct flags.
                options=[
                    PortalOnlinePaperOption(id=oid, text=by_id[oid].text)
                    for oid in _option_order(attempt, item)
                ],
                answer=_saved(answer, files) if answer else None,
            )
        )
    return PortalOnlineAttemptPaper(
        attempt_id=attempt.id,
        exam_id=exam.id,
        exam_title=exam.title,
        attempt_no=attempt.attempt_no,
        status=attempt.status,
        started_at=attempt.started_at,
        deadline_at=attempt.deadline_at,
        server_now=at,
        remaining_seconds=_remaining(attempt, at),
        negative_marking=exam.negative_marking,
        questions=questions,
    )


def _shuffled(values: list[int], enabled: bool) -> list[int]:
    if enabled:
        secrets.SystemRandom().shuffle(values)
    return values


async def start_attempt(
    db: AsyncSession, current: CurrentUser, student_id: int, exam_id: int
) -> tuple[PortalOnlineAttemptPaper, bool]:
    """Start (or resume) an attempt. Returns ``(paper, created)``."""
    await _portal(db, current, student_id, take=True)
    exam, es = await _assignment(db, student_id, exam_id, lock=True)
    at = now()
    await expire_overdue(db, exam_student_ids=[es.id], at=at)
    attempts = (await attempts_by_student(db, [es.id]))[es.id]
    active = next((a for a in attempts if a.status is OnlineAttemptStatus.IN_PROGRESS), None)
    if active is not None:
        await db.commit()
        return await _paper(db, exam, active), False
    if at < exam.starts_at:
        raise Conflict("This exam has not started yet", code="exam_not_started")
    if at >= exam.ends_at or exam.results_published_at is not None:
        raise Conflict("This exam is closed", code="exam_closed")
    if len(attempts) >= exam.attempts_allowed:
        raise Conflict("You have used all your attempts", code="no_attempts_left")
    items = await exam_items(db, exam.id)
    if not items:  # pragma: no cover - publishing requires questions
        raise Conflict("This exam has no questions", code="exam_incomplete")
    deadline = min(at + timedelta(minutes=exam.duration_minutes), exam.ends_at)
    order = _shuffled([i.id for i in items], exam.shuffle_questions)
    option_orders: dict[str, Any] = {}
    for item in items:
        option_ids = [o.id for o in item.question.options]
        shuffle = (
            exam.shuffle_options
            and item.question.question_type is not OnlineQuestionType.TRUE_FALSE
        )
        if option_ids:
            option_orders[str(item.id)] = _shuffled(option_ids, shuffle)
    attempt = OnlineExamAttempt(
        exam_student_id=es.id,
        attempt_no=max((a.attempt_no for a in attempts), default=0) + 1,
        status=OnlineAttemptStatus.IN_PROGRESS,
        started_at=at,
        deadline_at=deadline,
        question_order=order,
        option_orders=option_orders,
        started_by_id=current.id,
    )
    db.add(attempt)
    await db.flush()
    await audit.record(
        db,
        current,
        "start",
        "online_exam_attempt",
        attempt.id,
        {"exam_id": exam.id, "attempt_no": attempt.attempt_no, "deadline_at": deadline},
    )
    await db.commit()
    return await _paper(db, exam, attempt), True


async def attempt_paper(
    db: AsyncSession, current: CurrentUser, student_id: int, exam_id: int, attempt_id: int
) -> PortalOnlineAttemptPaper:
    await _portal(db, current, student_id, take=True)
    exam, es = await _assignment(db, student_id, exam_id)
    attempt = await _attempt(db, es, attempt_id)
    if await expire_overdue(db, exam_student_ids=[es.id]):
        await db.commit()
        await db.refresh(attempt)
    return await _paper(db, exam, attempt)


async def _open_attempt(
    db: AsyncSession, current: CurrentUser, student_id: int, exam_id: int, attempt_id: int
) -> tuple[OnlineExam, OnlineExamAttempt, datetime]:
    """The caller's in-progress attempt, locked; closes it (409) when past the deadline."""
    await _portal(db, current, student_id, take=True)
    exam, es = await _assignment(db, student_id, exam_id)
    attempt = await _attempt(db, es, attempt_id, lock=True)
    if attempt.status is not OnlineAttemptStatus.IN_PROGRESS:
        raise Conflict("This attempt has been submitted", code="attempt_submitted")
    at = now()
    if at > attempt.deadline_at + GRACE:
        await finalize(db, attempt, exam, auto=True, at=at)
        await audit.record(
            db, None, "auto_submit", "online_exam_attempt", attempt.id, {"exam_id": exam.id}
        )
        await db.commit()
        raise Conflict("Time is up; the attempt was submitted", code="attempt_expired")
    return exam, attempt, at


async def save_answer(
    db: AsyncSession,
    current: CurrentUser,
    student_id: int,
    exam_id: int,
    attempt_id: int,
    item_id: int,
    data: PortalOnlineAnswerSave,
) -> PortalOnlineAnswerSaved:
    exam, attempt, at = await _open_attempt(db, current, student_id, exam_id, attempt_id)
    item = await db.get(OnlineExamItem, item_id)
    if item is None or item.exam_id != exam.id or item.id not in attempt.question_order:
        raise NotFound("Question not found in this attempt")
    question = item.question
    selected = list(dict.fromkeys(data.selected_option_ids))
    text_value = (data.answer_text or "").strip() or None
    if question.question_type in OBJECTIVE_TYPES:
        valid = {o.id for o in question.options}
        if any(s not in valid for s in selected):
            raise ValidationFailed(
                "Unknown option",
                details=[{"loc": ["body", "selected_option_ids"], "msg": "not an option"}],
            )
        if question.question_type is not OnlineQuestionType.MULTIPLE_CHOICE and len(selected) > 1:
            raise ValidationFailed(
                "Choose one option",
                details=[{"loc": ["body", "selected_option_ids"], "msg": "one option only"}],
            )
        if text_value or data.attachment_file_id is not None:
            raise ValidationFailed("Only options can be chosen for this question")
    else:
        if selected:
            raise ValidationFailed("This question takes a written answer")
        if question.word_limit and word_count(text_value) > question.word_limit:
            raise ValidationFailed(
                f"The answer is longer than {question.word_limit} words",
                code="word_limit_exceeded",
                details={"word_limit": question.word_limit, "words": word_count(text_value)},
            )
        if data.attachment_file_id is not None:
            await owned_upload(
                db,
                data.attachment_file_id,
                user_id=current.id,
                category=ANSWER_FILE_CATEGORY,
                field="attachment_file_id",
            )
    values = {
        "attempt_id": attempt.id,
        "item_id": item.id,
        "selected_option_ids": selected,
        "answer_text": text_value,
        "attachment_file_id": data.attachment_file_id,
    }
    stmt = (
        pg_insert(OnlineExamAnswer)
        .values(**values)
        .on_conflict_do_update(
            index_elements=["attempt_id", "item_id"],
            set_={
                "selected_option_ids": selected,
                "answer_text": text_value,
                "attachment_file_id": data.attachment_file_id,
                "updated_at": func.now(),
            },
        )
        .returning(OnlineExamAnswer.id)
    )
    answer_id = (await db.execute(stmt)).scalar_one()
    await audit.record(
        db,
        current,
        "save_answer",
        "online_exam_attempt",
        attempt.id,
        {"item_id": item.id, "options": len(selected), "has_text": text_value is not None},
    )
    await db.commit()
    answer = await db.get(OnlineExamAnswer, answer_id, populate_existing=True)
    assert answer is not None  # noqa: S101 - just upserted
    files = await files_by_id(db, [answer.attachment_file_id])
    return PortalOnlineAnswerSaved(
        item_id=item.id, answer=_saved(answer, files), remaining_seconds=_remaining(attempt, at)
    )


async def upload_answer_file(
    db: AsyncSession,
    storage: Storage,
    current: CurrentUser,
    student_id: int,
    exam_id: int,
    attempt_id: int,
    upload: UploadFile,
) -> OnlineExamFileRef:
    await _open_attempt(db, current, student_id, exam_id, attempt_id)
    stored = await file_service.save_upload(
        db,
        storage,
        current,
        upload,
        kind=FileKind.ANY,
        category=ANSWER_FILE_CATEGORY,
        allowed_extensions=ANSWER_FILE_EXTENSIONS,
    )
    await db.commit()
    ref = file_ref(stored)
    assert ref is not None  # noqa: S101 - just stored
    return ref


async def submit_attempt(
    db: AsyncSession, current: CurrentUser, student_id: int, exam_id: int, attempt_id: int
) -> PortalOnlineAttemptSubmitted:
    await _portal(db, current, student_id, take=True)
    exam, es = await _assignment(db, student_id, exam_id)
    attempt = await _attempt(db, es, attempt_id, lock=True)
    if attempt.status is OnlineAttemptStatus.IN_PROGRESS:
        at = now()
        auto = at > attempt.deadline_at + GRACE
        await finalize(db, attempt, exam, auto=auto, at=at)
        await audit.record(
            db,
            current,
            "auto_submit" if auto else "submit",
            "online_exam_attempt",
            attempt.id,
            {"exam_id": exam.id},
        )
        await db.commit()
    items = await exam_items(db, exam.id)
    answers = (await answers_by_attempt(db, [attempt.id]))[attempt.id]
    answered = 0
    for item in items:
        spec = spec_for(item)
        answer = answers.get(item.id)
        if answer is not None and is_answered(spec, answer_input(spec, answer)):
            answered += 1
    return PortalOnlineAttemptSubmitted(
        attempt_id=attempt.id,
        status=attempt.status,
        submitted_at=attempt.submitted_at,
        auto_submitted=attempt.auto_submitted,
        answered_count=answered,
        question_count=len(items),
    )


async def portal_result(
    db: AsyncSession, current: CurrentUser, student_id: int, exam_id: int
) -> PortalOnlineExamResult:
    await _portal(db, current, student_id)
    exam, es = await _assignment(db, student_id, exam_id)
    if exam.results_published_at is None:
        raise Conflict("Results are not published yet", code="results_not_published")
    brief = await _result_brief(db, exam, es)
    assert brief is not None  # noqa: S101 - results are published
    row = await student_result(db, exam, es.id)
    items: list[OnlineReviewItem] = []
    attempt_id = row.attempt_id if row else None
    if attempt_id is not None:
        attempt = await db.get(OnlineExamAttempt, attempt_id)
        assert attempt is not None  # noqa: S101
        answers = (await answers_by_attempt(db, [attempt.id]))[attempt.id]
        files = await files_by_id(db, (a.attachment_file_id for a in answers.values()))
        items = review_items(
            attempt,
            exam,
            await exam_items(db, exam.id),
            answers,
            files,
            include_explanations=True,
        )
    return PortalOnlineExamResult(
        exam_id=exam.id,
        title=exam.title,
        passing_percent=exam.passing_percent,
        attempt_id=attempt_id,
        result=brief,
        items=items,
    )


# --- Staff: attempts & evaluation ---------------------------------------------------------------

ATTEMPT_SORT = {
    "started_at": OnlineExamAttempt.started_at,
    "submitted_at": OnlineExamAttempt.submitted_at,
    "score": OnlineExamAttempt.score,
}


async def list_attempts(
    db: AsyncSession,
    exam_id: int,
    params: PageParams,
    *,
    status: OnlineAttemptStatus | None = None,
    class_section_id: int | None = None,
    pending_only: bool = False,
) -> Page[OnlineAttemptRead]:
    exam = await get_exam_or_404(db, exam_id)
    if await expire_overdue(db, exam_id=exam.id):
        await db.commit()
    stmt = filter_attempts(
        attempt_rows_stmt(),
        exam_id=exam.id,
        class_section_id=class_section_id,
        status=status,
        search=params.search,
    )
    if pending_only:
        stmt = stmt.where(OnlineExamAttempt.pending_evaluation.is_(True))
    stmt = apply_sort(
        stmt, params.sort or "-started_at", ATTEMPT_SORT, [OnlineExamAttempt.id.desc()]
    )
    rows, total = await paginate(db, stmt, params, scalars=False)
    return Page[OnlineAttemptRead](
        items=[attempt_read(*r) for r in rows], total=total, page=params.page, size=params.size
    )


async def attempt_detail(db: AsyncSession, exam_id: int, attempt_id: int) -> OnlineAttemptDetail:
    exam = await get_exam_or_404(db, exam_id)
    if await expire_overdue(db, exam_id=exam.id):
        await db.commit()
    row = (
        await db.execute(
            attempt_rows_stmt().where(OnlineExamAttempt.id == attempt_id, OnlineExam.id == exam.id)
        )
    ).first()
    if row is None:
        raise NotFound("Attempt not found")
    attempt = row[0]
    answers = (await answers_by_attempt(db, [attempt.id]))[attempt.id]
    files = await files_by_id(db, (a.attachment_file_id for a in answers.values()))
    items = review_items(
        attempt, exam, await exam_items(db, exam.id), answers, files, include_explanations=True
    )
    return OnlineAttemptDetail(**attempt_read(*row).model_dump(), items=items)


async def evaluate(
    db: AsyncSession,
    actor: CurrentUser,
    exam_id: int,
    attempt_id: int,
    item_id: int,
    data: OnlineEvaluationInput,
) -> OnlineAttemptDetail:
    exam = await get_exam_or_404(db, exam_id, lock=True)
    if exam.results_published_at is not None:
        raise Conflict(
            "Results are published; unpublish them to change marks", code="results_published"
        )
    attempt = (
        await db.execute(
            select(OnlineExamAttempt)
            .join(OnlineExamStudent, OnlineExamStudent.id == OnlineExamAttempt.exam_student_id)
            .where(OnlineExamAttempt.id == attempt_id, OnlineExamStudent.exam_id == exam.id)
            .with_for_update(of=OnlineExamAttempt)
        )
    ).scalar_one_or_none()
    if attempt is None:
        raise NotFound("Attempt not found")
    if attempt.status is not OnlineAttemptStatus.SUBMITTED:
        raise Conflict("The attempt is still in progress", code="attempt_in_progress")
    item = await db.get(OnlineExamItem, item_id)
    if item is None or item.exam_id != exam.id:
        raise NotFound("Exam question not found")
    if item.question.question_type is not OnlineQuestionType.DESCRIPTIVE:
        raise Conflict("Objective questions are graded automatically", code="not_descriptive")
    answer = (
        await db.execute(
            select(OnlineExamAnswer).where(
                OnlineExamAnswer.attempt_id == attempt.id, OnlineExamAnswer.item_id == item.id
            )
        )
    ).scalar_one_or_none()
    spec = spec_for(item)
    if answer is None or not is_answered(spec, answer_input(spec, answer)):
        raise Conflict("The student did not answer this question", code="nothing_to_evaluate")
    if data.marks > item.marks:
        raise ValidationFailed(
            f"Marks cannot exceed {item.marks}",
            details=[{"loc": ["body", "marks"], "msg": f"max {item.marks}"}],
        )
    before = {"marks": answer.marks_awarded, "remark": answer.remark}
    answer.marks_awarded = q2(data.marks)
    answer.remark = data.remark or None
    answer.evaluated_by_id = actor.id
    answer.evaluated_at = now()
    await db.flush()
    await recompute(db, attempt, exam)
    await audit.record(
        db,
        actor,
        "evaluate",
        "online_exam_attempt",
        attempt.id,
        {
            "item_id": item.id,
            **audit.diff(before, {"marks": answer.marks_awarded, "remark": answer.remark}),
        },
    )
    await db.commit()
    return await attempt_detail(db, exam.id, attempt.id)
