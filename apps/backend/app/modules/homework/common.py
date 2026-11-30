"""Helpers shared by the homework services: references, files, rosters, rates, CSV."""

from __future__ import annotations

import csv
import io
from collections.abc import Iterable, Sequence
from datetime import date, datetime
from decimal import ROUND_HALF_UP, Decimal
from typing import Any

from fastapi.responses import Response
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.deps import CurrentUser
from app.core.errors import NotFound, ValidationFailed
from app.core.storage import Storage
from app.modules.academics import service as academics_service
from app.modules.core_academics.models import ClassSection, Subject
from app.modules.core_staff.models import Staff
from app.modules.core_students.models import Enrollment, EnrollmentStatus, Student
from app.modules.dashboard.service import school_today
from app.modules.files import service as file_service
from app.modules.files.models import StoredFile
from app.modules.homework.models import (
    DailyAssignment,
    HomeworkEvaluation,
    HomeworkSubmission,
    HomeworkSubmissionFile,
)
from app.modules.homework.schemas import (
    HomeworkClassSectionRef,
    HomeworkEvaluationRead,
    HomeworkFileRead,
    HomeworkStaffRef,
    HomeworkStudentRef,
    HomeworkSubjectOption,
    HomeworkSubjectRef,
    HomeworkSubmissionRead,
    StudentHomeworkState,
)
from app.modules.users import repository as users_repo
from app.modules.users.models import User

# Staff uploads (POST /homework/attachments).
ATTACHMENT_CATEGORY = "homework_attachment"
ATTACHMENT_EXTENSIONS = {
    "pdf", "jpg", "jpeg", "png", "gif", "webp", "doc", "docx", "xls", "xlsx", "ppt", "pptx",
    "odt", "ods", "txt",
}  # fmt: skip
# Student / parent uploads come from the portal module (POST /portal/uploads).
PORTAL_UPLOAD_CATEGORY = "portal_upload"
ROSTER_STATUSES = (EnrollmentStatus.ACTIVE, EnrollmentStatus.PROMOTED)
_HUNDRED = Decimal(100)
_CENT = Decimal("0.01")


# --- References ----------------------------------------------------------------------------


def cs_ref(cs: ClassSection) -> HomeworkClassSectionRef:
    return HomeworkClassSectionRef(id=cs.id, label=cs.label)


def subject_ref(subject: Subject) -> HomeworkSubjectRef:
    return HomeworkSubjectRef(id=subject.id, name=subject.name, code=subject.code)


def staff_ref(staff: Staff | None) -> HomeworkStaffRef | None:
    return HomeworkStaffRef(id=staff.id, name=staff.full_name) if staff is not None else None


def student_ref(student: Student, enrollment: Enrollment | None) -> HomeworkStudentRef:
    return HomeworkStudentRef(
        id=student.id,
        full_name=student.full_name,
        admission_no=student.admission_no,
        roll_no=enrollment.roll_no if enrollment else None,
    )


def file_read(stored: StoredFile) -> HomeworkFileRead:
    return HomeworkFileRead(
        file_id=stored.id,
        original_name=stored.original_name,
        content_type=stored.content_type,
        size_bytes=stored.size_bytes,
    )


def submission_read(sub: HomeworkSubmission | None) -> HomeworkSubmissionRead | None:
    if sub is None:
        return None
    return HomeworkSubmissionRead(
        id=sub.id,
        message=sub.message,
        submitted_at=sub.submitted_at,
        is_late=sub.is_late,
        revision=sub.revision,
        files=[file_read(link.file) for link in sub.files],
    )


def evaluation_read(ev: HomeworkEvaluation | None) -> HomeworkEvaluationRead | None:
    if ev is None:
        return None
    return HomeworkEvaluationRead(
        id=ev.id,
        status=ev.status,
        marks=ev.marks,
        grade=ev.grade,
        remarks=ev.remarks,
        evaluated_on=ev.evaluated_on,
    )


def student_state(
    submission: HomeworkSubmission | None, evaluation: HomeworkEvaluation | None
) -> StudentHomeworkState:
    if evaluation is not None:
        return "evaluated"
    if submission is not None:
        return "late" if submission.is_late else "submitted"
    return "pending"


async def user_names(db: AsyncSession, user_ids: Iterable[int | None]) -> dict[int, str]:
    """Display names (staff / student / guardian record, else username) by user id."""
    ids = {i for i in user_ids if i is not None}
    if not ids:
        return {}
    users = (await db.execute(select(User).where(User.id.in_(ids)))).scalars()
    return await users_repo.full_names(db, users)


# --- Calculations ----------------------------------------------------------------------------


def rate(part: int, whole: int) -> Decimal:
    """``part / whole`` as a percentage with two decimals (0.00 when ``whole`` is 0)."""
    if whole <= 0:
        return Decimal("0.00")
    return (Decimal(part) * _HUNDRED / Decimal(whole)).quantize(_CENT, rounding=ROUND_HALF_UP)


async def today(db: AsyncSession) -> date:
    """The school's local date (settings timezone)."""
    return await school_today(db)


# --- Academics lookups -----------------------------------------------------------------------


async def class_section_or_422(db: AsyncSession, cs_id: int) -> ClassSection:
    return await academics_service.get_class_section_or_error(db, cs_id)


async def subject_options(
    db: AsyncSession, year_id: int, cs_id: int
) -> list[HomeworkSubjectOption]:
    await academics_service.get_class_section_or_error(db, cs_id, not_found=True)
    _, subjects = await academics_service.offered_subjects(db, year_id, cs_id)
    return [HomeworkSubjectOption(id=s.id, name=s.name, code=s.code) for s in subjects]


async def check_subject(
    db: AsyncSession, year_id: int, cs_id: int, subject_id: int
) -> tuple[int | None, Subject]:
    """The subject must be offered to the class-section (its subject group) in the year."""
    group_id, subjects = await academics_service.offered_subjects(db, year_id, cs_id)
    for subject in subjects:
        if subject.id == subject_id:
            return group_id, subject
    raise ValidationFailed(
        "This subject is not taught in the selected class section",
        details={"subject_id": "This subject is not taught in the selected class section"},
    )


async def check_staff(db: AsyncSession, staff_id: int | None) -> Staff | None:
    if staff_id is None:
        return None
    staff = await db.get(Staff, staff_id)
    if staff is None or staff.deleted_at is not None:
        raise ValidationFailed("Unknown teacher", details={"staff_id": "Unknown teacher"})
    return staff


async def roster(db: AsyncSession, year_id: int, cs_id: int) -> list[tuple[Enrollment, Student]]:
    """Students placed in the class-section in the year (active or since promoted)."""
    stmt = (
        select(Enrollment, Student)
        .join(Student, Student.id == Enrollment.student_id)
        .where(
            Enrollment.academic_year_id == year_id,
            Enrollment.class_section_id == cs_id,
            Enrollment.status.in_(ROSTER_STATUSES),
            Student.deleted_at.is_(None),
        )
        .order_by(Enrollment.roll_no.asc().nulls_last(), Student.first_name, Student.id)
    )
    return [(e, s) for e, s in (await db.execute(stmt)).all()]


async def enrollment_for(db: AsyncSession, student_id: int, year_id: int) -> Enrollment | None:
    stmt = select(Enrollment).where(
        Enrollment.student_id == student_id, Enrollment.academic_year_id == year_id
    )
    return (await db.execute(stmt)).scalar_one_or_none()


# --- Files -----------------------------------------------------------------------------------


async def check_staff_files(
    db: AsyncSession, actor: CurrentUser, file_ids: Iterable[int], *, keep: set[int]
) -> None:
    """Homework attachments: uploaded through POST /homework/attachments by the actor."""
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


async def portal_file_in_use(
    db: AsyncSession,
    file_id: int,
    *,
    exclude_submission_id: int | None = None,
    exclude_daily_id: int | None = None,
) -> bool:
    stmt = select(HomeworkSubmissionFile.id).where(HomeworkSubmissionFile.file_id == file_id)
    if exclude_submission_id is not None:
        stmt = stmt.where(HomeworkSubmissionFile.submission_id != exclude_submission_id)
    if (await db.execute(stmt.limit(1))).first() is not None:
        return True
    daily = select(DailyAssignment.id).where(DailyAssignment.attachment_file_id == file_id)
    if exclude_daily_id is not None:
        daily = daily.where(DailyAssignment.id != exclude_daily_id)
    return (await db.execute(daily.limit(1))).first() is not None


async def check_portal_file(
    db: AsyncSession,
    current: CurrentUser,
    file_id: int,
    field: str,
    *,
    exclude_submission_id: int | None = None,
    exclude_daily_id: int | None = None,
) -> StoredFile:
    """A portal upload made by the caller (POST /portal/uploads) and not attached elsewhere."""
    stored = await db.get(StoredFile, file_id)
    if (
        stored is None
        or stored.deleted_at is not None
        or stored.category != PORTAL_UPLOAD_CATEGORY
        or stored.uploaded_by_id != current.id
        or await portal_file_in_use(
            db,
            file_id,
            exclude_submission_id=exclude_submission_id,
            exclude_daily_id=exclude_daily_id,
        )
    ):
        raise ValidationFailed("Unknown attachment", details={field: f"Unknown file {file_id}"})
    return stored


async def stream(storage: Storage, stored: StoredFile | None) -> Response:
    if stored is None or stored.deleted_at is not None:
        raise NotFound("File not found")
    return await file_service.file_response(storage, stored)


# --- CSV -------------------------------------------------------------------------------------


def _csv_cell(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, bool):
        return "yes" if value else "no"
    text = value.isoformat() if isinstance(value, date | datetime) else str(value)
    # Neutralise spreadsheet formula injection (numbers like "-1" stay as they are).
    if text and text[0] in "=+-@\t\r":
        try:
            Decimal(text)
        except ArithmeticError:
            return "'" + text
    return text


def csv_response(filename: str, headers: Sequence[str], rows: Iterable[Sequence[Any]]) -> Response:
    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow(headers)
    for row in rows:
        writer.writerow([_csv_cell(v) for v in row])
    return Response(
        buffer.getvalue(),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{filename}.csv"'},
    )
