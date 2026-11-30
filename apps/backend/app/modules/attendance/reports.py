"""Attendance reports (JSON + CSV). Percentages are computed here, never in the UI.

Percentage rule (every report): ``present_days / working_days * 100`` rounded half-up to two
decimals, where ``working_days`` = marked records whose type is not a holiday type and
``present_days`` = sum of ``present_weight`` of records whose type ``counts_as_present``
(half day = 0.5). Unmarked days are not counted. ``None`` when there are no working days.
"""

from __future__ import annotations

import calendar
import csv
import io
from collections import defaultdict
from collections.abc import Iterable, Sequence
from datetime import date
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.deps import CurrentUser
from app.core.errors import NotFound, ValidationFailed
from app.core.ownership import ensure_student_access
from app.modules.academic_years.models import AcademicYear
from app.modules.attendance import repository as repo
from app.modules.attendance import service as core
from app.modules.attendance.leave_service import ensure_portal_feature
from app.modules.attendance.models import AttendanceType, StudentAttendance
from app.modules.attendance.schemas import (
    DailySummaryReport,
    DailySummaryRow,
    DayInfo,
    MonthlyRegister,
    PeriodSummaryReport,
    PeriodSummaryRow,
    PortalAttendanceMonth,
    RegisterRow,
    StudentSummaryReport,
    SummaryRow,
)
from app.modules.core_academics.models import Subject
from app.modules.core_students.models import Enrollment, EnrollmentStatus, Student

MAX_RANGE_DAYS = 366


def _month_bounds(year: int, month: int) -> tuple[date, date]:
    if not 1 <= month <= 12 or not 2000 <= year <= 2100:
        raise ValidationFailed("Invalid month", details={"field": "month"})
    return date(year, month, 1), date(year, month, calendar.monthrange(year, month)[1])


def _check_range(start: date, end: date) -> None:
    if start > end:
        raise ValidationFailed(
            "date_from must be on or before date_to", details={"field": "date_to"}
        )
    if (end - start).days + 1 > MAX_RANGE_DAYS:
        raise ValidationFailed(
            "The date range is limited to one year", details={"field": "date_to"}
        )


async def _days(
    db: AsyncSession, config: core.Config, start: date, end: date, cs_id: int | None
) -> list[DayInfo]:
    holidays = await core.holiday_map(db, start, end, cs_id)
    return [
        DayInfo(
            date=d,
            is_holiday=d in holidays,
            is_weekly_off=config.is_weekly_off(d),
            holiday_name=holidays.get(d),
        )
        for d in core.daterange(start, end)
    ]


async def _active_types(db: AsyncSession) -> tuple[dict[int, AttendanceType], list[AttendanceType]]:
    by_id = await core.types_by_id(db)
    ordered = sorted(by_id.values(), key=lambda t: (t.sort_order, t.id))
    return by_id, ordered


def _group(records: Iterable[StudentAttendance]) -> dict[int, list[StudentAttendance]]:
    grouped: dict[int, list[StudentAttendance]] = defaultdict(list)
    for r in records:
        grouped[r.enrollment_id].append(r)
    return grouped


async def monthly_register(
    db: AsyncSession, year: AcademicYear, class_section_id: int, y: int, m: int
) -> MonthlyRegister:
    start, end = _month_bounds(y, m)
    config = await core.get_config(db)
    cs = await core.class_section_or_404(db, class_section_id)
    by_id, ordered = await _active_types(db)
    days = await _days(db, config, start, end, cs.id)
    roster = await repo.roster(db, year.id, cs.id)
    records = _group(await repo.records_between(db, [e.id for e, _ in roster], start, end))
    rows = []
    for enrollment, student in roster:
        marks: dict[date, str] = {}
        tally = core.Tally.empty(ordered)
        for r in records.get(enrollment.id, []):
            t = by_id[r.attendance_type_id]
            marks[r.date] = t.short_code
            tally.add(t)
        rows.append(
            RegisterRow(
                enrollment_id=enrollment.id,
                student_id=student.id,
                admission_no=student.admission_no,
                full_name=student.full_name,
                roll_no=enrollment.roll_no,
                marks=[marks.get(d.date) for d in days],
                counts=tally.counts,
                working_days=tally.working,
                present_days=tally.present,
                percentage=tally.percentage,
            )
        )
    return MonthlyRegister(
        class_section_id=cs.id,
        class_section_label=cs.label,
        year=y,
        month=m,
        days=days,
        types=core.type_briefs(ordered),
        rows=rows,
    )


async def student_summary(
    db: AsyncSession,
    year: AcademicYear,
    class_section_id: int,
    date_from: date,
    date_to: date,
    attendance_type_id: int | None,
) -> StudentSummaryReport:
    _check_range(date_from, date_to)
    cs = await core.class_section_or_404(db, class_section_id)
    by_id, ordered = await _active_types(db)
    if attendance_type_id is not None and attendance_type_id not in by_id:
        raise ValidationFailed("Unknown attendance type", details={"field": "attendance_type_id"})
    roster = await repo.roster(db, year.id, cs.id)
    records = _group(await repo.records_between(db, [e.id for e, _ in roster], date_from, date_to))
    rows = []
    for enrollment, student in roster:
        tally = core.Tally.empty(ordered)
        for r in records.get(enrollment.id, []):
            tally.add(by_id[r.attendance_type_id])
        if attendance_type_id is not None and not tally.counts[by_id[attendance_type_id].code]:
            continue
        rows.append(
            SummaryRow(
                enrollment_id=enrollment.id,
                student_id=student.id,
                admission_no=student.admission_no,
                full_name=student.full_name,
                roll_no=enrollment.roll_no,
                counts=tally.counts,
                working_days=tally.working,
                present_days=tally.present,
                percentage=tally.percentage,
            )
        )
    return StudentSummaryReport(
        class_section_id=cs.id,
        class_section_label=cs.label,
        date_from=date_from,
        date_to=date_to,
        types=core.type_briefs(ordered),
        rows=rows,
    )


async def daily_summary(db: AsyncSession, year: AcademicYear, day: date) -> DailySummaryReport:
    by_id, ordered = await _active_types(db)
    sections = await repo.list_class_sections(db)
    enrolled_stmt = (
        select(Enrollment.class_section_id, func.count())
        .join(Student, Student.id == Enrollment.student_id)
        .where(
            Enrollment.academic_year_id == year.id,
            Enrollment.status == EnrollmentStatus.ACTIVE,
            Student.deleted_at.is_(None),
            Student.is_active.is_(True),
        )
        .group_by(Enrollment.class_section_id)
    )
    enrolled = dict((await db.execute(enrolled_stmt)).all())
    records_stmt = (
        select(StudentAttendance)
        .join(Enrollment, Enrollment.id == StudentAttendance.enrollment_id)
        .where(
            Enrollment.academic_year_id == year.id,
            StudentAttendance.date == day,
            StudentAttendance.period_id.is_(None),
        )
    )
    per_section: dict[int, list[StudentAttendance]] = defaultdict(list)
    for r in (await db.execute(records_stmt)).scalars():
        per_section[r.class_section_id].append(r)
    rows = []
    total_enrolled = total_present = total_absent = 0
    total_tally = core.Tally.empty(ordered)
    for cs in sections:
        n = enrolled.get(cs.id, 0)
        recs = per_section.get(cs.id, [])
        if not n and not recs:
            continue
        tally = core.Tally.empty(ordered)
        present = absent = 0
        for r in recs:
            t = by_id[r.attendance_type_id]
            tally.add(t)
            total_tally.add(t)
            if t.is_holiday:
                continue
            if t.counts_as_present:
                present += 1
            else:
                absent += 1
        rows.append(
            DailySummaryRow(
                class_section_id=cs.id,
                class_section_label=cs.label,
                enrolled=n,
                marked=len(recs),
                not_marked=max(n - len(recs), 0),
                present=present,
                absent=absent,
                counts=tally.counts,
                percentage=tally.percentage,
            )
        )
        total_enrolled += n
        total_present += present
        total_absent += absent
    return DailySummaryReport(
        date=day,
        types=core.type_briefs(ordered),
        rows=rows,
        total_enrolled=total_enrolled,
        total_present=total_present,
        total_absent=total_absent,
        percentage=total_tally.percentage,
    )


async def period_summary(
    db: AsyncSession,
    year: AcademicYear,
    class_section_id: int,
    date_from: date,
    date_to: date,
    subject_id: int | None,
) -> PeriodSummaryReport:
    _check_range(date_from, date_to)
    cs = await core.class_section_or_404(db, class_section_id)
    by_id, ordered = await _active_types(db)
    roster = await repo.roster(db, year.id, cs.id)
    records = await repo.records_between(
        db, [e.id for e, _ in roster], date_from, date_to, daily=False, subject_id=subject_id
    )
    subject_ids = {r.subject_id for r in records if r.subject_id}
    subjects = (
        {
            s.id: s.name
            for s in (
                await db.execute(select(Subject).where(Subject.id.in_(subject_ids)))
            ).scalars()
        }
        if subject_ids
        else {}
    )
    grouped: dict[tuple[int, int | None], core.Tally] = {}
    for r in records:
        key = (r.enrollment_id, r.subject_id)
        grouped.setdefault(key, core.Tally.empty(ordered)).add(by_id[r.attendance_type_id])
    rows = []
    for enrollment, student in roster:
        keys = sorted(
            (k for k in grouped if k[0] == enrollment.id), key=lambda k: subjects.get(k[1] or 0, "")
        )
        for key in keys:
            tally = grouped[key]
            rows.append(
                PeriodSummaryRow(
                    enrollment_id=enrollment.id,
                    student_id=student.id,
                    admission_no=student.admission_no,
                    full_name=student.full_name,
                    roll_no=enrollment.roll_no,
                    subject_id=key[1],
                    subject_name=subjects.get(key[1]) if key[1] else None,
                    counts=tally.counts,
                    working_periods=tally.working,
                    present_periods=tally.present,
                    percentage=tally.percentage,
                )
            )
    return PeriodSummaryReport(
        class_section_id=cs.id,
        class_section_label=cs.label,
        date_from=date_from,
        date_to=date_to,
        types=core.type_briefs(ordered),
        rows=rows,
    )


async def portal_month(
    db: AsyncSession,
    current: CurrentUser,
    student_id: int,
    year: AcademicYear,
    y: int,
    m: int,
) -> PortalAttendanceMonth:
    await ensure_portal_feature(db, current, "attendance", "student_attendance")
    await ensure_student_access(db, current, student_id)
    start, end = _month_bounds(y, m)
    enrollment = await repo.student_enrollment(db, student_id, year.id)
    if enrollment is None:
        raise NotFound("The student has no enrollment in this academic year")
    config = await core.get_config(db)
    by_id, ordered = await _active_types(db)
    days = await _days(db, config, start, end, enrollment.class_section_id)
    marks: dict[date, str] = {}
    tally = core.Tally.empty(ordered)
    for r in await repo.records_between(db, [enrollment.id], start, end):
        t = by_id[r.attendance_type_id]
        marks[r.date] = t.short_code
        tally.add(t)
    return PortalAttendanceMonth(
        student_id=student_id,
        year=y,
        month=m,
        days=days,
        marks=[marks.get(d.date) for d in days],
        types=core.type_briefs(ordered),
        counts=tally.counts,
        working_days=tally.working,
        present_days=tally.present,
        percentage=tally.percentage,
    )


# --- CSV -----------------------------------------------------------------------------------


def _csv(header: Sequence[str], rows: Iterable[Sequence[object]]) -> str:
    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow(header)
    for row in rows:
        writer.writerow(["" if v is None else _safe(v) for v in row])
    return buffer.getvalue()


def _safe(value: object) -> object:
    """Neutralise spreadsheet formula injection in text cells."""
    if isinstance(value, str) and value[:1] in ("=", "+", "-", "@", "\t", "\r"):
        return "'" + value
    return value


def _pct(value: Decimal | None) -> str:
    return "" if value is None else str(value)


def register_csv(report: MonthlyRegister) -> str:
    codes = [t.code for t in report.types]
    header = [
        "admission_no",
        "roll_no",
        "name",
        *[str(d.date.day) for d in report.days],
        *codes,
        "working_days",
        "present_days",
        "percentage",
    ]
    return _csv(
        header,
        (
            [
                r.admission_no,
                r.roll_no,
                r.full_name,
                *r.marks,
                *[r.counts.get(c, 0) for c in codes],
                r.working_days,
                r.present_days,
                _pct(r.percentage),
            ]
            for r in report.rows
        ),
    )


def summary_csv(report: StudentSummaryReport) -> str:
    codes = [t.code for t in report.types]
    return _csv(
        ["admission_no", "roll_no", "name", *codes, "working_days", "present_days", "percentage"],
        (
            [
                r.admission_no,
                r.roll_no,
                r.full_name,
                *[r.counts.get(c, 0) for c in codes],
                r.working_days,
                r.present_days,
                _pct(r.percentage),
            ]
            for r in report.rows
        ),
    )


def daily_csv(report: DailySummaryReport) -> str:
    return _csv(
        ["class_section", "enrolled", "marked", "not_marked", "present", "absent", "percentage"],
        (
            [
                r.class_section_label,
                r.enrolled,
                r.marked,
                r.not_marked,
                r.present,
                r.absent,
                _pct(r.percentage),
            ]
            for r in report.rows
        ),
    )


def period_csv(report: PeriodSummaryReport) -> str:
    codes = [t.code for t in report.types]
    return _csv(
        [
            "admission_no",
            "roll_no",
            "name",
            "subject",
            *codes,
            "working_periods",
            "present_periods",
            "percentage",
        ],
        (
            [
                r.admission_no,
                r.roll_no,
                r.full_name,
                r.subject_name,
                *[r.counts.get(c, 0) for c in codes],
                r.working_periods,
                r.present_periods,
                _pct(r.percentage),
            ]
            for r in report.rows
        ),
    )


def sheet_csv(rows: Iterable[Sequence[object]]) -> str:
    return _csv(["admission_no", "roll_no", "name", "type", "remark", "in_time", "out_time"], rows)
