"""Server-side grading of attempts: finalize (submit / auto-submit), recompute after staff
evaluation, and lazy expiry of attempts whose deadline has passed.

Callers own the transaction (nothing here commits).
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from datetime import datetime

import structlog
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import audit
from app.modules.online_exams.common import GRACE, exam_items, now
from app.modules.online_exams.models import (
    OBJECTIVE_TYPES,
    OnlineAttemptStatus,
    OnlineExam,
    OnlineExamAnswer,
    OnlineExamAttempt,
    OnlineExamItem,
    OnlineExamStudent,
)
from app.modules.online_exams.scoring import (
    ZERO,
    AnswerInput,
    ItemSpec,
    outcome,
    totals,
)

logger = structlog.get_logger(__name__)


def spec_for(item: OnlineExamItem) -> ItemSpec:
    question = item.question
    return ItemSpec(
        item_id=item.id,
        question_type=question.question_type,
        marks=item.marks,
        negative_marks=item.negative_marks,
        correct_option_ids=frozenset(o.id for o in question.options if o.is_correct),
    )


def answer_input(spec: ItemSpec, answer: OnlineExamAnswer) -> AnswerInput:
    return AnswerInput(
        selected_option_ids=frozenset(answer.selected_option_ids or []),
        answer_text=answer.answer_text,
        has_attachment=answer.attachment_file_id is not None,
        evaluated_marks=None if spec.question_type in OBJECTIVE_TYPES else answer.marks_awarded,
    )


async def answers_by_attempt(
    db: AsyncSession, attempt_ids: Iterable[int]
) -> dict[int, dict[int, OnlineExamAnswer]]:
    ids = list(set(attempt_ids))
    result: dict[int, dict[int, OnlineExamAnswer]] = {i: {} for i in ids}
    if not ids:
        return result
    rows = await db.execute(select(OnlineExamAnswer).where(OnlineExamAnswer.attempt_id.in_(ids)))
    for answer in rows.scalars():
        result[answer.attempt_id][answer.item_id] = answer
    return result


def _apply_totals(
    attempt: OnlineExamAttempt,
    specs: Sequence[ItemSpec],
    answers: dict[int, OnlineExamAnswer],
    negative_marking: bool,
) -> None:
    by_spec = {s.item_id: s for s in specs}
    inputs = {
        item_id: answer_input(by_spec[item_id], a)
        for item_id, a in answers.items()
        if item_id in by_spec
    }
    result = totals(specs, inputs, negative_marking)
    attempt.max_score = result.max_score
    attempt.objective_score = result.objective_score
    attempt.descriptive_score = result.descriptive_score
    attempt.negative_total = result.negative_total
    attempt.score = result.score
    attempt.percentage = result.percentage
    attempt.pending_evaluation = result.pending_evaluation


async def finalize(
    db: AsyncSession,
    attempt: OnlineExamAttempt,
    exam: OnlineExam,
    *,
    auto: bool,
    at: datetime,
    items: Sequence[OnlineExamItem] | None = None,
) -> None:
    """Grade the objective answers, zero empty descriptive answers and close the attempt."""
    items = list(items) if items is not None else await exam_items(db, exam.id)
    specs = [spec_for(i) for i in items]
    answers = (await answers_by_attempt(db, [attempt.id]))[attempt.id]
    for spec in specs:
        answer = answers.get(spec.item_id)
        if answer is None:
            continue
        result = outcome(spec, answer_input(spec, answer), exam.negative_marking)
        if spec.question_type in OBJECTIVE_TYPES:
            answer.marks_awarded = result.marks_awarded
            answer.is_correct = result.is_correct
        elif not result.answered:
            answer.marks_awarded = ZERO
            answer.evaluated_at = at
    _apply_totals(attempt, specs, answers, exam.negative_marking)
    attempt.status = OnlineAttemptStatus.SUBMITTED
    attempt.auto_submitted = auto
    attempt.submitted_at = min(at, attempt.deadline_at) if auto else at
    await db.flush()


async def recompute(db: AsyncSession, attempt: OnlineExamAttempt, exam: OnlineExam) -> None:
    items = await exam_items(db, exam.id)
    specs = [spec_for(i) for i in items]
    answers = (await answers_by_attempt(db, [attempt.id]))[attempt.id]
    _apply_totals(attempt, specs, answers, exam.negative_marking)
    await db.flush()


def is_overdue(attempt: OnlineExamAttempt, at: datetime) -> bool:
    return attempt.status is OnlineAttemptStatus.IN_PROGRESS and at > attempt.deadline_at + GRACE


async def expire_overdue(
    db: AsyncSession,
    *,
    exam_id: int | None = None,
    exam_student_ids: Iterable[int] | None = None,
    at: datetime | None = None,
) -> int:
    """Auto-submit in-progress attempts past ``deadline + GRACE``. Returns how many."""
    at = at or now()
    stmt = (
        select(OnlineExamAttempt, OnlineExam)
        .join(OnlineExamStudent, OnlineExamStudent.id == OnlineExamAttempt.exam_student_id)
        .join(OnlineExam, OnlineExam.id == OnlineExamStudent.exam_id)
        .where(
            OnlineExamAttempt.status == OnlineAttemptStatus.IN_PROGRESS,
            OnlineExamAttempt.deadline_at < at - GRACE,
        )
        .order_by(OnlineExamAttempt.id)
        .with_for_update(of=OnlineExamAttempt, skip_locked=True)
    )
    if exam_id is not None:
        stmt = stmt.where(OnlineExamStudent.exam_id == exam_id)
    if exam_student_ids is not None:
        ids = list(exam_student_ids)
        if not ids:
            return 0
        stmt = stmt.where(OnlineExamAttempt.exam_student_id.in_(ids))
    rows = (await db.execute(stmt)).all()
    items_cache: dict[int, list[OnlineExamItem]] = {}
    for attempt, exam in rows:
        if exam.id not in items_cache:
            items_cache[exam.id] = await exam_items(db, exam.id)
        await finalize(db, attempt, exam, auto=True, at=at, items=items_cache[exam.id])
        await audit.record(
            db, None, "auto_submit", "online_exam_attempt", attempt.id, {"exam_id": exam.id}
        )
    if rows:
        logger.info("online_exam_attempts_auto_submitted", count=len(rows))
    return len(rows)
