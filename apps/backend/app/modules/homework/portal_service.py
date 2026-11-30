"""Homework in the student / parent portal: list, detail, submit (and resubmit).

Rules (fixing docs/23 quirk #1 and the portal IDOR findings in fixes/02):
- the ``homework`` module and the panel's ``homework`` feature must be on (403);
- the caller must own the student (404); homework is visible from its assign date to the
  students of its class-section in its academic year;
- a first submission after the due date is accepted only when the homework allows late
  submissions, and is flagged ``is_late``;
- resubmitting (replacing the text and files) is possible until the due date when the
  homework allows it; never after an evaluation;
- submission files are validated portal uploads (``POST /portal/uploads``) made by the same
  user and not attached to anything else.
"""

from __future__ import annotations

from datetime import date
from typing import Literal

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import audit
from app.core.db import utcnow
from app.core.deps import CurrentUser
from app.core.errors import Conflict, NotFound, ValidationFailed
from app.core.ownership import ensure_student_access
from app.core.pagination import Page, PageParams, apply_sort, paginate
from app.modules.academic_years.models import AcademicYear
from app.modules.core_students.models import Enrollment
from app.modules.files.models import StoredFile
from app.modules.homework import common
from app.modules.homework.models import (
    HomeworkAssignment,
    HomeworkEvaluation,
    HomeworkSubmission,
    HomeworkSubmissionFile,
)
from app.modules.homework.schemas import PortalHomeworkRead, PortalSubmissionSave
from app.modules.homework.service import SORTABLE
from app.modules.portal import service as portal_service

PortalState = Literal["open", "closed"]


def can_submit(
    hw: HomeworkAssignment,
    submission: HomeworkSubmission | None,
    evaluation: HomeworkEvaluation | None,
    today: date,
) -> bool:
    """Whether the student may hand in (or replace) a submission today."""
    if evaluation is not None:
        return False
    if today > hw.due_date:
        return submission is None and hw.allow_late_submission
    return submission is None or hw.allow_resubmission


async def _check(db: AsyncSession, current: CurrentUser, student_id: int) -> None:
    await portal_service.ensure_feature(db, current, "homework", "homework")
    await ensure_student_access(db, current, student_id)


async def _work(
    db: AsyncSession, student_id: int, homework_ids: list[int]
) -> tuple[dict[int, HomeworkSubmission], dict[int, HomeworkEvaluation]]:
    if not homework_ids:
        return {}, {}
    subs = (
        await db.execute(
            select(HomeworkSubmission).where(
                HomeworkSubmission.student_id == student_id,
                HomeworkSubmission.homework_id.in_(homework_ids),
            )
        )
    ).scalars()
    evals = (
        await db.execute(
            select(HomeworkEvaluation).where(
                HomeworkEvaluation.student_id == student_id,
                HomeworkEvaluation.homework_id.in_(homework_ids),
            )
        )
    ).scalars()
    return {s.homework_id: s for s in subs}, {e.homework_id: e for e in evals}


def _read(
    hw: HomeworkAssignment,
    submission: HomeworkSubmission | None,
    evaluation: HomeworkEvaluation | None,
    today: date,
) -> PortalHomeworkRead:
    return PortalHomeworkRead(
        id=hw.id,
        subject=common.subject_ref(hw.subject),
        staff_name=hw.staff.full_name if hw.staff else None,
        title=hw.title,
        description=hw.description,
        assign_date=hw.assign_date,
        due_date=hw.due_date,
        max_marks=hw.max_marks,
        allow_resubmission=hw.allow_resubmission,
        allow_late_submission=hw.allow_late_submission,
        is_closed=hw.due_date < today,
        can_submit=can_submit(hw, submission, evaluation, today),
        state=common.student_state(submission, evaluation),
        attachments=[common.file_read(a.file) for a in hw.attachments],
        submission=common.submission_read(submission),
        evaluation=common.evaluation_read(evaluation),
    )


async def list_homework(
    db: AsyncSession,
    current: CurrentUser,
    student_id: int,
    year: AcademicYear,
    params: PageParams,
    *,
    state: PortalState | None,
    subject_id: int | None,
) -> Page[PortalHomeworkRead]:
    await _check(db, current, student_id)
    enrollment = await common.enrollment_for(db, student_id, year.id)
    if enrollment is None:
        return Page[PortalHomeworkRead](items=[], total=0, page=params.page, size=params.size)
    today = await common.today(db)
    stmt = select(HomeworkAssignment).where(
        HomeworkAssignment.deleted_at.is_(None),
        HomeworkAssignment.academic_year_id == year.id,
        HomeworkAssignment.class_section_id == enrollment.class_section_id,
        HomeworkAssignment.assign_date <= today,
    )
    if state == "open":
        stmt = stmt.where(HomeworkAssignment.due_date >= today)
    elif state == "closed":
        stmt = stmt.where(HomeworkAssignment.due_date < today)
    if subject_id is not None:
        stmt = stmt.where(HomeworkAssignment.subject_id == subject_id)
    stmt = apply_sort(stmt, params.sort or "-due_date", SORTABLE, [HomeworkAssignment.id.desc()])
    rows, total = await paginate(db, stmt, params)
    subs, evals = await _work(db, student_id, [h.id for h in rows])
    return Page[PortalHomeworkRead](
        items=[_read(h, subs.get(h.id), evals.get(h.id), today) for h in rows],
        total=total,
        page=params.page,
        size=params.size,
    )


async def _visible(
    db: AsyncSession, current: CurrentUser, student_id: int, homework_id: int
) -> tuple[HomeworkAssignment, Enrollment, date]:
    await _check(db, current, student_id)
    hw = await db.get(HomeworkAssignment, homework_id)
    today = await common.today(db)
    if hw is None or hw.deleted_at is not None or hw.assign_date > today:
        raise NotFound("Homework not found")
    enrollment = await common.enrollment_for(db, student_id, hw.academic_year_id)
    if enrollment is None or enrollment.class_section_id != hw.class_section_id:
        raise NotFound("Homework not found")
    return hw, enrollment, today


async def read_homework(
    db: AsyncSession, current: CurrentUser, student_id: int, homework_id: int
) -> PortalHomeworkRead:
    hw, _, today = await _visible(db, current, student_id, homework_id)
    subs, evals = await _work(db, student_id, [hw.id])
    return _read(hw, subs.get(hw.id), evals.get(hw.id), today)


async def submit(
    db: AsyncSession,
    current: CurrentUser,
    student_id: int,
    homework_id: int,
    data: PortalSubmissionSave,
) -> PortalHomeworkRead:
    hw, enrollment, today = await _visible(db, current, student_id, homework_id)
    if not data.message.strip() and not data.file_ids:
        message = "Write a message or attach at least one file"
        raise ValidationFailed(message, details={"message": message})
    subs, evals = await _work(db, student_id, [hw.id])
    submission, evaluation = subs.get(hw.id), evals.get(hw.id)
    if evaluation is not None:
        raise Conflict(
            "This homework has already been evaluated", code="homework_already_evaluated"
        )
    if not can_submit(hw, submission, evaluation, today):
        if today > hw.due_date:
            raise Conflict("The submission date has passed", code="submission_closed")
        raise Conflict(
            "This homework does not accept resubmissions", code="resubmission_not_allowed"
        )
    kept = {link.file_id for link in submission.files} if submission else set()
    for file_id in data.file_ids:
        if file_id not in kept:
            await common.check_portal_file(
                db,
                current,
                file_id,
                "file_ids",
                exclude_submission_id=submission.id if submission else None,
            )
    is_late = today > hw.due_date
    if submission is None:
        submission = HomeworkSubmission(
            homework_id=hw.id,
            student_id=student_id,
            enrollment_id=enrollment.id,
            message=data.message,
            submitted_at=utcnow(),
            is_late=is_late,
            revision=1,
            submitted_by_id=current.id,
        )
        db.add(submission)
        action = "submit"
        try:
            await db.flush()
        except IntegrityError as exc:  # a concurrent first submission
            raise Conflict("A submission already exists", code="duplicate_submission") from exc
        await db.refresh(submission, attribute_names=["files"])
    else:
        submission.message = data.message
        submission.submitted_at = utcnow()
        submission.is_late = is_late
        submission.revision += 1
        submission.submitted_by_id = current.id
        action = "resubmit"
    wanted = set(data.file_ids)
    for link in list(submission.files):
        if link.file_id not in wanted:
            await db.delete(link)
    for file_id in data.file_ids:
        if file_id not in kept:
            db.add(HomeworkSubmissionFile(submission_id=submission.id, file_id=file_id))
    await db.flush()
    await db.refresh(submission, attribute_names=["files"])
    await audit.record(
        db,
        current,
        action,
        "homework_submission",
        submission.id,
        {
            "homework_id": hw.id,
            "student_id": student_id,
            "revision": submission.revision,
            "is_late": is_late,
            "files": data.file_ids,
        },
    )
    await db.commit()
    return _read(hw, submission, None, today)


async def attachment_file(
    db: AsyncSession, current: CurrentUser, student_id: int, homework_id: int, file_id: int
) -> StoredFile:
    hw, _, _ = await _visible(db, current, student_id, homework_id)
    for link in hw.attachments:
        if link.file_id == file_id:
            return link.file
    raise NotFound("Attachment not found")


async def submission_file(
    db: AsyncSession, current: CurrentUser, student_id: int, homework_id: int, file_id: int
) -> StoredFile:
    hw, _, _ = await _visible(db, current, student_id, homework_id)
    subs, _ = await _work(db, student_id, [hw.id])
    submission = subs.get(hw.id)
    if submission is not None:
        for link in submission.files:
            if link.file_id == file_id:
                return link.file
    raise NotFound("File not found")
