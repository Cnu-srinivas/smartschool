"""Homework (staff side): CRUD, attachments, the class roster, evaluations.

Rules (fixing docs/23 §1 and quirks #1/#8, fixes ACA-09):
- the due date is on or after the assign date, both inside the academic year;
- the subject must be taught in the class-section (its subject group for the year);
- edits need ``homework:edit`` (creation ``homework:add``); the class-section or subject of
  homework that already has submissions cannot be changed;
- a homework with submissions or evaluations cannot be deleted (409 ``in_use``);
- evaluation marks are 0..max_marks (marks are refused when the homework has none); one
  evaluation per student, upserted; only students of the class-section can be evaluated;
- students and parents are notified once when homework is created (``homework_assigned``).
"""

from __future__ import annotations

from collections import defaultdict
from datetime import date
from typing import Any

from fastapi import UploadFile
from sqlalchemy import Select, func, select, tuple_, union
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import audit
from app.core.deps import CurrentUser
from app.core.errors import Conflict, NotFound, ValidationFailed
from app.core.pagination import Page, PageParams, apply_sort, like_pattern, paginate
from app.core.storage import FileKind, Storage
from app.modules.academic_years.models import AcademicYear
from app.modules.communications.notify import notification_hook, notify_safely
from app.modules.communications.recipients import enrolled_student_ids, student_recipients
from app.modules.communications.sanitizer import sanitize_html
from app.modules.core_students.models import Enrollment, Student
from app.modules.files import service as file_service
from app.modules.files.models import StoredFile
from app.modules.homework import common
from app.modules.homework.models import (
    HomeworkAssignment,
    HomeworkAttachment,
    HomeworkEvaluation,
    HomeworkSubmission,
)
from app.modules.homework.schemas import (
    HomeworkCreate,
    HomeworkEvaluationResult,
    HomeworkEvaluationSave,
    HomeworkRead,
    HomeworkRosterRow,
    HomeworkState,
    HomeworkStats,
    HomeworkUpdate,
    HomeworkUploadRead,
    StudentHomeworkState,
)
from app.workers.queue import JobQueue

SORTABLE = {
    "assign_date": HomeworkAssignment.assign_date,
    "due_date": HomeworkAssignment.due_date,
    "title": HomeworkAssignment.title,
    "created_at": HomeworkAssignment.created_at,
    "id": HomeworkAssignment.id,
}
AUDIT_FIELDS = (
    "class_section_id", "subject_id", "staff_id", "title", "assign_date", "due_date",
    "max_marks", "allow_resubmission", "allow_late_submission",
)  # fmt: skip


# --- Reads -----------------------------------------------------------------------------------


async def stats_for(db: AsyncSession, rows: list[HomeworkAssignment]) -> dict[int, HomeworkStats]:
    """Roster size, submissions (late), evaluations and pending students per homework."""
    if not rows:
        return {}
    ids = [h.id for h in rows]
    keys = {(h.academic_year_id, h.class_section_id) for h in rows}
    size_stmt = (
        select(Enrollment.academic_year_id, Enrollment.class_section_id, func.count())
        .join(Student, Student.id == Enrollment.student_id)
        .where(
            tuple_(Enrollment.academic_year_id, Enrollment.class_section_id).in_(list(keys)),
            Enrollment.status.in_(common.ROSTER_STATUSES),
            Student.deleted_at.is_(None),
        )
        .group_by(Enrollment.academic_year_id, Enrollment.class_section_id)
    )
    sizes = {(y, cs): int(n) for y, cs, n in (await db.execute(size_stmt)).all()}
    sub_stmt = (
        select(
            HomeworkSubmission.homework_id,
            func.count(),
            func.count().filter(HomeworkSubmission.is_late.is_(True)),
        )
        .where(HomeworkSubmission.homework_id.in_(ids))
        .group_by(HomeworkSubmission.homework_id)
    )
    subs = {hid: (int(n), int(late)) for hid, n, late in (await db.execute(sub_stmt)).all()}
    ev_stmt = (
        select(HomeworkEvaluation.homework_id, func.count())
        .where(HomeworkEvaluation.homework_id.in_(ids))
        .group_by(HomeworkEvaluation.homework_id)
    )
    evals = {hid: int(n) for hid, n in (await db.execute(ev_stmt)).all()}
    touched = union(
        select(HomeworkSubmission.homework_id, HomeworkSubmission.student_id).where(
            HomeworkSubmission.homework_id.in_(ids)
        ),
        select(HomeworkEvaluation.homework_id, HomeworkEvaluation.student_id).where(
            HomeworkEvaluation.homework_id.in_(ids)
        ),
    ).subquery()
    touched_stmt = select(touched.c.homework_id, func.count()).group_by(touched.c.homework_id)
    handled = {hid: int(n) for hid, n in (await db.execute(touched_stmt)).all()}
    result: dict[int, HomeworkStats] = {}
    for h in rows:
        students = sizes.get((h.academic_year_id, h.class_section_id), 0)
        submitted, late = subs.get(h.id, (0, 0))
        result[h.id] = HomeworkStats(
            students=students,
            submitted=submitted,
            late=late,
            pending=max(students - handled.get(h.id, 0), 0),
            evaluated=evals.get(h.id, 0),
        )
    return result


async def to_reads(db: AsyncSession, rows: list[HomeworkAssignment]) -> list[HomeworkRead]:
    stats = await stats_for(db, rows)
    today = await common.today(db)
    return [
        HomeworkRead(
            id=h.id,
            academic_year_id=h.academic_year_id,
            class_section=common.cs_ref(h.class_section),
            subject=common.subject_ref(h.subject),
            subject_group_id=h.subject_group_id,
            staff=common.staff_ref(h.staff),
            title=h.title,
            description=h.description,
            assign_date=h.assign_date,
            due_date=h.due_date,
            max_marks=h.max_marks,
            allow_resubmission=h.allow_resubmission,
            allow_late_submission=h.allow_late_submission,
            is_closed=h.due_date < today,
            attachments=[common.file_read(a.file) for a in h.attachments],
            stats=stats[h.id],
            created_at=h.created_at,
            updated_at=h.updated_at,
        )
        for h in rows
    ]


def list_stmt(
    year_id: int,
    *,
    search: str | None,
    class_section_id: int | None,
    subject_id: int | None,
    staff_id: int | None,
    state: HomeworkState | None,
    today: date,
    date_from: date | None = None,
    date_to: date | None = None,
) -> Select[Any]:
    stmt = select(HomeworkAssignment).where(
        HomeworkAssignment.deleted_at.is_(None), HomeworkAssignment.academic_year_id == year_id
    )
    if search:
        stmt = stmt.where(HomeworkAssignment.title.ilike(like_pattern(search), escape="\\"))
    if class_section_id is not None:
        stmt = stmt.where(HomeworkAssignment.class_section_id == class_section_id)
    if subject_id is not None:
        stmt = stmt.where(HomeworkAssignment.subject_id == subject_id)
    if staff_id is not None:
        stmt = stmt.where(HomeworkAssignment.staff_id == staff_id)
    if state == "open":
        stmt = stmt.where(HomeworkAssignment.due_date >= today)
    elif state == "closed":
        stmt = stmt.where(HomeworkAssignment.due_date < today)
    if date_from is not None:
        stmt = stmt.where(HomeworkAssignment.assign_date >= date_from)
    if date_to is not None:
        stmt = stmt.where(HomeworkAssignment.assign_date <= date_to)
    return stmt


async def list_homework(
    db: AsyncSession,
    year: AcademicYear,
    params: PageParams,
    *,
    class_section_id: int | None,
    subject_id: int | None,
    staff_id: int | None,
    state: HomeworkState | None,
) -> Page[HomeworkRead]:
    stmt = list_stmt(
        year.id,
        search=params.search,
        class_section_id=class_section_id,
        subject_id=subject_id,
        staff_id=staff_id,
        state=state,
        today=await common.today(db),
    )
    stmt = apply_sort(
        stmt,
        params.sort or "-assign_date",
        SORTABLE,
        [HomeworkAssignment.id.desc()],
    )
    rows, total = await paginate(db, stmt, params)
    return Page[HomeworkRead](
        items=await to_reads(db, rows), total=total, page=params.page, size=params.size
    )


async def get_or_404(db: AsyncSession, homework_id: int) -> HomeworkAssignment:
    hw = await db.get(HomeworkAssignment, homework_id)
    if hw is None or hw.deleted_at is not None:
        raise NotFound("Homework not found")
    return hw


async def read_homework(db: AsyncSession, homework_id: int) -> HomeworkRead:
    return (await to_reads(db, [await get_or_404(db, homework_id)]))[0]


# --- Writes ----------------------------------------------------------------------------------


def _check_dates(year: AcademicYear, assign_date: date, due_date: date) -> None:
    if due_date < assign_date:
        message = "The due date must be on or after the assign date"
        raise ValidationFailed(message, details={"due_date": message})
    for field, value in (("assign_date", assign_date), ("due_date", due_date)):
        if not year.start_date <= value <= year.end_date:
            message = f"The date must fall within the academic year {year.name}"
            raise ValidationFailed(message, details={field: message})


async def _sync_attachments(
    db: AsyncSession, actor: CurrentUser, hw: HomeworkAssignment, wanted: list[int]
) -> None:
    wanted = list(dict.fromkeys(wanted))
    current = {a.file_id: a for a in hw.attachments}
    await common.check_staff_files(db, actor, wanted, keep=set(current))
    for file_id, link in current.items():
        if file_id not in wanted:
            await db.delete(link)
    for file_id in wanted:
        if file_id not in current:
            db.add(HomeworkAttachment(homework_id=hw.id, file_id=file_id))
    await db.flush()
    await db.refresh(hw, attribute_names=["attachments"])


async def create_homework(
    db: AsyncSession,
    actor: CurrentUser,
    year: AcademicYear,
    data: HomeworkCreate,
    queue: JobQueue | None = None,
) -> HomeworkRead:
    cs = await common.class_section_or_422(db, data.class_section_id)
    group_id, subject = await common.check_subject(db, year.id, cs.id, data.subject_id)
    staff_id = data.staff_id if data.staff_id is not None else actor.user.staff_id
    await common.check_staff(db, staff_id)
    _check_dates(year, data.assign_date, data.due_date)
    hw = HomeworkAssignment(
        academic_year_id=year.id,
        class_section_id=cs.id,
        subject_id=subject.id,
        subject_group_id=group_id,
        staff_id=staff_id,
        title=data.title,
        description=sanitize(data.description),
        assign_date=data.assign_date,
        due_date=data.due_date,
        max_marks=data.max_marks,
        allow_resubmission=data.allow_resubmission,
        allow_late_submission=data.allow_late_submission,
        created_by_id=actor.id,
    )
    db.add(hw)
    await db.flush()
    await db.refresh(hw, attribute_names=["attachments", "class_section", "subject", "staff"])
    await _sync_attachments(db, actor, hw, data.attachment_file_ids)
    await audit.record(
        db,
        actor,
        "create",
        "homework",
        hw.id,
        {**audit.snapshot(hw, AUDIT_FIELDS), "attachments": data.attachment_file_ids},
    )
    await db.commit()
    result = await read_homework(db, hw.id)
    await notify_assigned(db, hw.id, actor.id, queue)
    return result


@notification_hook("homework.homework_assigned")
async def notify_assigned(
    db: AsyncSession, homework_id: int, actor_id: int, queue: JobQueue | None
) -> None:
    async with db.begin_nested():
        hw = await get_or_404(db, homework_id)
        year_id, cs_id = hw.academic_year_id, hw.class_section_id
        context = {
            "class_section": hw.class_section.label,
            "subject": hw.subject.name,
            "homework_date": hw.assign_date.isoformat(),
            "submission_date": hw.due_date.isoformat(),
        }

    async def recipients() -> Any:
        ids = await enrolled_student_ids(db, year_id, [cs_id])
        return await student_recipients(db, ids)

    await notify_safely(
        db,
        "homework_assigned",
        recipients,
        context,
        queue=queue,
        dedupe_key=f"homework_assigned:{homework_id}",
        link="/portal/homework",
        actor_id=actor_id,
    )


async def _has_work(db: AsyncSession, homework_id: int) -> bool:
    for model in (HomeworkSubmission, HomeworkEvaluation):
        stmt = select(model.id).where(model.homework_id == homework_id).limit(1)
        if (await db.execute(stmt)).first() is not None:
            return True
    return False


async def update_homework(
    db: AsyncSession, actor: CurrentUser, homework_id: int, data: HomeworkUpdate
) -> HomeworkRead:
    hw = await get_or_404(db, homework_id)
    year = await db.get(AcademicYear, hw.academic_year_id)
    if year is None:  # pragma: no cover - FK
        raise NotFound("Academic year not found")
    changes = data.model_dump(exclude_unset=True)
    before = audit.snapshot(hw, AUDIT_FIELDS)
    moves = {
        k
        for k in ("class_section_id", "subject_id")
        if k in changes and changes[k] is not None and changes[k] != getattr(hw, k)
    }
    if moves and await _has_work(db, hw.id):
        raise Conflict(
            "Students have already handed in this homework; its class or subject cannot change",
            code="homework_has_submissions",
        )
    cs_id = changes.get("class_section_id") or hw.class_section_id
    subject_id = changes.get("subject_id") or hw.subject_id
    if moves:
        cs = await common.class_section_or_422(db, cs_id)
        group_id, _ = await common.check_subject(db, year.id, cs.id, subject_id)
        hw.class_section_id, hw.subject_id, hw.subject_group_id = cs.id, subject_id, group_id
    if "staff_id" in changes:
        await common.check_staff(db, changes["staff_id"])
        hw.staff_id = changes["staff_id"]
    assign_date = changes.get("assign_date") or hw.assign_date
    due_date = changes.get("due_date") or hw.due_date
    _check_dates(year, assign_date, due_date)
    hw.assign_date, hw.due_date = assign_date, due_date
    if "max_marks" in changes:
        await _check_max_marks(db, hw.id, changes["max_marks"])
        hw.max_marks = changes["max_marks"]
    for key in ("title", "allow_resubmission", "allow_late_submission"):
        if changes.get(key) is not None:
            setattr(hw, key, changes[key])
    if changes.get("description") is not None:
        hw.description = sanitize(changes["description"])
    if changes.get("attachment_file_ids") is not None:
        await _sync_attachments(db, actor, hw, changes["attachment_file_ids"])
    await db.flush()
    await db.refresh(hw, attribute_names=["class_section", "subject", "staff"])
    diff = audit.diff(before, audit.snapshot(hw, AUDIT_FIELDS))
    if "description" in changes:
        diff["description"] = "changed"
    if changes.get("attachment_file_ids") is not None:
        diff["attachments"] = changes["attachment_file_ids"]
    await audit.record(db, actor, "update", "homework", hw.id, diff)
    await db.commit()
    return await read_homework(db, hw.id)


async def _check_max_marks(db: AsyncSession, homework_id: int, max_marks: Any) -> None:
    stmt = select(func.max(HomeworkEvaluation.marks)).where(
        HomeworkEvaluation.homework_id == homework_id
    )
    highest = (await db.execute(stmt)).scalar_one_or_none()
    if highest is None:
        return
    if max_marks is None or highest > max_marks:
        message = f"Evaluations already award up to {highest} marks"
        raise ValidationFailed(message, details={"max_marks": message})


async def delete_homework(db: AsyncSession, actor: CurrentUser, homework_id: int) -> None:
    hw = await get_or_404(db, homework_id)
    if await _has_work(db, hw.id):
        raise Conflict(
            "This homework has submissions or evaluations and cannot be deleted", code="in_use"
        )
    hw.soft_delete()
    await audit.record(db, actor, "delete", "homework", hw.id, {"title": hw.title})
    await db.commit()


def sanitize(value: str) -> str:
    cleaned = sanitize_html(value)
    if not cleaned:
        message = "The description is empty after removing unsupported content"
        raise ValidationFailed(message, details={"description": message})
    return cleaned


# --- Files -----------------------------------------------------------------------------------


async def upload_attachment(
    db: AsyncSession, storage: Storage, actor: CurrentUser, upload: UploadFile
) -> HomeworkUploadRead:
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
    return HomeworkUploadRead(
        file_id=stored.id,
        original_name=stored.original_name,
        content_type=stored.content_type,
        size_bytes=stored.size_bytes,
    )


async def attachment_file(db: AsyncSession, homework_id: int, file_id: int) -> StoredFile:
    hw = await get_or_404(db, homework_id)
    for link in hw.attachments:
        if link.file_id == file_id:
            return link.file
    raise NotFound("Attachment not found")


async def submission_file(
    db: AsyncSession, homework_id: int, submission_id: int, file_id: int
) -> StoredFile:
    await get_or_404(db, homework_id)
    sub = await db.get(HomeworkSubmission, submission_id)
    if sub is None or sub.homework_id != homework_id:
        raise NotFound("Submission not found")
    for link in sub.files:
        if link.file_id == file_id:
            return link.file
    raise NotFound("File not found")


# --- Roster and evaluation -------------------------------------------------------------------


async def roster_rows(db: AsyncSession, hw: HomeworkAssignment) -> list[HomeworkRosterRow]:
    placed = await common.roster(db, hw.academic_year_id, hw.class_section_id)
    subs = {
        s.student_id: s
        for s in (
            await db.execute(
                select(HomeworkSubmission).where(HomeworkSubmission.homework_id == hw.id)
            )
        ).scalars()
    }
    evals = {
        e.student_id: e
        for e in (
            await db.execute(
                select(HomeworkEvaluation).where(HomeworkEvaluation.homework_id == hw.id)
            )
        ).scalars()
    }
    seen = {student.id for _, student in placed}
    # Students who handed in and have since left the class-section are still listed.
    extra_ids = [sid for sid in (*subs, *evals) if sid not in seen]
    if extra_ids:
        stmt = (
            select(Enrollment, Student)
            .join(Student, Student.id == Enrollment.student_id)
            .where(
                Enrollment.student_id.in_(extra_ids),
                Enrollment.academic_year_id == hw.academic_year_id,
            )
        )
        placed.extend((e, s) for e, s in (await db.execute(stmt)).all())
    rows: list[HomeworkRosterRow] = []
    for enrollment, student in placed:
        sub, ev = subs.get(student.id), evals.get(student.id)
        rows.append(
            HomeworkRosterRow(
                student=common.student_ref(student, enrollment),
                enrollment_id=enrollment.id,
                state=common.student_state(sub, ev),
                submission=common.submission_read(sub),
                evaluation=common.evaluation_read(ev),
            )
        )
    return rows


async def list_roster(
    db: AsyncSession,
    homework_id: int,
    params: PageParams,
    state: StudentHomeworkState | None,
) -> Page[HomeworkRosterRow]:
    hw = await get_or_404(db, homework_id)
    rows = await roster_rows(db, hw)
    if state is not None:
        rows = [r for r in rows if r.state == state]
    if params.search:
        term = params.search.lower()
        rows = [
            r
            for r in rows
            if term in r.student.full_name.lower() or term in r.student.admission_no.lower()
        ]
    start = params.offset
    return Page[HomeworkRosterRow](
        items=rows[start : start + params.size],
        total=len(rows),
        page=params.page,
        size=params.size,
    )


async def save_evaluations(
    db: AsyncSession, actor: CurrentUser, homework_id: int, data: HomeworkEvaluationSave
) -> HomeworkEvaluationResult:
    hw = await get_or_404(db, homework_id)
    today = await common.today(db)
    if data.evaluated_on < hw.assign_date or data.evaluated_on > today:
        message = "The evaluation date must be between the assign date and today"
        raise ValidationFailed(message, details={"evaluated_on": message})
    roster = {s.id: e for e, s in await common.roster(db, hw.academic_year_id, hw.class_section_id)}
    subs = {
        s.student_id: s
        for s in (
            await db.execute(
                select(HomeworkSubmission).where(HomeworkSubmission.homework_id == hw.id)
            )
        ).scalars()
    }
    errors: dict[str, str] = {}
    seen: set[int] = set()
    for index, item in enumerate(data.items):
        if item.student_id in seen:
            errors[f"items.{index}.student_id"] = "Duplicate student"
        seen.add(item.student_id)
        if item.student_id not in roster and item.student_id not in subs:
            errors[f"items.{index}.student_id"] = "The student is not in this class section"
        if item.marks is not None:
            if hw.max_marks is None:
                errors[f"items.{index}.marks"] = "This homework is not marked"
            elif item.marks > hw.max_marks:
                errors[f"items.{index}.marks"] = f"Marks cannot exceed {hw.max_marks}"
    if errors:
        raise ValidationFailed("Some evaluations are invalid", details=errors)
    existing = {
        e.student_id: e
        for e in (
            await db.execute(
                select(HomeworkEvaluation)
                .where(HomeworkEvaluation.homework_id == hw.id)
                .with_for_update()
            )
        ).scalars()
    }
    created = updated = 0
    changes: dict[str, Any] = defaultdict(dict)
    for item in data.items:
        values = {
            "status": item.status,
            "marks": item.marks,
            "grade": item.grade or None,
            "remarks": item.remarks or None,
            "evaluated_on": data.evaluated_on,
            "evaluated_by_id": actor.id,
        }
        row = existing.get(item.student_id)
        if row is None:
            enrollment_id = (
                roster[item.student_id].id
                if item.student_id in roster
                else subs[item.student_id].enrollment_id
            )
            db.add(
                HomeworkEvaluation(
                    homework_id=hw.id,
                    student_id=item.student_id,
                    enrollment_id=enrollment_id,
                    **values,
                )
            )
            created += 1
        else:
            for key, value in values.items():
                setattr(row, key, value)
            updated += 1
        changes[str(item.student_id)] = {
            "status": item.status.value,
            "marks": str(item.marks) if item.marks is not None else None,
        }
    await db.flush()
    await audit.record(
        db,
        actor,
        "evaluate",
        "homework",
        hw.id,
        {"evaluated_on": data.evaluated_on, "students": dict(changes)},
    )
    await db.commit()
    return HomeworkEvaluationResult(homework_id=hw.id, created=created, updated=updated)
