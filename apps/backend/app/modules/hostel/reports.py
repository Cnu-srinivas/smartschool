"""Hostel reports: occupancy per hostel or room and the students in the hostels, on a date of
the academic year (legacy listed past years' students too). JSON or CSV."""

from __future__ import annotations

from collections.abc import Sequence
from datetime import date
from decimal import ROUND_HALF_UP, Decimal
from typing import Any

from sqlalchemy import Select, and_, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import ValidationFailed
from app.core.pagination import Page, PageParams, apply_sort, like_pattern, paginate
from app.modules.academic_years.models import AcademicYear
from app.modules.core_students.models import Enrollment, Guardian, Student, StudentGuardian
from app.modules.hostel import repository as repo
from app.modules.hostel.models import Hostel, HostelAllocation, HostelRoom, HostelRoomType
from app.modules.hostel.schemas import HostelOccupancyReport, HostelOccupancyRow, HostelReportRow
from app.modules.hostel.service import reference_day

REPORT_SORT = {
    "student_name": Student.first_name,
    "admission_no": Student.admission_no,
    "hostel": Hostel.name,
    "room_no": HostelRoom.room_no,
    "start_date": HostelAllocation.start_date,
}

CSV_HEADERS = (
    "admission_no", "student_name", "gender", "class_section", "guardian_name", "guardian_phone",
    "hostel", "room_no", "floor", "room_type", "bed", "cost_per_bed", "start_date", "end_date",
)  # fmt: skip


async def as_of_date(db: AsyncSession, year: AcademicYear, as_of: date | None) -> date:
    if as_of is None:
        return await reference_day(db, year)
    if not year.start_date <= as_of <= year.end_date:
        raise ValidationFailed(
            "The date must be within the academic year",
            code="date_outside_year",
            details={"as_of": as_of.isoformat()},
        )
    return as_of


def _percent(occupied: int, beds: int) -> Decimal:
    if beds <= 0:
        return Decimal("0.00")
    return (Decimal(occupied * 100) / Decimal(beds)).quantize(
        Decimal("0.01"), rounding=ROUND_HALF_UP
    )


async def occupancy(
    db: AsyncSession, year: AcademicYear, as_of: date, group_by: str, hostel_id: int | None
) -> HostelOccupancyReport:
    stmt = (
        select(HostelRoom, Hostel, HostelRoomType)
        .join(Hostel, Hostel.id == HostelRoom.hostel_id)
        .join(HostelRoomType, HostelRoomType.id == HostelRoom.room_type_id)
        .where(HostelRoom.deleted_at.is_(None), Hostel.deleted_at.is_(None))
        .order_by(Hostel.name, HostelRoom.room_no, HostelRoom.id)
    )
    if hostel_id is not None:
        stmt = stmt.where(HostelRoom.hostel_id == hostel_id)
    rooms = (await db.execute(stmt)).all()
    taken = await repo.occupied_by_room(db, year.id, as_of, [r[0].id for r in rooms])
    rows: list[HostelOccupancyRow] = []
    if group_by == "room":
        for room, hostel, room_type in rooms:
            occupied = taken.get(room.id, 0)
            rows.append(
                HostelOccupancyRow(
                    id=room.id,
                    label=room.room_no,
                    hostel_name=hostel.name,
                    room_type_name=room_type.name,
                    beds=room.beds,
                    occupied=occupied,
                    available=max(room.beds - occupied, 0),
                    occupancy_percent=_percent(occupied, room.beds),
                )
            )
    else:
        totals: dict[int, list[Any]] = {}
        for room, hostel, _ in rooms:
            entry = totals.setdefault(hostel.id, [hostel.name, 0, 0])
            entry[1] += room.beds
            entry[2] += taken.get(room.id, 0)
        for hid, (name, beds, occupied) in totals.items():
            rows.append(
                HostelOccupancyRow(
                    id=hid,
                    label=name,
                    hostel_name=name,
                    beds=beds,
                    occupied=occupied,
                    available=max(beds - occupied, 0),
                    occupancy_percent=_percent(occupied, beds),
                )
            )
    return HostelOccupancyReport(
        academic_year_id=year.id,
        as_of=as_of,
        group_by=group_by,  # type: ignore[arg-type]
        rows=rows,
        total_beds=sum(r.beds for r in rows),
        total_occupied=sum(r.occupied for r in rows),
    )


def _rows_stmt(
    year: AcademicYear,
    as_of: date,
    *,
    hostel_id: int | None,
    room_id: int | None,
    class_section_id: int | None,
    search: str | None,
) -> Select[Any]:
    a = HostelAllocation
    stmt = (
        select(a, Student, Enrollment, HostelRoom, Hostel, HostelRoomType, Guardian)
        .join(Student, Student.id == a.student_id)
        .join(Enrollment, Enrollment.id == a.enrollment_id)
        .join(HostelRoom, HostelRoom.id == a.room_id)
        .join(Hostel, Hostel.id == HostelRoom.hostel_id)
        .join(HostelRoomType, HostelRoomType.id == HostelRoom.room_type_id)
        .outerjoin(
            StudentGuardian,
            and_(StudentGuardian.student_id == Student.id, StudentGuardian.is_primary.is_(True)),
        )
        .outerjoin(Guardian, Guardian.id == StudentGuardian.guardian_id)
        .where(a.academic_year_id == year.id, repo.active_on(as_of), Student.deleted_at.is_(None))
    )
    for column, value in (
        (HostelRoom.hostel_id, hostel_id),
        (a.room_id, room_id),
        (Enrollment.class_section_id, class_section_id),
    ):
        if value is not None:
            stmt = stmt.where(column == value)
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


def _row(raw: Sequence[Any]) -> HostelReportRow:
    allocation, student, enrollment, room, hostel, room_type, guardian = raw
    phone = None
    if guardian is not None:
        phone = guardian.guardian_phone or guardian.father_phone or guardian.mother_phone
    return HostelReportRow(
        allocation_id=allocation.id,
        student_id=student.id,
        admission_no=student.admission_no,
        student_name=student.full_name,
        gender=student.gender.value if student.gender else None,
        class_section_label=enrollment.class_section.label,
        guardian_name=guardian.display_name if guardian else None,
        guardian_phone=phone,
        hostel_name=hostel.name,
        room_no=room.room_no,
        floor=room.floor,
        room_type_name=room_type.name,
        bed_label=allocation.bed_label,
        cost_per_bed=room.cost_per_bed,
        start_date=allocation.start_date,
        end_date=allocation.end_date,
    )


async def student_rows(
    db: AsyncSession, params: PageParams, year: AcademicYear, as_of: date, **filters: int | None
) -> Page[HostelReportRow]:
    stmt = apply_sort(
        _rows_stmt(year, as_of, search=params.search, **filters),
        params.sort,
        REPORT_SORT,
        [Hostel.name, HostelRoom.room_no, Student.first_name, Student.id],
    )
    rows, total = await paginate(db, stmt, params, scalars=False)
    return Page[HostelReportRow](
        items=[_row(r) for r in rows], total=total, page=params.page, size=params.size
    )


async def all_student_rows(
    db: AsyncSession, year: AcademicYear, as_of: date, search: str | None, **filters: int | None
) -> list[HostelReportRow]:
    stmt = _rows_stmt(year, as_of, search=search, **filters).order_by(
        Hostel.name, HostelRoom.room_no, Student.first_name, Student.id
    )
    return [_row(r) for r in (await db.execute(stmt.limit(20_000))).all()]


def csv_values(row: HostelReportRow) -> list[Any]:
    return [
        row.admission_no, row.student_name, row.gender, row.class_section_label, row.guardian_name,
        row.guardian_phone, row.hostel_name, row.room_no, row.floor, row.room_type_name,
        row.bed_label, row.cost_per_bed, row.start_date, row.end_date,
    ]  # fmt: skip
