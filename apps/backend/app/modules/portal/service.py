"""Portal aggregation services.

Rules (binding for every function here):
- the caller is a portal user (router: ``require_portal_user``);
- the module + per-panel portal feature is checked first (403 ``feature_disabled``);
- ownership is checked with :func:`app.core.ownership.ensure_student_access` (404 otherwise);
- other modules are only *read* (their services / repositories / models).
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal

from fastapi import UploadFile
from fastapi.responses import Response
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.deps import CurrentUser, get_school_settings_row, resolve_academic_year
from app.core.errors import NotFound, PermissionDenied
from app.core.ownership import ensure_student_access
from app.core.pagination import PageParams
from app.core.storage import FileKind, Storage
from app.modules.academic_years.models import AcademicYear
from app.modules.academics import service as academics_service
from app.modules.attendance import repository as attendance_repo
from app.modules.attendance import service as attendance_core
from app.modules.attendance.models import LeaveStatus, StudentLeaveRequest
from app.modules.communications import notices as notice_service
from app.modules.communications import repository as comms_repo
from app.modules.core_students.models import Enrollment, Guardian, Student, StudentGuardian
from app.modules.dashboard.service import school_today
from app.modules.exams import results_service
from app.modules.exams.models import ExamStudent
from app.modules.fees import billing
from app.modules.files import service as file_service
from app.modules.files.models import StoredFile
from app.modules.portal.schemas import (
    DashboardAttendance,
    DashboardExam,
    DashboardFees,
    DashboardNotice,
    DashboardResult,
    PortalAdmitCard,
    PortalDashboard,
    PortalProfile,
    PortalStudentBrief,
    PortalTimetable,
    PortalTimetableEntry,
    PortalUploadRead,
    PortalYear,
    ProfileDocument,
    ProfileEnrollment,
    ProfileGuardian,
    ProfileTimelineEntry,
)
from app.modules.settings import service as settings_service
from app.modules.students.models import (
    StudentCategory,
    StudentDocument,
    StudentHouse,
    StudentTimelineEntry,
)
from app.modules.users.models import UserType

UPLOAD_CATEGORY = "portal_upload"
UPLOAD_EXTENSIONS = {"pdf", "jpg", "jpeg", "png", "webp", "doc", "docx"}
UPCOMING_EXAMS = 5
LATEST_NOTICES = 5


# --- Toggles -----------------------------------------------------------------------------------


class Flags:
    """Effective module toggles + the caller's panel feature toggles."""

    def __init__(self, modules: dict[str, bool], portal: dict[str, bool]) -> None:
        self.modules = modules
        self.portal = portal

    def enabled(self, feature: str | None, module: str | None) -> bool:
        if module is not None and not self.modules.get(module, True):
            return False
        return feature is None or self.portal.get(feature, False)


async def load_flags(db: AsyncSession, current: CurrentUser) -> Flags:
    row = await get_school_settings_row(db)
    if row is None:
        return Flags({}, {})
    panel = "parent" if current.user_type is UserType.PARENT else "student"
    return Flags(
        settings_service.effective_modules(row), settings_service.effective_portal(row, panel)
    )


async def ensure_feature(
    db: AsyncSession, current: CurrentUser, feature: str | None, module: str | None
) -> Flags:
    flags = await load_flags(db, current)
    if not flags.enabled(feature, module):
        raise PermissionDenied("This feature is disabled for the portal", code="feature_disabled")
    return flags


# --- Shared lookups ----------------------------------------------------------------------------


async def _student(db: AsyncSession, current: CurrentUser, student_id: int) -> Student:
    await ensure_student_access(db, current, student_id)
    student = await db.get(Student, student_id)
    if student is None or student.deleted_at is not None:  # pragma: no cover - ownership filters
        raise NotFound("Student not found")
    return student


async def _enrollment(db: AsyncSession, student_id: int, year_id: int) -> Enrollment | None:
    stmt = select(Enrollment).where(
        Enrollment.student_id == student_id, Enrollment.academic_year_id == year_id
    )
    return (await db.execute(stmt)).scalar_one_or_none()


def _photo_url(student: Student) -> str | None:
    if student.photo_file_id is None:
        return None
    url, _ = file_service.signed_url(student.photo_file_id)
    return url


def _brief(student: Student, enrollment: Enrollment | None) -> PortalStudentBrief:
    return PortalStudentBrief(
        id=student.id,
        full_name=student.full_name,
        admission_no=student.admission_no,
        class_section_label=enrollment.class_section.label if enrollment else None,
        roll_no=enrollment.roll_no if enrollment else None,
        photo_url=_photo_url(student),
    )


async def _file_response(
    db: AsyncSession, storage: Storage, file_id: int | None, *, inline: bool = False
) -> Response:
    stored = await db.get(StoredFile, file_id) if file_id is not None else None
    if stored is None or stored.deleted_at is not None:
        raise NotFound("File not found")
    return await file_service.file_response(storage, stored, inline=inline)


# --- Dashboard ---------------------------------------------------------------------------------


async def _attendance_summary(
    db: AsyncSession, enrollment: Enrollment | None, year: AcademicYear, today: date
) -> DashboardAttendance:
    if enrollment is None:
        return DashboardAttendance(
            working_days=0, present_days=Decimal("0.00"), percentage=None, today_status=None
        )
    by_id = await attendance_core.types_by_id(db)
    tally = attendance_core.Tally.empty(by_id.values())
    end = min(today, year.end_date)
    today_status: str | None = None
    if year.start_date <= end:
        for record in await attendance_repo.records_between(
            db, [enrollment.id], year.start_date, end
        ):
            kind = by_id.get(record.attendance_type_id)
            if kind is None:  # pragma: no cover - FK
                continue
            tally.add(kind)
            if record.date == today:
                today_status = kind.code
    return DashboardAttendance(
        working_days=tally.working,
        present_days=tally.present,
        percentage=tally.percentage,
        today_status=today_status,
    )


async def _fees_summary(db: AsyncSession, student_id: int, currency: str) -> DashboardFees:
    year = await resolve_academic_year(db, None)
    account = await billing.student_account(db, student_id, year, None)
    overdue = Decimal("0.00")
    next_due: date | None = None
    next_amount = Decimal("0.00")
    for invoice in account.invoices:
        for line in invoice.lines:
            if line.balance <= 0:
                continue
            if line.is_overdue:
                overdue += line.balance
            elif next_due is None or line.due_date < next_due:
                next_due, next_amount = line.due_date, line.balance
            elif line.due_date == next_due:
                next_amount += line.balance
    return DashboardFees(
        currency=currency,
        total_balance=account.total_balance,
        total_accrued_fine=account.total_accrued_fine,
        overdue_amount=overdue,
        next_due_date=next_due,
        next_due_amount=next_amount if next_due else None,
    )


async def dashboard(
    db: AsyncSession, current: CurrentUser, student_id: int, year: AcademicYear
) -> PortalDashboard:
    student = await _student(db, current, student_id)
    flags = await load_flags(db, current)
    today = await school_today(db)
    enrollment = await _enrollment(db, student.id, year.id)
    settings_row = await get_school_settings_row(db)
    currency = settings_row.currency_code if settings_row else ""

    attendance = None
    if flags.enabled("attendance", "student_attendance"):
        attendance = await _attendance_summary(db, enrollment, year, today)

    fees = None
    if flags.enabled("fees", "fees_collection"):
        fees = await _fees_summary(db, student.id, currency)

    upcoming: list[DashboardExam] | None = None
    latest_result: DashboardResult | None = None
    if flags.enabled("examinations", "examination"):
        rows = await results_service.portal_schedule(db, current, student.id, year)
        dated = sorted(
            (r for r in rows if r.exam_date is not None and r.exam_date >= today),
            key=lambda r: (r.exam_date, r.start_time is None, r.start_time, r.id),
        )
        upcoming = [
            DashboardExam(
                exam_id=r.exam_id,
                exam_name=r.exam_name,
                subject_name=r.subject_name,
                exam_date=r.exam_date,  # type: ignore[arg-type] - filtered above
                start_time=r.start_time,
                room=r.room,
            )
            for r in dated[:UPCOMING_EXAMS]
        ]
        results = await results_service.portal_exams(db, current, student.id)
        if results:
            first = results[0]
            latest_result = DashboardResult(
                exam_id=first.exam_id,
                exam_name=first.exam_name,
                percentage=first.percentage,
                grade=first.grade,
                status=first.status,
                published_at=first.published_at,
            )

    notices: list[DashboardNotice] | None = None
    if flags.enabled("notice_board", "communicate"):
        page = await notice_service.portal_feed(
            db, current, PageParams(page=1, size=LATEST_NOTICES)
        )
        notices = [
            DashboardNotice(id=n.id, title=n.title, publish_date=n.publish_date, is_read=n.is_read)
            for n in page.items
        ]

    pending_leaves: int | None = None
    if flags.enabled("apply_leave", "student_attendance"):
        stmt = (
            select(func.count())
            .select_from(StudentLeaveRequest)
            .join(Enrollment, Enrollment.id == StudentLeaveRequest.enrollment_id)
            .where(
                Enrollment.student_id == student.id,
                StudentLeaveRequest.status == LeaveStatus.PENDING,
            )
        )
        pending_leaves = int((await db.execute(stmt)).scalar_one())

    return PortalDashboard(
        student=_brief(student, enrollment),
        academic_year=PortalYear(id=year.id, name=year.name),
        today=today,
        attendance=attendance,
        fees=fees,
        upcoming_exams=upcoming,
        latest_result=latest_result,
        latest_notices=notices,
        pending_leave_requests=pending_leaves,
        unread_notifications=await comms_repo.unread_count(db, current.id),
    )


# --- Profile -----------------------------------------------------------------------------------


def _guardian_read(g: Guardian) -> ProfileGuardian:
    return ProfileGuardian(
        father_name=g.father_name,
        father_phone=g.father_phone,
        father_occupation=g.father_occupation,
        mother_name=g.mother_name,
        mother_phone=g.mother_phone,
        mother_occupation=g.mother_occupation,
        guardian_is=g.guardian_is.value,
        guardian_name=g.guardian_name,
        guardian_relation=g.guardian_relation,
        guardian_phone=g.guardian_phone,
        guardian_email=g.guardian_email,
        guardian_address=g.guardian_address,
    )


async def profile(
    db: AsyncSession, current: CurrentUser, student_id: int, year: AcademicYear
) -> PortalProfile:
    student = await _student(db, current, student_id)
    flags = await load_flags(db, current)
    enrollment = await _enrollment(db, student.id, year.id)

    category = await db.get(StudentCategory, student.category_id) if student.category_id else None
    house = await db.get(StudentHouse, student.house_id) if student.house_id else None

    guardians = (
        await db.execute(
            select(Guardian)
            .join(StudentGuardian, StudentGuardian.guardian_id == Guardian.id)
            .where(StudentGuardian.student_id == student.id, Guardian.deleted_at.is_(None))
            .order_by(StudentGuardian.is_primary.desc(), Guardian.id)
        )
    ).scalars()

    documents = (
        await db.execute(
            select(StudentDocument, StoredFile)
            .join(StoredFile, StoredFile.id == StudentDocument.file_id)
            .where(
                StudentDocument.student_id == student.id,
                StudentDocument.deleted_at.is_(None),
                StoredFile.deleted_at.is_(None),
            )
            .order_by(StudentDocument.created_at.desc(), StudentDocument.id.desc())
        )
    ).all()

    timeline: list[ProfileTimelineEntry] | None = None
    if flags.enabled("student_timeline", None):
        entries = (
            await db.execute(
                select(StudentTimelineEntry)
                .where(
                    StudentTimelineEntry.student_id == student.id,
                    StudentTimelineEntry.deleted_at.is_(None),
                    StudentTimelineEntry.is_visible_to_student.is_(True),
                )
                .order_by(StudentTimelineEntry.entry_date.desc(), StudentTimelineEntry.id.desc())
            )
        ).scalars()
        timeline = [
            ProfileTimelineEntry(
                id=e.id,
                title=e.title,
                entry_date=e.entry_date,
                description=e.description,
                has_file=e.file_id is not None,
            )
            for e in entries
        ]

    return PortalProfile(
        id=student.id,
        admission_no=student.admission_no,
        admission_date=student.admission_date,
        full_name=student.full_name,
        first_name=student.first_name,
        middle_name=student.middle_name,
        last_name=student.last_name,
        gender=student.gender.value if student.gender else None,
        date_of_birth=student.date_of_birth,
        blood_group=student.blood_group.value if student.blood_group else None,
        religion=student.religion,
        category_name=category.name if category and category.deleted_at is None else None,
        house_name=house.name if house and house.deleted_at is None else None,
        mobile_no=student.mobile_no,
        email=student.email,
        current_address=student.current_address,
        permanent_address=student.permanent_address,
        city=student.city,
        state=student.state,
        postal_code=student.postal_code,
        photo_url=_photo_url(student),
        enrollment=(
            ProfileEnrollment(
                academic_year=PortalYear(id=year.id, name=year.name),
                class_section_label=enrollment.class_section.label,
                roll_no=enrollment.roll_no,
                status=enrollment.status.value,
            )
            if enrollment
            else None
        ),
        guardians=[_guardian_read(g) for g in guardians],
        documents=[
            ProfileDocument(
                id=doc.id,
                title=doc.title,
                file_name=stored.original_name,
                content_type=stored.content_type,
                size_bytes=stored.size_bytes,
                created_at=doc.created_at,
            )
            for doc, stored in documents
        ],
        timeline=timeline,
    )


async def document_file(
    db: AsyncSession, storage: Storage, current: CurrentUser, student_id: int, document_id: int
) -> Response:
    await _student(db, current, student_id)
    doc = await db.get(StudentDocument, document_id)
    if doc is None or doc.deleted_at is not None or doc.student_id != student_id:
        raise NotFound("Document not found")
    return await _file_response(db, storage, doc.file_id)


async def timeline_file(
    db: AsyncSession, storage: Storage, current: CurrentUser, student_id: int, entry_id: int
) -> Response:
    await ensure_feature(db, current, "student_timeline", None)
    await _student(db, current, student_id)
    entry = await db.get(StudentTimelineEntry, entry_id)
    if (
        entry is None
        or entry.deleted_at is not None
        or entry.student_id != student_id
        or not entry.is_visible_to_student
    ):
        raise NotFound("Timeline entry not found")
    return await _file_response(db, storage, entry.file_id)


# --- Timetable ---------------------------------------------------------------------------------


async def timetable(
    db: AsyncSession, current: CurrentUser, student_id: int, year: AcademicYear
) -> PortalTimetable:
    await ensure_feature(db, current, "class_timetable", "academics")
    await _student(db, current, student_id)
    row = await get_school_settings_row(db)
    week_start = row.week_start_day if row else 0
    enrollment = await _enrollment(db, student_id, year.id)
    if enrollment is None:
        return PortalTimetable(
            academic_year_id=year.id,
            class_section_label=None,
            week_start_day=week_start,
            entries=[],
        )
    data = await academics_service.read_class_timetable(db, year, enrollment.class_section_id)
    return PortalTimetable(
        academic_year_id=year.id,
        class_section_label=enrollment.class_section.label,
        week_start_day=week_start,
        entries=[
            PortalTimetableEntry(
                id=e.id,
                day_of_week=e.day_of_week,
                start_time=e.start_time,
                end_time=e.end_time,
                subject_name=e.subject.name,
                subject_code=e.subject.code,
                teacher_name=e.staff.full_name if e.staff else None,
                room=e.room,
            )
            for e in data.entries
        ],
    )


# --- Admit cards -------------------------------------------------------------------------------


async def admit_cards(
    db: AsyncSession, current: CurrentUser, student_id: int, year: AcademicYear
) -> list[PortalAdmitCard]:
    # portal_schedule checks the ``examinations`` feature and ownership, and only returns
    # papers of exams the student is assigned to in ``year``.
    rows = await results_service.portal_schedule(db, current, student_id, year)
    cards: dict[int, PortalAdmitCard] = {}
    for r in rows:
        card = cards.get(r.exam_id)
        if card is None:
            card = cards[r.exam_id] = PortalAdmitCard(
                exam_id=r.exam_id,
                exam_name=r.exam_name,
                exam_group_name=r.exam_group_name,
                first_date=None,
                last_date=None,
                papers=0,
            )
        card.papers += 1
        if r.exam_date is not None:
            if card.first_date is None or r.exam_date < card.first_date:
                card.first_date = r.exam_date
            if card.last_date is None or r.exam_date > card.last_date:
                card.last_date = r.exam_date
    return sorted(
        cards.values(),
        key=lambda c: (c.first_date is None, c.first_date or date.max, c.exam_id),
    )


async def admit_card_pdf(
    db: AsyncSession,
    storage: Storage,
    current: CurrentUser,
    student_id: int,
    exam_id: int,
    year: AcademicYear,
) -> bytes:
    cards = await admit_cards(db, current, student_id, year)
    if not any(c.exam_id == exam_id for c in cards):
        raise NotFound("Admit card not found")
    enrollment = await _enrollment(db, student_id, year.id)
    if enrollment is None:  # pragma: no cover - portal_schedule returned rows
        raise NotFound("Admit card not found")
    exam_student = (
        await db.execute(
            select(ExamStudent).where(
                ExamStudent.exam_id == exam_id, ExamStudent.enrollment_id == enrollment.id
            )
        )
    ).scalar_one_or_none()
    if exam_student is None:  # pragma: no cover - portal_schedule filters assignment
        raise NotFound("Admit card not found")
    return await results_service.admit_card_pdf(
        db, storage, exam_id, enrollment.class_section_id, exam_student.id, None
    )


# --- Leave documents & uploads -----------------------------------------------------------------


async def leave_document(
    db: AsyncSession, storage: Storage, current: CurrentUser, student_id: int, leave_id: int
) -> Response:
    await ensure_feature(db, current, "apply_leave", "student_attendance")
    await _student(db, current, student_id)
    row = (
        await db.execute(
            select(StudentLeaveRequest)
            .join(Enrollment, Enrollment.id == StudentLeaveRequest.enrollment_id)
            .where(StudentLeaveRequest.id == leave_id, Enrollment.student_id == student_id)
        )
    ).scalar_one_or_none()
    if row is None or row.document_file_id is None:
        raise NotFound("Document not found")
    return await _file_response(db, storage, row.document_file_id)


async def upload(
    db: AsyncSession, storage: Storage, current: CurrentUser, file: UploadFile
) -> PortalUploadRead:
    """Upload an attachment (e.g. a leave document). Only the uploader can attach it later.

    Validated like every upload (extension + sniffed content + size), restricted to
    PDF, images and Word documents.
    """
    stored = await file_service.save_upload(
        db,
        storage,
        current,
        file,
        kind=FileKind.ANY,
        category=UPLOAD_CATEGORY,
        allowed_extensions=UPLOAD_EXTENSIONS,
    )
    await db.commit()
    return PortalUploadRead(
        id=stored.id,
        original_name=stored.original_name,
        content_type=stored.content_type,
        size_bytes=stored.size_bytes,
    )
