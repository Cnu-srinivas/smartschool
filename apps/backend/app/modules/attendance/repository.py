"""Attendance queries (no business rules)."""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from datetime import date
from typing import Any

from sqlalchemy import Select, and_, or_, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.pagination import like_pattern
from app.modules.academic_years.models import AcademicYear
from app.modules.attendance.models import (
    AttendanceClassSectionSetting,
    AttendanceDevice,
    AttendanceDevicePunch,
    AttendanceHoliday,
    AttendanceType,
    LeaveStatus,
    StudentAttendance,
    StudentLeaveRequest,
)
from app.modules.core_academics.models import ClassSection, SchoolClass, Section
from app.modules.core_students.models import Enrollment, EnrollmentStatus, Student

ATTENDANCE_UNIQUE = "uq_student_attendances_enrollment_id_date_period_id"


# --- Class sections ------------------------------------------------------------------------


async def get_class_section(db: AsyncSession, class_section_id: int) -> ClassSection | None:
    cs = await db.get(ClassSection, class_section_id)
    return cs


async def list_class_sections(db: AsyncSession) -> list[ClassSection]:
    stmt = (
        select(ClassSection)
        .join(SchoolClass, SchoolClass.id == ClassSection.class_id)
        .join(Section, Section.id == ClassSection.section_id)
        .where(
            ClassSection.is_active.is_(True),
            SchoolClass.deleted_at.is_(None),
            Section.deleted_at.is_(None),
        )
        .order_by(SchoolClass.sort_order, SchoolClass.name, Section.name)
    )
    return list((await db.execute(stmt)).scalars().all())


# --- Enrollments ---------------------------------------------------------------------------


def roster_stmt(year_id: int, class_section_id: int, on: date | None = None) -> Select[Any]:
    """Active enrollments of a class-section (students not deleted/disabled)."""
    stmt = (
        select(Enrollment, Student)
        .join(Student, Student.id == Enrollment.student_id)
        .where(
            Enrollment.academic_year_id == year_id,
            Enrollment.class_section_id == class_section_id,
            Enrollment.status == EnrollmentStatus.ACTIVE,
            Student.deleted_at.is_(None),
            Student.is_active.is_(True),
        )
    )
    if on is not None:
        stmt = stmt.where(or_(Enrollment.enrolled_on.is_(None), Enrollment.enrolled_on <= on))
    return stmt.order_by(Enrollment.roll_no.nulls_last(), Student.first_name, Student.id)


async def roster(
    db: AsyncSession, year_id: int, class_section_id: int, on: date | None = None
) -> list[tuple[Enrollment, Student]]:
    rows = (await db.execute(roster_stmt(year_id, class_section_id, on))).all()
    return [(r[0], r[1]) for r in rows]


async def enrollment_with_student(
    db: AsyncSession, enrollment_id: int
) -> tuple[Enrollment, Student] | None:
    row = (
        await db.execute(
            select(Enrollment, Student)
            .join(Student, Student.id == Enrollment.student_id)
            .where(Enrollment.id == enrollment_id, Student.deleted_at.is_(None))
        )
    ).first()
    return (row[0], row[1]) if row else None


async def student_enrollment(db: AsyncSession, student_id: int, year_id: int) -> Enrollment | None:
    stmt = select(Enrollment).where(
        Enrollment.student_id == student_id, Enrollment.academic_year_id == year_id
    )
    return (await db.execute(stmt)).scalar_one_or_none()


async def year_containing(db: AsyncSession, day: date) -> AcademicYear | None:
    stmt = (
        select(AcademicYear)
        .where(AcademicYear.start_date <= day, AcademicYear.end_date >= day)
        .order_by(AcademicYear.is_active.desc(), AcademicYear.start_date.desc())
        .limit(1)
    )
    return (await db.execute(stmt)).scalar_one_or_none()


# --- Types / holidays / settings -----------------------------------------------------------


async def list_types(db: AsyncSession, *, active_only: bool = False) -> list[AttendanceType]:
    stmt = select(AttendanceType).order_by(AttendanceType.sort_order, AttendanceType.id)
    if active_only:
        stmt = stmt.where(AttendanceType.is_active.is_(True))
    return list((await db.execute(stmt)).scalars().all())


async def holidays_between(
    db: AsyncSession, start: date, end: date, class_section_id: int | None
) -> list[AttendanceHoliday]:
    """School-wide holidays plus those of ``class_section_id`` (if given)."""
    scope = AttendanceHoliday.class_section_id.is_(None)
    if class_section_id is not None:
        scope = or_(scope, AttendanceHoliday.class_section_id == class_section_id)
    stmt = (
        select(AttendanceHoliday)
        .where(AttendanceHoliday.date >= start, AttendanceHoliday.date <= end, scope)
        .order_by(AttendanceHoliday.date)
    )
    return list((await db.execute(stmt)).scalars().all())


def holidays_list_stmt(
    date_from: date | None, date_to: date | None, class_section_id: int | None
) -> Select[Any]:
    stmt = select(AttendanceHoliday)
    if date_from:
        stmt = stmt.where(AttendanceHoliday.date >= date_from)
    if date_to:
        stmt = stmt.where(AttendanceHoliday.date <= date_to)
    if class_section_id:
        stmt = stmt.where(AttendanceHoliday.class_section_id == class_section_id)
    return stmt


async def section_setting(
    db: AsyncSession, class_section_id: int
) -> AttendanceClassSectionSetting | None:
    stmt = select(AttendanceClassSectionSetting).where(
        AttendanceClassSectionSetting.class_section_id == class_section_id
    )
    return (await db.execute(stmt)).scalar_one_or_none()


async def all_section_settings(db: AsyncSession) -> list[AttendanceClassSectionSetting]:
    return list((await db.execute(select(AttendanceClassSectionSetting))).scalars().all())


# --- Attendance records --------------------------------------------------------------------


async def records_for(
    db: AsyncSession,
    enrollment_ids: Iterable[int],
    day: date,
    period_id: int | None,
    *,
    for_update: bool = False,
) -> dict[int, StudentAttendance]:
    ids = list(enrollment_ids)
    if not ids:
        return {}
    period_clause = (
        StudentAttendance.period_id.is_(None)
        if period_id is None
        else StudentAttendance.period_id == period_id
    )
    stmt = select(StudentAttendance).where(
        StudentAttendance.enrollment_id.in_(ids), StudentAttendance.date == day, period_clause
    )
    if for_update:
        stmt = stmt.with_for_update()
    return {r.enrollment_id: r for r in (await db.execute(stmt)).scalars().all()}


async def records_between(
    db: AsyncSession,
    enrollment_ids: Sequence[int],
    start: date,
    end: date,
    *,
    daily: bool = True,
    subject_id: int | None = None,
) -> list[StudentAttendance]:
    if not enrollment_ids:
        return []
    stmt = select(StudentAttendance).where(
        StudentAttendance.enrollment_id.in_(enrollment_ids),
        StudentAttendance.date >= start,
        StudentAttendance.date <= end,
    )
    if daily:
        stmt = stmt.where(StudentAttendance.period_id.is_(None))
    else:
        stmt = stmt.where(StudentAttendance.period_id.is_not(None))
        if subject_id is not None:
            stmt = stmt.where(StudentAttendance.subject_id == subject_id)
    return list((await db.execute(stmt)).scalars().all())


async def upsert_records(
    db: AsyncSession, values: list[dict[str, Any]], *, overwrite: bool = True
) -> int:
    """INSERT ... ON CONFLICT (enrollment, date, period) DO UPDATE / DO NOTHING."""
    if not values:
        return 0
    stmt = pg_insert(StudentAttendance).values(values)
    if overwrite:
        excluded = stmt.excluded
        stmt = stmt.on_conflict_do_update(
            constraint=ATTENDANCE_UNIQUE,
            set_={
                "attendance_type_id": excluded.attendance_type_id,
                "remark": excluded.remark,
                "in_time": excluded.in_time,
                "out_time": excluded.out_time,
                "source": excluded.source,
                "subject_id": excluded.subject_id,
                "period_label": excluded.period_label,
                "class_section_id": excluded.class_section_id,
                "leave_request_id": excluded.leave_request_id,
                "marked_by_user_id": excluded.marked_by_user_id,
                "updated_at": excluded.updated_at,
            },
        )
    else:
        stmt = stmt.on_conflict_do_nothing(constraint=ATTENDANCE_UNIQUE)
    result = await db.execute(stmt.returning(StudentAttendance.id))
    return len(result.all())


async def insert_missing_records(db: AsyncSession, values: list[dict[str, Any]]) -> list[int]:
    """INSERT ... ON CONFLICT DO NOTHING; returns the enrollment ids actually inserted."""
    if not values:
        return []
    stmt = (
        pg_insert(StudentAttendance)
        .values(values)
        .on_conflict_do_nothing(constraint=ATTENDANCE_UNIQUE)
        .returning(StudentAttendance.enrollment_id)
    )
    return [int(e) for e in (await db.execute(stmt)).scalars().all()]


# --- Leave ---------------------------------------------------------------------------------


def leave_list_stmt(
    *,
    status: LeaveStatus | None,
    class_section_id: int | None,
    year_id: int | None,
    student_ids: Iterable[int] | None = None,
    search: str | None = None,
) -> Select[Any]:
    stmt = (
        select(StudentLeaveRequest)
        .join(Enrollment, Enrollment.id == StudentLeaveRequest.enrollment_id)
        .join(Student, Student.id == Enrollment.student_id)
        .where(Student.deleted_at.is_(None))
    )
    if status:
        stmt = stmt.where(StudentLeaveRequest.status == status)
    if class_section_id:
        stmt = stmt.where(Enrollment.class_section_id == class_section_id)
    if year_id:
        stmt = stmt.where(Enrollment.academic_year_id == year_id)
    if student_ids is not None:
        stmt = stmt.where(Enrollment.student_id.in_(list(student_ids)))
    if search:
        pattern = like_pattern(search)
        stmt = stmt.where(
            or_(
                Student.first_name.ilike(pattern, escape="\\"),
                Student.last_name.ilike(pattern, escape="\\"),
                Student.admission_no.ilike(pattern, escape="\\"),
            )
        )
    return stmt


async def overlapping_leave(
    db: AsyncSession, enrollment_id: int, start: date, end: date, exclude_id: int | None = None
) -> StudentLeaveRequest | None:
    stmt = select(StudentLeaveRequest).where(
        StudentLeaveRequest.enrollment_id == enrollment_id,
        StudentLeaveRequest.status.in_([LeaveStatus.PENDING, LeaveStatus.APPROVED]),
        and_(StudentLeaveRequest.from_date <= end, StudentLeaveRequest.to_date >= start),
    )
    if exclude_id:
        stmt = stmt.where(StudentLeaveRequest.id != exclude_id)
    return (await db.execute(stmt.limit(1))).scalar_one_or_none()


async def approved_leave_on(
    db: AsyncSession, enrollment_ids: Sequence[int], day: date
) -> dict[int, int]:
    """enrollment_id -> leave_request_id for approved leave covering ``day``."""
    if not enrollment_ids:
        return {}
    stmt = select(StudentLeaveRequest.enrollment_id, StudentLeaveRequest.id).where(
        StudentLeaveRequest.enrollment_id.in_(enrollment_ids),
        StudentLeaveRequest.status == LeaveStatus.APPROVED,
        StudentLeaveRequest.from_date <= day,
        StudentLeaveRequest.to_date >= day,
    )
    return dict((await db.execute(stmt)).all())


# --- Devices -------------------------------------------------------------------------------


async def device_by_serial(db: AsyncSession, serial: str) -> AttendanceDevice | None:
    from sqlalchemy import func

    stmt = select(AttendanceDevice).where(
        func.lower(AttendanceDevice.serial_number) == serial.lower(),
        AttendanceDevice.deleted_at.is_(None),
    )
    return (await db.execute(stmt)).scalar_one_or_none()


async def existing_punches(
    db: AsyncSession, device_id: int, punch_ids: Sequence[str]
) -> dict[str, AttendanceDevicePunch]:
    stmt = select(AttendanceDevicePunch).where(
        AttendanceDevicePunch.device_id == device_id,
        AttendanceDevicePunch.punch_id.in_(list(punch_ids)),
    )
    return {p.punch_id: p for p in (await db.execute(stmt)).scalars().all()}


async def students_by_admission_no(db: AsyncSession, codes: Sequence[str]) -> dict[str, Student]:
    stmt = select(Student).where(
        Student.admission_no.in_(list(codes)), Student.deleted_at.is_(None)
    )
    return {s.admission_no: s for s in (await db.execute(stmt)).scalars().all()}
