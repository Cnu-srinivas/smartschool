"""Student bed allocations per academic year (history kept) and optional hostel fees billed
through the fees module.

Rules (see docs/rewrite/modules/transport-hostel.md):
- A room never holds more current allocations than its beds; a boys' / girls' hostel only takes
  students of that gender (when the student's gender is recorded).
- Vacating ends the row on the vacate date (the last day in the room); a transfer ends it the
  day before the new room's first day and opens a new row.
- Hostel fees are billed only when the year has a fee schedule: each period bills the room's
  ``cost_per_bed`` to the allocation active on the period's first day (else the first one that
  starts during the period). The same money rules as transport apply: lines with money on them
  are never changed or deleted, a vacate / transfer that would alter one on or after the
  effective date is refused with 409 ``paid_lines_affected``, and "Generate" keeps them.
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Sequence
from datetime import date
from decimal import Decimal
from typing import Any

from sqlalchemy import Select, and_, exists, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import audit
from app.core.db import utcnow
from app.core.deps import CurrentUser
from app.core.errors import Conflict, NotFound, ValidationFailed
from app.core.pagination import Page, PageParams, apply_sort, like_pattern, paginate
from app.modules.academic_years.models import AcademicYear
from app.modules.core_staff.models import Gender
from app.modules.core_students.models import Enrollment, EnrollmentStatus, Student
from app.modules.fees import calc as fee_calc
from app.modules.fees import service as fees_service
from app.modules.fees.models import ZERO
from app.modules.hostel import repository as repo
from app.modules.hostel.models import (
    Hostel,
    HostelAllocation,
    HostelAllocationStatus,
    HostelFeeLine,
    HostelKind,
    HostelRoom,
    HostelRoomType,
)
from app.modules.hostel.schemas import (
    HostelAllocationCreate,
    HostelAllocationRead,
    HostelAllocationResult,
    HostelAllocationTransfer,
    HostelAllocationVacate,
    HostelFeeLineRead,
    HostelGenerateRequest,
    HostelStudentDetail,
    HostelStudentRow,
    HostelSyncResult,
)
from app.modules.hostel.service import reference_day
from app.modules.transport.common import (
    CurrentLine,
    Span,
    SyncPlan,
    WantedLine,
    period_owners,
    periods_from_starts,
    plan_sync,
    shift_day,
)

SOURCE = "hostel"
ALLOCATION_FIELDS = ("room_id", "bed_label", "start_date", "end_date", "status", "note")


# --- Reads -------------------------------------------------------------------------------------


async def allocation_reads(
    db: AsyncSession, rows: Sequence[HostelAllocation]
) -> list[HostelAllocationRead]:
    if not rows:
        return []
    students = {
        s.id: s
        for s in (
            await db.execute(select(Student).where(Student.id.in_({r.student_id for r in rows})))
        ).scalars()
    }
    enrollments = {
        e.id: e
        for e in (
            await db.execute(
                select(Enrollment).where(Enrollment.id.in_({r.enrollment_id for r in rows}))
            )
        ).scalars()
    }
    rooms = {
        room.id: (room, hostel, room_type)
        for room, hostel, room_type in (
            await db.execute(
                select(HostelRoom, Hostel, HostelRoomType)
                .join(Hostel, Hostel.id == HostelRoom.hostel_id)
                .join(HostelRoomType, HostelRoomType.id == HostelRoom.room_type_id)
                .where(HostelRoom.id.in_({r.room_id for r in rows}))
            )
        ).all()
    }
    result = []
    for row in rows:
        student = students.get(row.student_id)
        enrollment = enrollments.get(row.enrollment_id)
        room, hostel, room_type = rooms[row.room_id]
        result.append(
            HostelAllocationRead(
                id=row.id,
                student_id=row.student_id,
                student_name=student.full_name if student else "",
                admission_no=student.admission_no if student else "",
                gender=student.gender.value if student and student.gender else None,
                enrollment_id=row.enrollment_id,
                class_section_label=enrollment.class_section.label if enrollment else "",
                academic_year_id=row.academic_year_id,
                hostel_id=hostel.id,
                hostel_name=hostel.name,
                room_id=room.id,
                room_no=room.room_no,
                room_type_name=room_type.name,
                bed_label=row.bed_label,
                cost_per_bed=room.cost_per_bed,
                start_date=row.start_date,
                end_date=row.end_date,
                status=row.status,
                note=row.note,
                created_at=row.created_at,
            )
        )
    return result


ALLOCATION_SORT = {
    "student_name": Student.first_name,
    "admission_no": Student.admission_no,
    "start_date": HostelAllocation.start_date,
    "end_date": HostelAllocation.end_date,
    "room_no": HostelRoom.room_no,
}


def _student_search(stmt: Select[Any], search: str | None) -> Select[Any]:
    if not search:
        return stmt
    pattern = like_pattern(search)
    return stmt.where(
        or_(
            Student.first_name.ilike(pattern, escape="\\"),
            Student.last_name.ilike(pattern, escape="\\"),
            Student.admission_no.ilike(pattern, escape="\\"),
        )
    )


async def list_allocations(
    db: AsyncSession,
    params: PageParams,
    year: AcademicYear,
    *,
    status: str,
    hostel_id: int | None,
    room_id: int | None,
    class_section_id: int | None,
    student_id: int | None,
) -> Page[HostelAllocationRead]:
    day = await reference_day(db, year)
    stmt: Select[Any] = (
        select(HostelAllocation)
        .join(Student, Student.id == HostelAllocation.student_id)
        .join(Enrollment, Enrollment.id == HostelAllocation.enrollment_id)
        .join(HostelRoom, HostelRoom.id == HostelAllocation.room_id)
        .where(HostelAllocation.academic_year_id == year.id, Student.deleted_at.is_(None))
    )
    if status == "current":
        stmt = stmt.where(repo.overlapping_from(day))
    elif status == "ended":
        stmt = stmt.where(HostelAllocation.end_date < day)
    for column, value in (
        (HostelRoom.hostel_id, hostel_id),
        (HostelAllocation.room_id, room_id),
        (Enrollment.class_section_id, class_section_id),
        (HostelAllocation.student_id, student_id),
    ):
        if value is not None:
            stmt = stmt.where(column == value)
    stmt = apply_sort(
        _student_search(stmt, params.search),
        params.sort,
        ALLOCATION_SORT,
        [Student.first_name, Student.id, HostelAllocation.start_date, HostelAllocation.id],
    )
    rows, total = await paginate(db, stmt, params)
    return Page[HostelAllocationRead](
        items=await allocation_reads(db, rows), total=total, page=params.page, size=params.size
    )


def current_allocation(rows: Sequence[HostelAllocation], day: date) -> HostelAllocation | None:
    """Active on ``day``; else the next one that starts later."""
    spans = [r for r in rows if r.end_date is None or r.end_date >= r.start_date]
    active = next(
        (r for r in spans if r.start_date <= day and (r.end_date is None or day <= r.end_date)),
        None,
    )
    if active is not None:
        return active
    upcoming = sorted((r for r in spans if r.start_date > day), key=lambda r: r.start_date)
    return upcoming[0] if upcoming else None


async def _line_reads(db: AsyncSession, lines: Sequence[HostelFeeLine]) -> list[HostelFeeLineRead]:
    states = await fees_service.external_line_states(db, [x.fee_invoice_line_id for x in lines])
    rooms = await repo.names(db, HostelRoom, HostelRoom.room_no, (x.room_id for x in lines))
    year_ids = {x.academic_year_id for x in lines}
    labels: dict[tuple[int, date], str] = {}
    for year_id in year_ids:
        for period in await repo.fee_periods(db, year_id):
            labels[(year_id, period.start_date)] = period.label
    result = []
    for line in lines:
        state = states.get(line.fee_invoice_line_id)
        if state is None:  # pragma: no cover - RESTRICT FK
            continue
        result.append(
            HostelFeeLineRead(
                period_start=line.period_start,
                label=labels.get((line.academic_year_id, line.period_start), ""),
                allocation_id=line.allocation_id,
                room_id=line.room_id,
                room_no=rooms.get(line.room_id, ""),
                fee_invoice_line_id=state.line_id,
                invoice_id=state.invoice_id,
                description=state.description,
                amount=state.amount,
                discount_amount=state.discount_amount,
                paid_amount=state.paid_amount,
                balance=state.balance if state.invoice_active else ZERO,
                due_date=state.due_date,
                status=state.status,  # type: ignore[arg-type]
                locked=state.locked,
            )
        )
    return result


def _totals(lines: Sequence[HostelFeeLineRead]) -> tuple[Decimal, Decimal, Decimal]:
    live = [x for x in lines if x.status != "void"]
    return (
        fee_calc.total(x.amount for x in live),
        fee_calc.total(x.paid_amount for x in live),
        fee_calc.total(x.balance for x in live),
    )


STUDENT_SORT = {
    "student_name": Student.first_name,
    "admission_no": Student.admission_no,
    "roll_no": Enrollment.roll_no,
}


async def list_students(
    db: AsyncSession,
    params: PageParams,
    year: AcademicYear,
    *,
    class_section_id: int | None,
    hostel_id: int | None,
    allocated: bool | None,
) -> Page[HostelStudentRow]:
    """Enrolled students of the year with their current bed and hostel fee totals."""
    day = await reference_day(db, year)
    current = and_(HostelAllocation.enrollment_id == Enrollment.id, repo.overlapping_from(day))
    stmt: Select[Any] = (
        select(Enrollment, Student)
        .join(Student, Student.id == Enrollment.student_id)
        .where(Enrollment.academic_year_id == year.id, Student.deleted_at.is_(None))
    )
    if class_section_id is not None:
        stmt = stmt.where(Enrollment.class_section_id == class_section_id)
    if allocated is True:
        stmt = stmt.where(exists().where(current))
    elif allocated is False:
        stmt = stmt.where(~exists().where(current))
    if hostel_id is not None:
        in_hostel = select(HostelRoom.id).where(HostelRoom.hostel_id == hostel_id)
        stmt = stmt.where(exists().where(current, HostelAllocation.room_id.in_(in_hostel)))
    stmt = apply_sort(
        _student_search(stmt, params.search),
        params.sort,
        STUDENT_SORT,
        [Student.first_name, Student.id],
    )
    rows, total = await paginate(db, stmt, params, scalars=False)
    enrollment_ids = [e.id for e, _ in rows]
    by_enrollment: dict[int, list[HostelAllocation]] = defaultdict(list)
    for a in await repo.enrollment_allocations(db, enrollment_ids):
        by_enrollment[a.enrollment_id].append(a)
    currents = {eid: current_allocation(items, day) for eid, items in by_enrollment.items()}
    reads = {
        r.id: r for r in await allocation_reads(db, [a for a in currents.values() if a is not None])
    }
    lines = await repo.fee_lines(db, enrollment_ids)
    owner_of = {line.fee_invoice_line_id: line.enrollment_id for line in lines}
    per_enrollment: dict[int, list[HostelFeeLineRead]] = defaultdict(list)
    for read in await _line_reads(db, lines):
        per_enrollment[owner_of[read.fee_invoice_line_id]].append(read)
    items = []
    for enrollment, student in rows:
        chosen = currents.get(enrollment.id)
        billed, paid, balance = _totals(per_enrollment.get(enrollment.id, []))
        items.append(
            HostelStudentRow(
                student_id=student.id,
                enrollment_id=enrollment.id,
                admission_no=student.admission_no,
                student_name=student.full_name,
                gender=student.gender.value if student.gender else None,
                class_section_id=enrollment.class_section_id,
                class_section_label=enrollment.class_section.label,
                roll_no=enrollment.roll_no,
                allocation=reads.get(chosen.id) if chosen else None,
                billed_total=billed,
                paid_total=paid,
                balance=balance,
            )
        )
    return Page[HostelStudentRow](items=items, total=total, page=params.page, size=params.size)


async def _student_or_404(db: AsyncSession, student_id: int) -> Student:
    student = await db.get(Student, student_id)
    if student is None or student.deleted_at is not None:
        raise NotFound("Student not found")
    return student


async def enrollment_for(db: AsyncSession, student_id: int, year_id: int) -> Enrollment | None:
    stmt = select(Enrollment).where(
        Enrollment.student_id == student_id, Enrollment.academic_year_id == year_id
    )
    return (await db.execute(stmt)).scalar_one_or_none()


async def student_detail(
    db: AsyncSession, student_id: int, year: AcademicYear
) -> HostelStudentDetail:
    student = await _student_or_404(db, student_id)
    enrollment = await enrollment_for(db, student.id, year.id)
    rows = await repo.enrollment_allocations(db, [enrollment.id]) if enrollment else []
    lines = await repo.fee_lines(db, [enrollment.id]) if enrollment else []
    line_reads = await _line_reads(db, lines)
    billed, paid, balance = _totals(line_reads)
    return HostelStudentDetail(
        student_id=student.id,
        enrollment_id=enrollment.id if enrollment else None,
        admission_no=student.admission_no,
        student_name=student.full_name,
        class_section_label=enrollment.class_section.label if enrollment else None,
        academic_year_id=year.id,
        allocations=await allocation_reads(db, rows),
        fee_lines=line_reads,
        billed_total=billed,
        paid_total=paid,
        balance=balance,
    )


# --- Fee sync ----------------------------------------------------------------------------------


async def _sync_enrollment(
    db: AsyncSession,
    actor: CurrentUser | None,
    enrollment: Enrollment,
    year: AcademicYear,
    result: HostelSyncResult,
    *,
    strict_from: date | None,
) -> SyncPlan:
    """Bring one enrollment's hostel lines in line with its allocations and the schedule."""
    schedule = await repo.fee_periods(db, year.id)
    by_start = {p.start_date: p for p in schedule}
    periods = periods_from_starts(by_start, year.end_date)
    allocations = await repo.enrollment_allocations(db, [enrollment.id])
    by_id = {a.id: a for a in allocations}
    owners = period_owners(periods, [Span(a.id, a.start_date, a.end_date) for a in allocations])
    rooms = {
        room.id: (room, hostel)
        for room, hostel in (
            await db.execute(
                select(HostelRoom, Hostel)
                .join(Hostel, Hostel.id == HostelRoom.hostel_id)
                .where(HostelRoom.id.in_({a.room_id for a in allocations}))
            )
        ).all()
    }
    wanted: dict[date, WantedLine] = {}
    unpriced: set[str] = set()
    for period in periods:
        owner_id = owners.get(period.start)
        if owner_id is None:
            continue
        allocation = by_id[owner_id]
        room, hostel = rooms[allocation.room_id]
        label = f"{hostel.name} {room.room_no}"
        if room.cost_per_bed <= 0:
            unpriced.add(label)
            continue
        row = by_start[period.start]
        wanted[period.start] = WantedLine(
            period=period.start,
            owner_id=allocation.id,
            ref_id=room.id,
            amount=room.cost_per_bed,
            due_date=row.due_date,
            fine_rule=fee_calc.dump_rule(fee_calc.parse_rule(row.fine_rule)),
            description=f"Hostel fee {row.label} ({label})"[:200],
        )
    mapped = await repo.fee_lines(db, [enrollment.id])
    states = await fees_service.external_line_states(db, [r.fee_invoice_line_id for r in mapped])
    current: dict[date, CurrentLine] = {}
    for row in mapped:
        state = states[row.fee_invoice_line_id]
        current[row.period_start] = CurrentLine(
            period=row.period_start,
            owner_id=row.allocation_id,
            ref_id=row.room_id,
            line_id=row.fee_invoice_line_id,
            amount=state.amount,
            due_date=state.due_date,
            fine_rule=state.fine_rule,
            description=state.description,
            locked=state.locked,
            void=not state.invoice_active,
        )
    plan = plan_sync(wanted, current)
    if strict_from is not None:
        # The period containing the effective date and every later one.
        first = max((p.start for p in periods if p.start <= strict_from), default=strict_from)
        blocked = plan.locked_from(first)
        if blocked:
            raise Conflict(
                "Hostel fees already paid (or discounted / fined) for some periods would change. "
                "Choose a later date, or reverse those payments first.",
                code="paid_lines_affected",
                details={"periods": [p.isoformat() for p in blocked]},
            )
    result.students += 1
    result.created += len(plan.create)
    result.updated += len(plan.update) + len(plan.repoint)
    result.removed += len(plan.remove)
    result.unchanged += plan.unchanged
    result.kept_locked += len(plan.locked)
    result.unpriced_rooms = sorted(set(result.unpriced_rooms) | unpriced)
    if not plan.changes and not plan.drop:
        return plan
    rows_by_period = {r.period_start: r for r in mapped}
    async with db.begin_nested():
        for gone in [*plan.remove, *plan.drop]:
            await db.delete(rows_by_period[gone.period])
        await db.flush()
        upserts = [
            fees_service.ExternalLine(
                description=w.description,
                amount=w.amount,
                due_date=w.due_date,
                fine_rule=w.fine_rule,
            )
            for w in plan.create
        ] + [
            fees_service.ExternalLine(
                description=w.description,
                amount=w.amount,
                due_date=w.due_date,
                fine_rule=w.fine_rule,
                line_id=c.line_id,
            )
            for c, w in plan.update
        ]
        line_ids: list[int] = []
        if upserts or plan.remove:
            line_ids = await fees_service.sync_external_lines(
                db,
                actor,
                enrollment_id=enrollment.id,
                source=SOURCE,
                lines=upserts,
                remove_line_ids=[c.line_id for c in plan.remove],
            )
        for want, line_id in zip(plan.create, line_ids, strict=False):
            existing = rows_by_period.get(want.period)
            if existing is None:
                db.add(
                    HostelFeeLine(
                        enrollment_id=enrollment.id,
                        academic_year_id=year.id,
                        student_id=enrollment.student_id,
                        period_start=want.period,
                        allocation_id=want.owner_id,
                        room_id=want.ref_id,
                        amount=want.amount,
                        fee_invoice_line_id=line_id,
                    )
                )
            else:  # the old line's invoice was cancelled: point at the new line
                existing.fee_invoice_line_id = line_id
                existing.allocation_id = want.owner_id
                existing.room_id = want.ref_id
                existing.amount = want.amount
        for have, want in [*plan.update, *plan.repoint]:
            row = rows_by_period[have.period]
            row.allocation_id = want.owner_id
            row.room_id = want.ref_id
            row.amount = have.amount if have.locked else want.amount
        await db.flush()
    return plan


def _payload(result: HostelSyncResult) -> dict[str, Any]:
    return result.model_dump(exclude={"unpriced_rooms"})


# --- Validation helpers ------------------------------------------------------------------------


async def _lock_enrollment(db: AsyncSession, enrollment_id: int) -> None:
    await db.execute(
        select(func.pg_advisory_xact_lock(func.hashtext(f"hostel.enrollment:{enrollment_id}")))
    )


def _check_in_year(day: date, year: AcademicYear, field: str) -> None:
    if not year.start_date <= day <= year.end_date:
        raise ValidationFailed(
            "The date must be within the academic year",
            code="date_outside_year",
            details={field: day.isoformat()},
        )


async def _bookable_room(
    db: AsyncSession,
    year: AcademicYear,
    room_id: int,
    student: Student,
    start: date,
    exclude_id: int | None,
) -> HostelRoom:
    room = await repo.get_room(db, room_id)
    if room is None:
        raise ValidationFailed("Unknown room", details={"room_id": room_id})
    hostel = await repo.get_hostel(db, room.hostel_id)
    if hostel is None:  # pragma: no cover - rooms of a deleted hostel are not listed
        raise ValidationFailed("Unknown room", details={"room_id": room_id})
    if not room.is_active or not hostel.is_active:
        raise Conflict("This room or its hostel is inactive", code="room_inactive")
    wanted = {HostelKind.BOYS: Gender.MALE, HostelKind.GIRLS: Gender.FEMALE}.get(hostel.kind)
    if wanted is not None and student.gender is not None and student.gender is not wanted:
        raise ValidationFailed(
            f"{hostel.name} is a {hostel.kind.value} hostel",
            code="hostel_gender_mismatch",
            details={"room_id": room_id},
        )
    # Lock the room so two clerks cannot both take the last bed.
    await db.execute(select(HostelRoom.id).where(HostelRoom.id == room.id).with_for_update())
    load = await repo.room_load_from(db, year.id, room.id, start, exclude_id)
    if load >= room.beds:
        raise Conflict(
            f"Room {room.room_no} is full ({room.beds} beds)",
            code="room_full",
            details={"beds": room.beds, "allocated": load},
        )
    return room


async def _year_of(db: AsyncSession, allocation: HostelAllocation) -> AcademicYear:
    year = await db.get(AcademicYear, allocation.academic_year_id)
    if year is None:  # pragma: no cover - RESTRICT FK
        raise NotFound("Academic year not found")
    return year


async def _open_allocation(db: AsyncSession, allocation_id: int) -> HostelAllocation:
    allocation = await repo.get_allocation(db, allocation_id, lock=True)
    if allocation is None:
        raise NotFound("Hostel allocation not found")
    if allocation.end_date is not None:
        raise Conflict("This allocation has already ended", code="allocation_closed")
    return allocation


async def _result(
    db: AsyncSession, allocation: HostelAllocation, sync: HostelSyncResult
) -> HostelAllocationResult:
    read = (await allocation_reads(db, [allocation]))[0]
    return HostelAllocationResult(allocation=read, sync=sync)


def _close(
    allocation: HostelAllocation,
    actor: CurrentUser,
    last_day: date,
    status: HostelAllocationStatus,
) -> None:
    allocation.end_date = last_day
    allocation.status = status
    allocation.ended_by_id = actor.id
    allocation.ended_at = utcnow()


# --- Mutations ---------------------------------------------------------------------------------


async def create_allocation(
    db: AsyncSession, actor: CurrentUser, data: HostelAllocationCreate, year: AcademicYear
) -> HostelAllocationResult:
    student = await _student_or_404(db, data.student_id)
    enrollment = await enrollment_for(db, student.id, year.id)
    if enrollment is None:
        raise ValidationFailed(
            "The student is not enrolled in this academic year",
            code="not_enrolled",
            details={"student_id": student.id},
        )
    if enrollment.status is not EnrollmentStatus.ACTIVE:
        raise Conflict("The student's enrollment is not active", code="enrollment_inactive")
    start = data.start_date or await reference_day(db, year)
    _check_in_year(start, year, "start_date")
    await _lock_enrollment(db, enrollment.id)
    existing = await repo.enrollment_allocations(db, [enrollment.id])
    if any(a.end_date is None for a in existing):
        raise Conflict(
            "The student already has a bed; transfer or vacate it instead",
            code="already_allocated",
        )
    if any(Span(a.id, a.start_date, a.end_date).overlaps(start, None) for a in existing):
        raise Conflict(
            "An earlier allocation is still running on that date", code="overlapping_allocation"
        )
    room = await _bookable_room(db, year, data.room_id, student, start, None)
    sync = HostelSyncResult()
    async with db.begin_nested():
        allocation = HostelAllocation(
            student_id=student.id,
            enrollment_id=enrollment.id,
            academic_year_id=year.id,
            room_id=room.id,
            bed_label=data.bed_label,
            start_date=start,
            status=HostelAllocationStatus.ACTIVE,
            note=data.note,
            created_by_id=actor.id,
        )
        db.add(allocation)
        await db.flush()
        await _sync_enrollment(db, actor, enrollment, year, sync, strict_from=start)
        await audit.record(
            db,
            actor,
            "allocate",
            "hostel_allocation",
            allocation.id,
            audit.snapshot(allocation, ALLOCATION_FIELDS)
            | {"student_id": student.id, "fees": _payload(sync)},
        )
    await db.commit()
    return await _result(db, allocation, sync)


async def transfer_allocation(
    db: AsyncSession, actor: CurrentUser, allocation_id: int, data: HostelAllocationTransfer
) -> HostelAllocationResult:
    old = await _open_allocation(db, allocation_id)
    year = await _year_of(db, old)
    _check_in_year(data.effective_date, year, "effective_date")
    if data.effective_date < old.start_date:
        raise ValidationFailed(
            "The transfer date cannot be before the allocation's start date",
            code="before_start",
            details={"effective_date": data.effective_date.isoformat()},
        )
    if data.room_id == old.room_id and data.bed_label == old.bed_label:
        raise ValidationFailed("Nothing to change", code="no_change")
    student = await _student_or_404(db, old.student_id)
    enrollment = await db.get(Enrollment, old.enrollment_id)
    if enrollment is None:  # pragma: no cover - RESTRICT FK
        raise NotFound("Enrollment not found")
    await _lock_enrollment(db, enrollment.id)
    room = await _bookable_room(db, year, data.room_id, student, data.effective_date, old.id)
    sync = HostelSyncResult()
    async with db.begin_nested():
        before = audit.snapshot(old, ALLOCATION_FIELDS)
        _close(old, actor, shift_day(data.effective_date, -1), HostelAllocationStatus.TRANSFERRED)
        await db.flush()
        new = HostelAllocation(
            student_id=old.student_id,
            enrollment_id=old.enrollment_id,
            academic_year_id=old.academic_year_id,
            room_id=room.id,
            bed_label=data.bed_label,
            start_date=data.effective_date,
            status=HostelAllocationStatus.ACTIVE,
            note=data.note,
            created_by_id=actor.id,
        )
        db.add(new)
        await db.flush()
        await _sync_enrollment(db, actor, enrollment, year, sync, strict_from=data.effective_date)
        await audit.record(
            db,
            actor,
            "transfer",
            "hostel_allocation",
            old.id,
            {
                "closed": audit.diff(before, audit.snapshot(old, ALLOCATION_FIELDS)),
                "new_allocation_id": new.id,
                "new": audit.snapshot(new, ALLOCATION_FIELDS),
                "fees": _payload(sync),
            },
        )
    await db.commit()
    return await _result(db, new, sync)


async def vacate_allocation(
    db: AsyncSession, actor: CurrentUser, allocation_id: int, data: HostelAllocationVacate
) -> HostelAllocationResult:
    allocation = await _open_allocation(db, allocation_id)
    year = await _year_of(db, allocation)
    _check_in_year(data.vacate_date, year, "vacate_date")
    if data.vacate_date < allocation.start_date:
        raise ValidationFailed(
            "The vacate date cannot be before the allocation's start date",
            code="before_start",
            details={"vacate_date": data.vacate_date.isoformat()},
        )
    enrollment = await db.get(Enrollment, allocation.enrollment_id)
    if enrollment is None:  # pragma: no cover - RESTRICT FK
        raise NotFound("Enrollment not found")
    await _lock_enrollment(db, enrollment.id)
    sync = HostelSyncResult()
    async with db.begin_nested():
        before = audit.snapshot(allocation, ALLOCATION_FIELDS)
        _close(allocation, actor, data.vacate_date, HostelAllocationStatus.VACATED)
        if data.note:
            allocation.note = data.note
        await db.flush()
        await _sync_enrollment(
            db, actor, enrollment, year, sync, strict_from=shift_day(data.vacate_date, 1)
        )
        await audit.record(
            db,
            actor,
            "vacate",
            "hostel_allocation",
            allocation.id,
            audit.diff(before, audit.snapshot(allocation, ALLOCATION_FIELDS))
            | {"fees": _payload(sync)},
        )
    await db.commit()
    return await _result(db, allocation, sync)


async def generate_fees(
    db: AsyncSession, actor: CurrentUser, data: HostelGenerateRequest, year: AcademicYear
) -> HostelSyncResult:
    """Re-sync the hostel lines of every student with a bed in the year (or one hostel)."""
    stmt = (
        select(Enrollment)
        .join(Student, Student.id == Enrollment.student_id)
        .where(
            Enrollment.academic_year_id == year.id,
            Student.deleted_at.is_(None),
            or_(
                exists().where(HostelAllocation.enrollment_id == Enrollment.id),
                exists().where(HostelFeeLine.enrollment_id == Enrollment.id),
            ),
        )
        .order_by(Enrollment.id)
    )
    if data.hostel_id is not None:
        rooms = select(HostelRoom.id).where(HostelRoom.hostel_id == data.hostel_id)
        stmt = stmt.where(
            exists().where(
                HostelAllocation.enrollment_id == Enrollment.id,
                HostelAllocation.room_id.in_(rooms),
            )
        )
    if data.student_ids is not None:
        stmt = stmt.where(Enrollment.student_id.in_(data.student_ids))
    result = HostelSyncResult()
    for enrollment in (await db.execute(stmt)).scalars().all():
        await _lock_enrollment(db, enrollment.id)
        await _sync_enrollment(db, actor, enrollment, year, result, strict_from=None)
    await audit.record(
        db,
        actor,
        "generate_fees",
        "hostel_fee_schedule",
        year.id,
        {**_payload(result), "hostel_id": data.hostel_id, "student_ids": data.student_ids},
    )
    await db.commit()
    return result
