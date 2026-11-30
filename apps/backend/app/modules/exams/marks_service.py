"""Marks entry: the per-subject grid, bulk save (validated 0..max, all-or-nothing) and CSV import.

Rules: marks are required exactly when the status is ``present`` and must be within
``0 <= marks <= max_marks`` (2 decimals); ``absent`` / ``exempt`` rows carry no marks. A save
is all-or-nothing: if any row is invalid nothing is written and the 422 lists every problem as
``details.rows = [{index, exam_student_id, field, message}]``. Saving is an idempotent upsert on
(exam student, exam subject). Published exams are locked.
"""

from __future__ import annotations

import csv
import io
from decimal import Decimal, InvalidOperation
from typing import Any

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import audit
from app.core.db import utcnow
from app.core.deps import CurrentUser
from app.core.errors import ValidationFailed
from app.modules.exams import service as setup
from app.modules.exams.models import Exam, ExamMark, ExamSubject, MarkStatus
from app.modules.exams.schemas import (
    ImportIssue,
    ImportResult,
    ImportRow,
    MarkIn,
    MarkRow,
    MarksGrid,
    MarksSave,
    MarksSaveResult,
)

MAX_IMPORT_BYTES = 1_000_000
CSV_COLUMNS = ("admission_no", "roll_no", "name", "status", "marks", "note")


async def _context(
    db: AsyncSession, exam_id: int, exam_subject_id: int
) -> tuple[Exam, ExamSubject]:
    exam = await setup.exam_or_404(db, exam_id)
    subject = await setup.exam_subject_or_404(db, exam, exam_subject_id)
    return exam, subject


async def read_grid(db: AsyncSession, exam_id: int, exam_subject_id: int) -> MarksGrid:
    exam, subject = await _context(db, exam_id, exam_subject_id)
    rows = await setup.student_rows(db, exam.id, subject.class_section_id)
    marks = {
        m.exam_student_id: m
        for m in (
            await db.execute(
                select(ExamMark)
                .where(ExamMark.exam_subject_id == subject.id)
                .execution_options(populate_existing=True)
            )
        ).scalars()
    }
    return MarksGrid(
        exam_id=exam.id,
        exam_subject=await setup.subject_read(db, subject),
        locked=exam.is_published,
        rows=[
            MarkRow(
                exam_student_id=es.id,
                enrollment_id=enrollment.id,
                student_id=student.id,
                admission_no=student.admission_no,
                full_name=student.full_name,
                roll_no=es.exam_roll_no if exam.use_exam_roll_no else enrollment.roll_no,
                status=marks[es.id].status if es.id in marks else None,
                marks=marks[es.id].marks if es.id in marks else None,
                note=marks[es.id].note if es.id in marks else None,
            )
            for es, enrollment, student in rows
        ],
    )


def validate_entry(entry: MarkIn, max_marks: Decimal) -> tuple[str, str] | None:
    """(field, message) for an invalid entry, else None. Shared by save and import."""
    if entry.status is MarkStatus.PRESENT:
        if entry.marks is None:
            return "marks", "Marks are required when the student is present"
        if entry.marks < 0 or entry.marks > max_marks:
            return "marks", f"Marks must be between 0 and {max_marks}"
    elif entry.marks is not None:
        return "marks", "Leave marks empty for absent or exempt students"
    return None


async def _write(
    db: AsyncSession,
    actor: CurrentUser,
    exam: Exam,
    subject: ExamSubject,
    entries: list[MarkIn],
) -> int:
    setup.ensure_unlocked(exam)
    allowed = {
        es.id for es, _, _ in await setup.student_rows(db, exam.id, subject.class_section_id)
    }
    problems: list[dict[str, Any]] = []
    seen: set[int] = set()
    for index, entry in enumerate(entries):
        base = {"index": index, "exam_student_id": entry.exam_student_id}
        if entry.exam_student_id not in allowed:
            problems.append(
                {
                    **base,
                    "field": "exam_student_id",
                    "message": "Student is not assigned to this exam/class section",
                }
            )
            continue
        if entry.exam_student_id in seen:
            problems.append({**base, "field": "exam_student_id", "message": "Duplicate row"})
            continue
        seen.add(entry.exam_student_id)
        issue = validate_entry(entry, subject.max_marks)
        if issue:
            problems.append({**base, "field": issue[0], "message": issue[1]})
    if problems:
        raise ValidationFailed(
            "Some marks are invalid", code="invalid_marks", details={"rows": problems}
        )
    now = utcnow()
    values = [
        {
            "exam_student_id": e.exam_student_id,
            "exam_subject_id": subject.id,
            "status": e.status.value,
            "marks": e.marks if e.status is MarkStatus.PRESENT else None,
            "note": e.note,
            "entered_by_user_id": actor.id,
            "created_at": now,
            "updated_at": now,
        }
        for e in entries
    ]
    stmt = pg_insert(ExamMark).values(values)
    stmt = stmt.on_conflict_do_update(
        index_elements=["exam_student_id", "exam_subject_id"],
        set_={
            "status": stmt.excluded.status,
            "marks": stmt.excluded.marks,
            "note": stmt.excluded.note,
            "entered_by_user_id": stmt.excluded.entered_by_user_id,
            "updated_at": stmt.excluded.updated_at,
        },
    )
    await db.execute(stmt)
    await audit.record(
        db,
        actor,
        "save_marks",
        "exam_subject",
        subject.id,
        {
            "exam_id": exam.id,
            "entries": [
                {
                    "exam_student_id": e.exam_student_id,
                    "status": e.status.value,
                    "marks": None if e.marks is None else str(e.marks),
                }
                for e in entries
            ][:500],
        },
    )
    return len(values)


async def save_marks(
    db: AsyncSession, actor: CurrentUser, exam_id: int, exam_subject_id: int, data: MarksSave
) -> MarksSaveResult:
    exam, subject = await _context(db, exam_id, exam_subject_id)
    saved = await _write(db, actor, exam, subject, data.entries)
    await db.commit()
    return MarksSaveResult(saved=saved, grid=await read_grid(db, exam_id, exam_subject_id))


# --- CSV -----------------------------------------------------------------------------------


def _safe(value: object) -> object:
    if isinstance(value, str) and value[:1] in ("=", "+", "-", "@", "\t", "\r"):
        return "'" + value
    return value


async def template_csv(db: AsyncSession, exam_id: int, exam_subject_id: int) -> str:
    grid = await read_grid(db, exam_id, exam_subject_id)
    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow(CSV_COLUMNS)
    for row in grid.rows:
        writer.writerow(
            [
                _safe(v) if v is not None else ""
                for v in (
                    row.admission_no,
                    row.roll_no,
                    row.full_name,
                    row.status.value if row.status else "present",
                    row.marks,
                    row.note,
                )
            ]
        )
    return buffer.getvalue()


def _parse_status(raw: str) -> MarkStatus | None:
    value = raw.strip().lower()
    aliases = {
        "": MarkStatus.PRESENT,
        "p": MarkStatus.PRESENT,
        "a": MarkStatus.ABSENT,
        "ab": MarkStatus.ABSENT,
        "e": MarkStatus.EXEMPT,
        "ex": MarkStatus.EXEMPT,
    }
    if value in aliases:
        return aliases[value]
    try:
        return MarkStatus(value)
    except ValueError:
        return None


async def import_marks(
    db: AsyncSession,
    actor: CurrentUser,
    exam_id: int,
    exam_subject_id: int,
    content: bytes,
    *,
    dry_run: bool,
) -> ImportResult:
    """Columns: ``admission_no`` (required), ``status`` (present/absent/exempt, default present),
    ``marks``, ``note``; other columns (roll_no, name) are ignored. Rows with an empty
    admission_no are skipped. All-or-nothing: any error means nothing is saved."""
    exam, subject = await _context(db, exam_id, exam_subject_id)
    setup.ensure_unlocked(exam)
    if len(content) > MAX_IMPORT_BYTES:
        raise ValidationFailed("The file is too large (max 1 MB)", code="file_too_large")
    try:
        text = content.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise ValidationFailed("The file must be UTF-8 encoded CSV", code="invalid_file") from exc
    reader = csv.DictReader(io.StringIO(text))
    headers = {h.strip().lower() for h in (reader.fieldnames or [])}
    if "admission_no" not in headers or "marks" not in headers:
        raise ValidationFailed(
            "The CSV needs at least the columns admission_no and marks", code="invalid_file"
        )
    by_admission = {
        student.admission_no.lower(): es
        for es, _, student in await setup.student_rows(db, exam.id, subject.class_section_id)
    }
    rows: list[ImportRow] = []
    errors: list[ImportIssue] = []
    entries: list[MarkIn] = []
    seen: set[int] = set()
    for line, raw in enumerate(reader, start=2):
        record = {(k or "").strip().lower(): (v or "").strip() for k, v in raw.items()}
        admission = record.get("admission_no", "")
        if not admission:
            continue
        es = by_admission.get(admission.lower())
        status = _parse_status(record.get("status", ""))
        marks_raw = record.get("marks", "")
        marks: Decimal | None = None
        message: str | None = None
        if es is None:
            message = f"Admission number {admission} is not assigned to this exam/class section"
        elif es.id in seen:
            message = f"Admission number {admission} appears more than once"
        elif status is None:
            message = "Status must be present, absent or exempt"
        elif marks_raw:
            try:
                marks = Decimal(marks_raw)
                if marks != marks.quantize(Decimal("0.01")):
                    message = "Marks may have at most 2 decimals"
            except InvalidOperation:
                message = "Marks must be a number"
        if message is None and es is not None and status is not None:
            entry = MarkIn(
                exam_student_id=es.id, status=status, marks=marks, note=record.get("note") or None
            )
            issue = validate_entry(entry, subject.max_marks)
            if issue:
                message = issue[1]
            else:
                entries.append(entry)
                seen.add(es.id)
        if message:
            errors.append(ImportIssue(line=line, message=message))
        rows.append(
            ImportRow(
                line=line,
                admission_no=admission,
                exam_student_id=es.id if es else None,
                status=status,
                marks=marks,
                note=record.get("note") or None,
            )
        )
    if not rows:
        errors.append(ImportIssue(line=1, message="The file has no data rows"))
    saved = 0
    if not dry_run and not errors:
        saved = await _write(db, actor, exam, subject, entries)
        await db.commit()
    return ImportResult(dry_run=dry_run, saved=saved, rows=rows, errors=errors)
