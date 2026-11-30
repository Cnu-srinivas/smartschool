"""Results, ranks, result publishing and the four online-exam reports (+ CSV).

- A student's result is their **best** fully evaluated, submitted attempt (highest score;
  the earlier attempt wins a tie). While any attempt is in progress the status is
  ``in_progress``; while any submitted attempt waits for descriptive evaluation it is
  ``pending_evaluation``.
- Ranks use competition ranking (1, 1, 3) over every assigned student with a final result.
- Results can be published only after the window has closed, with no attempt in progress
  and nothing left to evaluate.
"""

from __future__ import annotations

import csv
import io
from collections.abc import Iterable, Sequence
from datetime import date, datetime, time, timedelta
from decimal import Decimal
from functools import partial
from typing import Any

from sqlalchemy import Select, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import audit
from app.core.config import get_settings
from app.core.deps import CurrentUser, get_school_settings_row
from app.core.errors import Conflict
from app.core.pagination import like_pattern
from app.modules.academic_years.models import AcademicYear
from app.modules.communications.notify import notification_hook, notify_safely
from app.modules.communications.recipients import student_recipients
from app.modules.core_academics.models import ClassSection
from app.modules.core_students.models import Enrollment, Student
from app.modules.online_exams.common import (
    exam_counters,
    exam_read,
    exam_status,
    get_exam_or_404,
    now,
    read_exam,
)
from app.modules.online_exams.exam_service import student_rows_stmt
from app.modules.online_exams.grading import expire_overdue
from app.modules.online_exams.models import (
    OnlineAttemptStatus,
    OnlineExam,
    OnlineExamAttempt,
    OnlineExamStudent,
)
from app.modules.online_exams.schemas import (
    OnlineAttemptRead,
    OnlineAttemptsReport,
    OnlineExamRead,
    OnlineExamResults,
    OnlineExamsReport,
    OnlineExamsReportRow,
    OnlineResultRow,
    OnlineResultSummary,
    OnlineStudentResultStatus,
)
from app.modules.online_exams.scoring import competition_ranks, q2
from app.workers.queue import JobQueue

REPORT_ROW_LIMIT = 5000
RESULT_EVENT = "exam_result_published"
PORTAL_LINK = "/portal/online-exams"


# --- Per-student status -------------------------------------------------------------------------


async def attempts_by_student(
    db: AsyncSession, exam_student_ids: Iterable[int]
) -> dict[int, list[OnlineExamAttempt]]:
    ids = list(set(exam_student_ids))
    result: dict[int, list[OnlineExamAttempt]] = {i: [] for i in ids}
    if not ids:
        return result
    rows = await db.execute(
        select(OnlineExamAttempt)
        .where(OnlineExamAttempt.exam_student_id.in_(ids))
        .order_by(OnlineExamAttempt.attempt_no)
    )
    for attempt in rows.scalars():
        result[attempt.exam_student_id].append(attempt)
    return result


def best_attempt(attempts: Sequence[OnlineExamAttempt]) -> OnlineExamAttempt | None:
    final = [
        a
        for a in attempts
        if a.status is OnlineAttemptStatus.SUBMITTED
        and not a.pending_evaluation
        and a.score is not None
    ]
    if not final:
        return None
    return max(
        final,
        key=lambda a: (a.score or Decimal(0), -(a.submitted_at or a.started_at).timestamp()),
    )


def student_status(
    attempts: Sequence[OnlineExamAttempt], passing_percent: Decimal
) -> OnlineStudentResultStatus:
    if not attempts:
        return OnlineStudentResultStatus.NOT_ATTEMPTED
    if any(a.status is OnlineAttemptStatus.IN_PROGRESS for a in attempts):
        return OnlineStudentResultStatus.IN_PROGRESS
    if any(a.pending_evaluation for a in attempts):
        return OnlineStudentResultStatus.PENDING_EVALUATION
    best = best_attempt(attempts)
    if best is None or best.percentage is None:  # pragma: no cover - submitted => scored
        return OnlineStudentResultStatus.PENDING_EVALUATION
    if best.percentage >= passing_percent:
        return OnlineStudentResultStatus.PASS
    return OnlineStudentResultStatus.FAIL


FINAL = (OnlineStudentResultStatus.PASS, OnlineStudentResultStatus.FAIL)


# --- Results ------------------------------------------------------------------------------------


def _summary(rows: Sequence[OnlineResultRow]) -> OnlineResultSummary:
    final = [r for r in rows if r.status in FINAL and r.percentage is not None]
    average = (
        q2(sum((r.percentage for r in final if r.percentage is not None), Decimal(0)) / len(final))
        if final
        else None
    )
    return OnlineResultSummary(
        assigned=len(rows),
        attempted=sum(1 for r in rows if r.attempts_used > 0),
        passed=sum(1 for r in rows if r.status is OnlineStudentResultStatus.PASS),
        failed=sum(1 for r in rows if r.status is OnlineStudentResultStatus.FAIL),
        pending_evaluation=sum(
            1 for r in rows if r.status is OnlineStudentResultStatus.PENDING_EVALUATION
        ),
        in_progress=sum(1 for r in rows if r.status is OnlineStudentResultStatus.IN_PROGRESS),
        average_percentage=average,
        highest_score=max((r.score for r in final if r.score is not None), default=None),
    )


async def result_rows(db: AsyncSession, exam: OnlineExam) -> list[OnlineResultRow]:
    """Every assigned student with their status, best score and rank (sorted by rank)."""
    counters = await exam_counters(db, [exam.id])
    max_score = counters.marks.get(exam.id, Decimal(0)).quantize(Decimal("0.01"))
    students = (await db.execute(student_rows_stmt(exam.id))).all()
    attempts = await attempts_by_student(db, [r[0].id for r in students])
    rows: list[OnlineResultRow] = []
    for es, enrollment, student, cs in students:
        mine = attempts.get(es.id, [])
        status = student_status(mine, exam.passing_percent)
        best = best_attempt(mine) if status in FINAL else None
        rows.append(
            OnlineResultRow(
                exam_student_id=es.id,
                student_id=student.id,
                student_name=student.full_name,
                admission_no=student.admission_no,
                class_section_id=cs.id,
                class_section_label=cs.label,
                roll_no=enrollment.roll_no,
                attempts_used=len(mine),
                attempt_id=best.id if best else None,
                status=status,
                score=best.score if best else None,
                max_score=max_score,
                percentage=best.percentage if best else None,
                rank=None,
            )
        )
    ranks = competition_ranks(
        (r.exam_student_id, r.score) for r in rows if r.status in FINAL and r.score is not None
    )
    rows = [r.model_copy(update={"rank": ranks.get(r.exam_student_id)}) for r in rows]
    rows.sort(key=lambda r: (r.rank is None, r.rank or 0, r.class_section_label, r.student_name))
    return rows


async def exam_results(
    db: AsyncSession, exam_id: int, class_section_id: int | None = None
) -> OnlineExamResults:
    exam = await get_exam_or_404(db, exam_id)
    if await expire_overdue(db, exam_id=exam.id):
        await db.commit()
    rows = await result_rows(db, exam)
    if class_section_id is not None:
        rows = [r for r in rows if r.class_section_id == class_section_id]
    return OnlineExamResults(exam=await read_exam(db, exam), summary=_summary(rows), rows=rows)


async def student_result(
    db: AsyncSession, exam: OnlineExam, exam_student_id: int
) -> OnlineResultRow | None:
    for row in await result_rows(db, exam):
        if row.exam_student_id == exam_student_id:
            return row
    return None


# --- Publishing ---------------------------------------------------------------------------------


@notification_hook("online_exams.result_published")
async def notify_results_published(
    db: AsyncSession, exam_id: int, *, queue: JobQueue | None = None, actor_id: int | None = None
) -> None:
    async with db.begin_nested():
        exam = await db.get(OnlineExam, exam_id)
        if exam is None or exam.results_published_at is None:
            return
        title = exam.title
        people = [
            (student.id, student.full_name, student.admission_no, cs.label)
            for _es, _enrollment, student, cs in (
                await db.execute(student_rows_stmt(exam_id).where(Student.deleted_at.is_(None)))
            ).all()
        ]
    result_url = f"{get_settings().frontend_url.rstrip('/')}{PORTAL_LINK}"
    for student_id, name, admission_no, label in people:
        await notify_safely(
            db,
            RESULT_EVENT,
            partial(student_recipients, db, [student_id]),
            {
                "student_name": name,
                "admission_no": admission_no,
                "class_section": label,
                "exam_name": title,
                "result_url": result_url,
            },
            queue=queue,
            dedupe_key=f"online_exam_result:{exam_id}:{student_id}",
            link=PORTAL_LINK,
            actor_id=actor_id,
        )


async def publish_results(
    db: AsyncSession, actor: CurrentUser, exam_id: int, *, queue: JobQueue | None = None
) -> OnlineExamRead:
    exam = await get_exam_or_404(db, exam_id, lock=True)
    if exam.results_published_at is not None:
        return await read_exam(db, exam)
    if not exam.is_published:
        raise Conflict("The exam is not published", code="exam_not_published")
    at = now()
    if at < exam.ends_at:
        raise Conflict(
            "Results can be published only after the exam window has closed",
            code="exam_not_finished",
        )
    await expire_overdue(db, exam_id=exam.id, at=at)
    rows = await result_rows(db, exam)
    in_progress = sum(1 for r in rows if r.status is OnlineStudentResultStatus.IN_PROGRESS)
    pending = sum(1 for r in rows if r.status is OnlineStudentResultStatus.PENDING_EVALUATION)
    if in_progress:
        raise Conflict(
            "Some attempts are still in progress; try again in a moment",
            code="attempts_in_progress",
            details={"in_progress": in_progress},
        )
    if pending:
        raise Conflict(
            "Evaluate every descriptive answer before publishing the results",
            code="evaluation_pending",
            details={"pending_evaluation": pending},
        )
    exam.results_published_at = at
    await audit.record(
        db,
        actor,
        "publish_results",
        "online_exam",
        exam.id,
        {"ranked": sum(1 for r in rows if r.rank is not None)},
    )
    await db.commit()
    result = await read_exam(db, exam)
    await notify_results_published(db, exam.id, queue=queue, actor_id=actor.id)
    return result


async def unpublish_results(db: AsyncSession, actor: CurrentUser, exam_id: int) -> OnlineExamRead:
    exam = await get_exam_or_404(db, exam_id, lock=True)
    if exam.results_published_at is None:
        return await read_exam(db, exam)
    exam.results_published_at = None
    await audit.record(db, actor, "unpublish_results", "online_exam", exam.id)
    await db.commit()
    return await read_exam(db, exam)


# --- Attempt rows (staff list + attempt report) -------------------------------------------------


def attempt_rows_stmt() -> Select[Any]:
    return (
        select(OnlineExamAttempt, OnlineExam, Student, ClassSection)
        .join(OnlineExamStudent, OnlineExamStudent.id == OnlineExamAttempt.exam_student_id)
        .join(OnlineExam, OnlineExam.id == OnlineExamStudent.exam_id)
        .join(Enrollment, Enrollment.id == OnlineExamStudent.enrollment_id)
        .join(Student, Student.id == Enrollment.student_id)
        .join(ClassSection, ClassSection.id == Enrollment.class_section_id)
        .where(OnlineExam.deleted_at.is_(None))
    )


def filter_attempts(
    stmt: Select[Any],
    *,
    exam_id: int | None = None,
    class_section_id: int | None = None,
    status: OnlineAttemptStatus | None = None,
    search: str | None = None,
) -> Select[Any]:
    if exam_id is not None:
        stmt = stmt.where(OnlineExam.id == exam_id)
    if class_section_id is not None:
        stmt = stmt.where(Enrollment.class_section_id == class_section_id)
    if status is not None:
        stmt = stmt.where(OnlineExamAttempt.status == status)
    if search:
        pattern = like_pattern(search)
        stmt = stmt.where(
            Student.first_name.ilike(pattern, escape="\\")
            | Student.last_name.ilike(pattern, escape="\\")
            | Student.admission_no.ilike(pattern, escape="\\")
        )
    return stmt


def attempt_read(
    attempt: OnlineExamAttempt, exam: OnlineExam, student: Student, cs: ClassSection
) -> OnlineAttemptRead:
    return OnlineAttemptRead(
        id=attempt.id,
        exam_id=exam.id,
        exam_title=exam.title,
        attempt_no=attempt.attempt_no,
        exam_student_id=attempt.exam_student_id,
        student_id=student.id,
        student_name=student.full_name,
        admission_no=student.admission_no,
        class_section_label=cs.label,
        status=attempt.status,
        started_at=attempt.started_at,
        deadline_at=attempt.deadline_at,
        submitted_at=attempt.submitted_at,
        auto_submitted=attempt.auto_submitted,
        score=attempt.score,
        max_score=attempt.max_score,
        percentage=attempt.percentage,
        pending_evaluation=attempt.pending_evaluation,
    )


# --- Reports ------------------------------------------------------------------------------------


async def _bounds(
    db: AsyncSession, date_from: date | None, date_to: date | None
) -> tuple[datetime | None, datetime | None]:
    from zoneinfo import ZoneInfo

    row = await get_school_settings_row(db)
    tz = ZoneInfo(row.timezone) if row and row.timezone else ZoneInfo("UTC")
    start = datetime.combine(date_from, time.min, tzinfo=tz) if date_from else None
    end = datetime.combine(date_to + timedelta(days=1), time.min, tzinfo=tz) if date_to else None
    return start, end


async def exams_report(
    db: AsyncSession, year: AcademicYear, date_from: date | None, date_to: date | None
) -> OnlineExamsReport:
    if await expire_overdue(db):
        await db.commit()
    start, end = await _bounds(db, date_from, date_to)
    stmt = select(OnlineExam).where(
        OnlineExam.deleted_at.is_(None), OnlineExam.academic_year_id == year.id
    )
    if start is not None:
        stmt = stmt.where(OnlineExam.starts_at >= start)
    if end is not None:
        stmt = stmt.where(OnlineExam.starts_at < end)
    exams = list((await db.execute(stmt.order_by(OnlineExam.starts_at, OnlineExam.id))).scalars())
    counters = await exam_counters(db, [e.id for e in exams])
    at = now()
    rows: list[OnlineExamsReportRow] = []
    for exam in exams:
        summary = _summary(await result_rows(db, exam))
        read = exam_read(exam, counters, at)
        rows.append(
            OnlineExamsReportRow(
                exam_id=exam.id,
                title=exam.title,
                starts_at=exam.starts_at,
                ends_at=exam.ends_at,
                status=exam_status(exam, at),
                question_count=read.question_count,
                total_marks=read.total_marks,
                assigned=summary.assigned,
                attempted=summary.attempted,
                passed=summary.passed,
                failed=summary.failed,
                pending_evaluation=summary.pending_evaluation,
                average_percentage=summary.average_percentage,
            )
        )
    return OnlineExamsReport(rows=rows)


async def attempts_report(
    db: AsyncSession,
    year: AcademicYear,
    *,
    date_from: date | None,
    date_to: date | None,
    exam_id: int | None,
    class_section_id: int | None,
    status: OnlineAttemptStatus | None,
) -> OnlineAttemptsReport:
    if await expire_overdue(db):
        await db.commit()
    start, end = await _bounds(db, date_from, date_to)
    stmt = filter_attempts(
        attempt_rows_stmt().where(OnlineExam.academic_year_id == year.id),
        exam_id=exam_id,
        class_section_id=class_section_id,
        status=status,
    )
    if start is not None:
        stmt = stmt.where(OnlineExamAttempt.started_at >= start)
    if end is not None:
        stmt = stmt.where(OnlineExamAttempt.started_at < end)
    stmt = stmt.order_by(OnlineExamAttempt.started_at.desc(), OnlineExamAttempt.id.desc())
    rows = (await db.execute(stmt.limit(REPORT_ROW_LIMIT + 1))).all()
    return OnlineAttemptsReport(
        rows=[attempt_read(*r) for r in rows[:REPORT_ROW_LIMIT]],
        truncated=len(rows) > REPORT_ROW_LIMIT,
    )


# --- CSV ----------------------------------------------------------------------------------------


def _csv_safe(value: object) -> object:
    """Neutralise spreadsheet formula injection in exported cells."""
    if isinstance(value, str) and value[:1] in ("=", "+", "-", "@", "\t", "\r"):
        return "'" + value
    return value


def _csv(header: Sequence[str], rows: Iterable[Sequence[object]]) -> str:
    buffer = io.StringIO()
    writer = csv.writer(buffer, lineterminator="\n")
    writer.writerow(header)
    for row in rows:
        writer.writerow(["" if v is None else _csv_safe(v) for v in row])
    return buffer.getvalue()


def results_csv(report: OnlineExamResults) -> str:
    return _csv(
        [
            "rank",
            "admission_no",
            "student",
            "class_section",
            "roll_no",
            "attempts",
            "status",
            "score",
            "max_score",
            "percentage",
        ],
        (
            [
                r.rank,
                r.admission_no,
                r.student_name,
                r.class_section_label,
                r.roll_no,
                r.attempts_used,
                r.status.value,
                r.score,
                r.max_score,
                r.percentage,
            ]
            for r in report.rows
        ),
    )


def exams_csv(report: OnlineExamsReport) -> str:
    return _csv(
        [
            "exam",
            "starts_at",
            "ends_at",
            "status",
            "questions",
            "total_marks",
            "assigned",
            "attempted",
            "passed",
            "failed",
            "pending_evaluation",
            "average_percentage",
        ],
        (
            [
                r.title,
                r.starts_at.isoformat(),
                r.ends_at.isoformat(),
                r.status.value,
                r.question_count,
                r.total_marks,
                r.assigned,
                r.attempted,
                r.passed,
                r.failed,
                r.pending_evaluation,
                r.average_percentage,
            ]
            for r in report.rows
        ),
    )


def attempts_csv(report: OnlineAttemptsReport) -> str:
    return _csv(
        [
            "exam",
            "admission_no",
            "student",
            "class_section",
            "attempt",
            "status",
            "auto_submitted",
            "started_at",
            "deadline_at",
            "submitted_at",
            "score",
            "max_score",
            "percentage",
            "pending_evaluation",
        ],
        (
            [
                r.exam_title,
                r.admission_no,
                r.student_name,
                r.class_section_label,
                r.attempt_no,
                r.status.value,
                "yes" if r.auto_submitted else "no",
                r.started_at.isoformat(),
                r.deadline_at.isoformat(),
                r.submitted_at.isoformat() if r.submitted_at else None,
                r.score,
                r.max_score,
                r.percentage,
                "yes" if r.pending_evaluation else "no",
            ]
            for r in report.rows
        ),
    )
