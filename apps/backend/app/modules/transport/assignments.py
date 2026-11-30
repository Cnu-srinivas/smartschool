"""Student transport: assignments per academic year (history kept) and the transport fee lines
billed through the fees module.

Billing rules (see docs/rewrite/modules/transport-hostel.md):
- The months billed are the academic year's schedule (``transport_fee_months``); the amount is
  the fee of the student's pickup point for that year.
- A month is billed to the assignment active on its first day; when none was, to the first
  assignment that starts during the month (so a mid-month change bills that month once, on the
  old stop, and a student who joins mid-month pays for that month).
- Assigning, changing or cancelling re-syncs that student's lines at once. Lines with money on
  them (a payment allocation, even reversed, a discount, a posted fine, a carry-forward) are
  never changed or deleted: if the change would alter or remove one for a month on or after the
  effective date, the request is refused with 409 ``paid_lines_affected`` (choose a later
  effective date, or reverse the payment first). Untouched lines are re-priced or deleted.
- ``POST /transport/fees/generate`` re-syncs many students against the current master; there,
  lines with money on them are kept as they are and counted in ``kept_locked``.
"""

from __future__ import annotations

import calendar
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
from app.modules.core_students.models import Enrollment, EnrollmentStatus, Student
from app.modules.fees import calc as fee_calc
from app.modules.fees import service as fees_service
from app.modules.fees.models import ZERO
from app.modules.transport import repository as repo
from app.modules.transport.common import (
    CurrentLine,
    Span,
    SyncPlan,
    WantedLine,
    month_periods,
    month_start,
    period_owners,
    plan_sync,
    shift_day,
)
from app.modules.transport.models import (
    TransportAssignment,
    TransportAssignmentStatus,
    TransportFeeLine,
    TransportPickupPoint,
    TransportPickupPointFee,
    TransportRoute,
    TransportVehicle,
)
from app.modules.transport.schemas import (
    TransportAssignmentCancel,
    TransportAssignmentChange,
    TransportAssignmentCreate,
    TransportAssignmentRead,
    TransportAssignmentResult,
    TransportFeeLineRead,
    TransportGenerateRequest,
    TransportStudentDetail,
    TransportStudentRow,
    TransportSyncResult,
)
from app.modules.transport.service import reference_day

SOURCE = "transport"
ASSIGNMENT_FIELDS = (
    "route_id", "pickup_point_id", "vehicle_id", "start_date", "end_date", "status", "note",
)  # fmt: skip


def month_label(month: date) -> str:
    return f"{calendar.month_name[month.month]} {month.year}"


def line_description(month: date, point_name: str) -> str:
    return f"Transport fee {month_label(month)} ({point_name})"


# --- Reads -------------------------------------------------------------------------------------


async def assignment_reads(
    db: AsyncSession, rows: Sequence[TransportAssignment]
) -> list[TransportAssignmentRead]:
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
    routes = await repo.names(db, TransportRoute, TransportRoute.title, (r.route_id for r in rows))
    points = await repo.names(
        db, TransportPickupPoint, TransportPickupPoint.name, (r.pickup_point_id for r in rows)
    )
    vehicles = await repo.names(
        db,
        TransportVehicle,
        TransportVehicle.vehicle_no,
        (r.vehicle_id for r in rows if r.vehicle_id),
    )
    fee_rows = (
        await db.execute(
            select(TransportPickupPointFee).where(
                TransportPickupPointFee.academic_year_id.in_({r.academic_year_id for r in rows}),
                TransportPickupPointFee.pickup_point_id.in_({r.pickup_point_id for r in rows}),
            )
        )
    ).scalars()
    fees = {(f.academic_year_id, f.pickup_point_id): f.amount for f in fee_rows}
    result = []
    for row in rows:
        student = students.get(row.student_id)
        enrollment = enrollments.get(row.enrollment_id)
        result.append(
            TransportAssignmentRead(
                id=row.id,
                student_id=row.student_id,
                student_name=student.full_name if student else "",
                admission_no=student.admission_no if student else "",
                enrollment_id=row.enrollment_id,
                class_section_label=enrollment.class_section.label if enrollment else "",
                academic_year_id=row.academic_year_id,
                route_id=row.route_id,
                route_title=routes.get(row.route_id, ""),
                pickup_point_id=row.pickup_point_id,
                pickup_point_name=points.get(row.pickup_point_id, ""),
                vehicle_id=row.vehicle_id,
                vehicle_no=vehicles.get(row.vehicle_id) if row.vehicle_id else None,
                start_date=row.start_date,
                end_date=row.end_date,
                status=row.status,
                note=row.note,
                monthly_fee=fees.get((row.academic_year_id, row.pickup_point_id)),
                created_at=row.created_at,
            )
        )
    return result


ASSIGNMENT_SORT = {
    "student_name": Student.first_name,
    "admission_no": Student.admission_no,
    "start_date": TransportAssignment.start_date,
    "end_date": TransportAssignment.end_date,
    "created_at": TransportAssignment.created_at,
}


async def list_assignments(
    db: AsyncSession,
    params: PageParams,
    year: AcademicYear,
    *,
    status: str,
    route_id: int | None,
    pickup_point_id: int | None,
    vehicle_id: int | None,
    class_section_id: int | None,
    student_id: int | None,
) -> Page[TransportAssignmentRead]:
    day = await reference_day(db, year)
    stmt: Select[Any] = (
        select(TransportAssignment)
        .join(Student, Student.id == TransportAssignment.student_id)
        .join(Enrollment, Enrollment.id == TransportAssignment.enrollment_id)
        .where(TransportAssignment.academic_year_id == year.id, Student.deleted_at.is_(None))
    )
    if status == "current":
        stmt = stmt.where(repo.overlapping_from(day))
    elif status == "ended":
        stmt = stmt.where(TransportAssignment.end_date < day)
    for column, value in (
        (TransportAssignment.route_id, route_id),
        (TransportAssignment.pickup_point_id, pickup_point_id),
        (TransportAssignment.vehicle_id, vehicle_id),
        (Enrollment.class_section_id, class_section_id),
        (TransportAssignment.student_id, student_id),
    ):
        if value is not None:
            stmt = stmt.where(column == value)
    if params.search:
        pattern = like_pattern(params.search)
        stmt = stmt.where(
            or_(
                Student.first_name.ilike(pattern, escape="\\"),
                Student.last_name.ilike(pattern, escape="\\"),
                Student.admission_no.ilike(pattern, escape="\\"),
            )
        )
    stmt = apply_sort(
        stmt,
        params.sort,
        ASSIGNMENT_SORT,
        [Student.first_name, Student.id, TransportAssignment.start_date, TransportAssignment.id],
    )
    rows, total = await paginate(db, stmt, params)
    return Page[TransportAssignmentRead](
        items=await assignment_reads(db, rows), total=total, page=params.page, size=params.size
    )


def current_assignment(
    rows: Sequence[TransportAssignment], day: date
) -> TransportAssignment | None:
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


async def _line_reads(
    db: AsyncSession, lines: Sequence[TransportFeeLine]
) -> list[TransportFeeLineRead]:
    states = await fees_service.external_line_states(db, [x.fee_invoice_line_id for x in lines])
    points = await repo.names(
        db, TransportPickupPoint, TransportPickupPoint.name, (x.pickup_point_id for x in lines)
    )
    result = []
    for line in lines:
        state = states.get(line.fee_invoice_line_id)
        if state is None:  # pragma: no cover - RESTRICT FK
            continue
        result.append(
            TransportFeeLineRead(
                month=line.month,
                assignment_id=line.assignment_id,
                pickup_point_id=line.pickup_point_id,
                pickup_point_name=points.get(line.pickup_point_id, ""),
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


def _totals(lines: Sequence[TransportFeeLineRead]) -> tuple[Decimal, Decimal, Decimal]:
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
    route_id: int | None,
    assigned: bool | None,
) -> Page[TransportStudentRow]:
    """Enrolled students of the year with their current transport and fee totals."""
    day = await reference_day(db, year)
    current = and_(TransportAssignment.enrollment_id == Enrollment.id, repo.overlapping_from(day))
    stmt: Select[Any] = (
        select(Enrollment, Student)
        .join(Student, Student.id == Enrollment.student_id)
        .where(Enrollment.academic_year_id == year.id, Student.deleted_at.is_(None))
    )
    if class_section_id is not None:
        stmt = stmt.where(Enrollment.class_section_id == class_section_id)
    if assigned is True:
        stmt = stmt.where(exists().where(current))
    elif assigned is False:
        stmt = stmt.where(~exists().where(current))
    if route_id is not None:
        stmt = stmt.where(exists().where(current, TransportAssignment.route_id == route_id))
    if params.search:
        pattern = like_pattern(params.search)
        stmt = stmt.where(
            or_(
                Student.first_name.ilike(pattern, escape="\\"),
                Student.last_name.ilike(pattern, escape="\\"),
                Student.admission_no.ilike(pattern, escape="\\"),
            )
        )
    stmt = apply_sort(stmt, params.sort, STUDENT_SORT, [Student.first_name, Student.id])
    rows, total = await paginate(db, stmt, params, scalars=False)
    enrollment_ids = [e.id for e, _ in rows]
    by_enrollment: dict[int, list[TransportAssignment]] = defaultdict(list)
    for a in await repo.enrollment_assignments(db, enrollment_ids):
        by_enrollment[a.enrollment_id].append(a)
    currents = {eid: current_assignment(items, day) for eid, items in by_enrollment.items()}
    reads = {
        r.id: r for r in await assignment_reads(db, [a for a in currents.values() if a is not None])
    }
    lines = await repo.fee_lines(db, enrollment_ids)
    owner_of = {line.fee_invoice_line_id: line.enrollment_id for line in lines}
    per_enrollment: dict[int, list[TransportFeeLineRead]] = defaultdict(list)
    for read in await _line_reads(db, lines):
        per_enrollment[owner_of[read.fee_invoice_line_id]].append(read)
    items = []
    for enrollment, student in rows:
        chosen = currents.get(enrollment.id)
        billed, paid, balance = _totals(per_enrollment.get(enrollment.id, []))
        items.append(
            TransportStudentRow(
                student_id=student.id,
                enrollment_id=enrollment.id,
                admission_no=student.admission_no,
                student_name=student.full_name,
                class_section_id=enrollment.class_section_id,
                class_section_label=enrollment.class_section.label,
                roll_no=enrollment.roll_no,
                assignment=reads.get(chosen.id) if chosen else None,
                billed_total=billed,
                paid_total=paid,
                balance=balance,
            )
        )
    return Page[TransportStudentRow](items=items, total=total, page=params.page, size=params.size)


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
) -> TransportStudentDetail:
    student = await _student_or_404(db, student_id)
    enrollment = await enrollment_for(db, student.id, year.id)
    rows = await repo.enrollment_assignments(db, [enrollment.id]) if enrollment else []
    lines = await repo.fee_lines(db, [enrollment.id]) if enrollment else []
    line_reads = await _line_reads(db, lines)
    billed, paid, balance = _totals(line_reads)
    return TransportStudentDetail(
        student_id=student.id,
        enrollment_id=enrollment.id if enrollment else None,
        admission_no=student.admission_no,
        student_name=student.full_name,
        class_section_label=enrollment.class_section.label if enrollment else None,
        academic_year_id=year.id,
        assignments=await assignment_reads(db, rows),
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
    result: TransportSyncResult,
    *,
    strict_from: date | None,
) -> SyncPlan:
    """Bring one enrollment's transport lines in line with its assignments and the master."""
    months = await repo.fee_months(db, year.id)
    fees = await repo.point_fees(db, year.id)
    assignments = await repo.enrollment_assignments(db, [enrollment.id])
    by_id = {a.id: a for a in assignments}
    owners = period_owners(
        month_periods(m.month for m in months),
        [Span(a.id, a.start_date, a.end_date) for a in assignments],
    )
    point_names = await repo.names(
        db,
        TransportPickupPoint,
        TransportPickupPoint.name,
        (a.pickup_point_id for a in assignments),
    )
    wanted: dict[date, WantedLine] = {}
    missing: set[str] = set()
    for month in months:
        owner_id = owners.get(month.month)
        if owner_id is None:
            continue
        assignment = by_id[owner_id]
        fee = fees.get(assignment.pickup_point_id)
        point_name = point_names.get(assignment.pickup_point_id, "")
        if fee is None:
            missing.add(point_name)
            continue
        wanted[month.month] = WantedLine(
            period=month.month,
            owner_id=assignment.id,
            ref_id=assignment.pickup_point_id,
            amount=fee.amount,
            due_date=month.due_date,
            fine_rule=fee_calc.dump_rule(fee_calc.parse_rule(month.fine_rule)),
            description=line_description(month.month, point_name)[:200],
        )
    rows = await repo.fee_lines(db, [enrollment.id])
    states = await fees_service.external_line_states(db, [r.fee_invoice_line_id for r in rows])
    current: dict[date, CurrentLine] = {}
    for row in rows:
        state = states[row.fee_invoice_line_id]
        current[row.month] = CurrentLine(
            period=row.month,
            owner_id=row.assignment_id,
            ref_id=row.pickup_point_id,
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
        blocked = plan.locked_from(month_start(strict_from))
        if blocked:
            raise Conflict(
                "Fees already paid (or discounted / fined) for some months would change. "
                "Choose a later effective date, or reverse those payments first.",
                code="paid_lines_affected",
                details={"months": [m.isoformat() for m in blocked]},
            )
    result.students += 1
    result.created += len(plan.create)
    result.updated += len(plan.update) + len(plan.repoint)
    result.removed += len(plan.remove)
    result.unchanged += plan.unchanged
    result.kept_locked += len(plan.locked)
    result.missing_fee_points = sorted(set(result.missing_fee_points) | missing)
    if not plan.changes and not plan.drop:
        return plan
    rows_by_month = {r.month: r for r in rows}
    async with db.begin_nested():
        for gone in [*plan.remove, *plan.drop]:
            await db.delete(rows_by_month[gone.period])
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
            existing = rows_by_month.get(want.period)
            if existing is None:
                db.add(
                    TransportFeeLine(
                        enrollment_id=enrollment.id,
                        academic_year_id=year.id,
                        student_id=enrollment.student_id,
                        month=want.period,
                        assignment_id=want.owner_id,
                        pickup_point_id=want.ref_id,
                        amount=want.amount,
                        fee_invoice_line_id=line_id,
                    )
                )
            else:  # the old line's invoice was cancelled: point at the new line
                existing.fee_invoice_line_id = line_id
                existing.assignment_id = want.owner_id
                existing.pickup_point_id = want.ref_id
                existing.amount = want.amount
        for have, want in [*plan.update, *plan.repoint]:
            mapped = rows_by_month[have.period]
            mapped.assignment_id = want.owner_id
            mapped.pickup_point_id = want.ref_id
            mapped.amount = have.amount if have.locked else want.amount
        await db.flush()
    return plan


def _result_payload(result: TransportSyncResult) -> dict[str, Any]:
    return result.model_dump(exclude={"missing_fee_points"})


# --- Validation helpers ------------------------------------------------------------------------


async def _lock_enrollment_transport(db: AsyncSession, enrollment_id: int) -> None:
    """Serialise assignment changes of one enrollment (no double open rows / overlaps)."""
    await db.execute(
        select(func.pg_advisory_xact_lock(func.hashtext(f"transport.enrollment:{enrollment_id}")))
    )


def _check_in_year(day: date, year: AcademicYear, field: str) -> None:
    if not year.start_date <= day <= year.end_date:
        raise ValidationFailed(
            "The date must be within the academic year",
            code="date_outside_year",
            details={field: day.isoformat()},
        )


async def _target(
    db: AsyncSession,
    year: AcademicYear,
    route_id: int,
    pickup_point_id: int,
    vehicle_id: int | None,
) -> tuple[TransportRoute, TransportPickupPoint, TransportVehicle | None]:
    route = await repo.get_route(db, route_id)
    if route is None:
        raise ValidationFailed("Unknown route", details={"route_id": route_id})
    if not route.is_active:
        raise Conflict("This route is inactive", code="route_inactive")
    point = await repo.get_point(db, pickup_point_id)
    if point is None:
        raise ValidationFailed("Unknown pickup point", details={"pickup_point_id": pickup_point_id})
    if await repo.stop_for(db, route.id, point.id) is None:
        raise ValidationFailed(
            "This pickup point is not a stop of the route",
            code="not_on_route",
            details={"pickup_point_id": pickup_point_id},
        )
    vehicle = None
    if vehicle_id is not None:
        vehicle = await repo.get_vehicle(db, vehicle_id)
        if vehicle is None:
            raise ValidationFailed("Unknown vehicle", details={"vehicle_id": vehicle_id})
        if not vehicle.is_active:
            raise Conflict("This vehicle is inactive", code="vehicle_inactive")
        if not await repo.route_vehicle_exists(db, year.id, route.id, vehicle.id):
            raise ValidationFailed(
                "This vehicle does not serve the route in this academic year",
                code="vehicle_not_on_route",
                details={"vehicle_id": vehicle_id},
            )
    return route, point, vehicle


async def _check_capacity(
    db: AsyncSession,
    year: AcademicYear,
    vehicle: TransportVehicle,
    start: date,
    exclude_id: int | None,
) -> None:
    # Lock the vehicle so two clerks cannot both take the last seat.
    await db.execute(
        select(TransportVehicle.id).where(TransportVehicle.id == vehicle.id).with_for_update()
    )
    load = await repo.vehicle_occupancy(db, year.id, vehicle.id, start, exclude_id)
    if load >= vehicle.capacity:
        raise Conflict(
            f"Vehicle {vehicle.vehicle_no} is full ({vehicle.capacity} seats)",
            code="vehicle_full",
            details={"capacity": vehicle.capacity, "assigned": load},
        )


async def _year_of(db: AsyncSession, assignment: TransportAssignment) -> AcademicYear:
    year = await db.get(AcademicYear, assignment.academic_year_id)
    if year is None:  # pragma: no cover - RESTRICT FK
        raise NotFound("Academic year not found")
    return year


async def _result(
    db: AsyncSession, assignment: TransportAssignment, sync: TransportSyncResult
) -> TransportAssignmentResult:
    read = (await assignment_reads(db, [assignment]))[0]
    return TransportAssignmentResult(assignment=read, sync=sync)


# --- Mutations ---------------------------------------------------------------------------------


async def create_assignment(
    db: AsyncSession, actor: CurrentUser, data: TransportAssignmentCreate, year: AcademicYear
) -> TransportAssignmentResult:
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
    route, point, vehicle = await _target(
        db, year, data.route_id, data.pickup_point_id, data.vehicle_id
    )
    await _lock_enrollment_transport(db, enrollment.id)
    existing = await repo.enrollment_assignments(db, [enrollment.id])
    if any(a.end_date is None for a in existing):
        raise Conflict(
            "The student already has transport; change or cancel it instead",
            code="already_assigned",
        )
    if any(Span(a.id, a.start_date, a.end_date).overlaps(start, None) for a in existing):
        raise Conflict(
            "An earlier transport assignment is still running on that date",
            code="overlapping_assignment",
        )
    if vehicle is not None:
        await _check_capacity(db, year, vehicle, start, None)
    sync = TransportSyncResult()
    async with db.begin_nested():
        assignment = TransportAssignment(
            student_id=student.id,
            enrollment_id=enrollment.id,
            academic_year_id=year.id,
            route_id=route.id,
            pickup_point_id=point.id,
            vehicle_id=vehicle.id if vehicle else None,
            start_date=start,
            status=TransportAssignmentStatus.ACTIVE,
            note=data.note,
            created_by_id=actor.id,
        )
        db.add(assignment)
        await db.flush()
        await _sync_enrollment(db, actor, enrollment, year, sync, strict_from=start)
        await audit.record(
            db,
            actor,
            "assign",
            "transport_assignment",
            assignment.id,
            audit.snapshot(assignment, ASSIGNMENT_FIELDS)
            | {"student_id": student.id, "fees": _result_payload(sync)},
        )
    await db.commit()
    return await _result(db, assignment, sync)


async def _open_assignment(db: AsyncSession, assignment_id: int) -> TransportAssignment:
    assignment = await repo.get_assignment(db, assignment_id, lock=True)
    if assignment is None:
        raise NotFound("Transport assignment not found")
    if assignment.end_date is not None:
        raise Conflict("This transport assignment has already ended", code="assignment_closed")
    return assignment


def _check_effective(day: date, assignment: TransportAssignment, year: AcademicYear) -> None:
    _check_in_year(day, year, "effective_date")
    if day < assignment.start_date:
        raise ValidationFailed(
            "The effective date cannot be before the assignment's start date",
            code="before_start",
            details={"effective_date": day.isoformat()},
        )


def _close(
    assignment: TransportAssignment,
    actor: CurrentUser,
    effective: date,
    status: TransportAssignmentStatus,
) -> None:
    assignment.end_date = shift_day(effective, -1)
    assignment.status = status
    assignment.ended_by_id = actor.id
    assignment.ended_at = utcnow()


async def change_assignment(
    db: AsyncSession, actor: CurrentUser, assignment_id: int, data: TransportAssignmentChange
) -> TransportAssignmentResult:
    old = await _open_assignment(db, assignment_id)
    year = await _year_of(db, old)
    _check_effective(data.effective_date, old, year)
    if (old.route_id, old.pickup_point_id, old.vehicle_id) == (
        data.route_id,
        data.pickup_point_id,
        data.vehicle_id,
    ):
        raise ValidationFailed("Nothing to change", code="no_change")
    route, point, vehicle = await _target(
        db, year, data.route_id, data.pickup_point_id, data.vehicle_id
    )
    enrollment = await db.get(Enrollment, old.enrollment_id)
    if enrollment is None:  # pragma: no cover - RESTRICT FK
        raise NotFound("Enrollment not found")
    await _lock_enrollment_transport(db, enrollment.id)
    if vehicle is not None:
        await _check_capacity(db, year, vehicle, data.effective_date, old.id)
    sync = TransportSyncResult()
    async with db.begin_nested():
        before = audit.snapshot(old, ASSIGNMENT_FIELDS)
        _close(old, actor, data.effective_date, TransportAssignmentStatus.CHANGED)
        await db.flush()
        new = TransportAssignment(
            student_id=old.student_id,
            enrollment_id=old.enrollment_id,
            academic_year_id=old.academic_year_id,
            route_id=route.id,
            pickup_point_id=point.id,
            vehicle_id=vehicle.id if vehicle else None,
            start_date=data.effective_date,
            status=TransportAssignmentStatus.ACTIVE,
            note=data.note,
            created_by_id=actor.id,
        )
        db.add(new)
        await db.flush()
        await _sync_enrollment(db, actor, enrollment, year, sync, strict_from=data.effective_date)
        await audit.record(
            db,
            actor,
            "change",
            "transport_assignment",
            old.id,
            {
                "closed": audit.diff(before, audit.snapshot(old, ASSIGNMENT_FIELDS)),
                "new_assignment_id": new.id,
                "new": audit.snapshot(new, ASSIGNMENT_FIELDS),
                "fees": _result_payload(sync),
            },
        )
    await db.commit()
    return await _result(db, new, sync)


async def cancel_assignment(
    db: AsyncSession, actor: CurrentUser, assignment_id: int, data: TransportAssignmentCancel
) -> TransportAssignmentResult:
    assignment = await _open_assignment(db, assignment_id)
    year = await _year_of(db, assignment)
    _check_effective(data.effective_date, assignment, year)
    enrollment = await db.get(Enrollment, assignment.enrollment_id)
    if enrollment is None:  # pragma: no cover - RESTRICT FK
        raise NotFound("Enrollment not found")
    await _lock_enrollment_transport(db, enrollment.id)
    sync = TransportSyncResult()
    async with db.begin_nested():
        before = audit.snapshot(assignment, ASSIGNMENT_FIELDS)
        _close(assignment, actor, data.effective_date, TransportAssignmentStatus.CANCELLED)
        if data.note:
            assignment.note = data.note
        await db.flush()
        await _sync_enrollment(db, actor, enrollment, year, sync, strict_from=data.effective_date)
        await audit.record(
            db,
            actor,
            "cancel",
            "transport_assignment",
            assignment.id,
            audit.diff(before, audit.snapshot(assignment, ASSIGNMENT_FIELDS))
            | {"fees": _result_payload(sync)},
        )
    await db.commit()
    return await _result(db, assignment, sync)


async def generate_fees(
    db: AsyncSession, actor: CurrentUser, data: TransportGenerateRequest, year: AcademicYear
) -> TransportSyncResult:
    """Re-sync the lines of every student with transport in the year (or a class / a list)."""
    stmt = (
        select(Enrollment)
        .join(Student, Student.id == Enrollment.student_id)
        .where(
            Enrollment.academic_year_id == year.id,
            Student.deleted_at.is_(None),
            or_(
                exists().where(TransportAssignment.enrollment_id == Enrollment.id),
                exists().where(TransportFeeLine.enrollment_id == Enrollment.id),
            ),
        )
        .order_by(Enrollment.id)
    )
    if data.class_section_id is not None:
        stmt = stmt.where(Enrollment.class_section_id == data.class_section_id)
    if data.student_ids is not None:
        stmt = stmt.where(Enrollment.student_id.in_(data.student_ids))
    enrollments = list((await db.execute(stmt)).scalars().all())
    result = TransportSyncResult()
    for enrollment in enrollments:
        await _lock_enrollment_transport(db, enrollment.id)
        await _sync_enrollment(db, actor, enrollment, year, result, strict_from=None)
    await audit.record(
        db,
        actor,
        "generate_fees",
        "transport_fee_master",
        year.id,
        {
            **_result_payload(result),
            "class_section_id": data.class_section_id,
            "student_ids": data.student_ids,
        },
    )
    await db.commit()
    return result
