"""Transport reports: students on transport (as of a date) and counts per route / pickup point /
vehicle. JSON or CSV. Unlike legacy, students without a vehicle are included."""

from __future__ import annotations

from collections.abc import Sequence
from datetime import date
from typing import Any

from sqlalchemy import Select, and_, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import ValidationFailed
from app.core.pagination import Page, PageParams, apply_sort, like_pattern, paginate
from app.modules.academic_years.models import AcademicYear
from app.modules.core_students.models import Enrollment, Guardian, Student, StudentGuardian
from app.modules.transport import repository as repo
from app.modules.transport.models import (
    TransportAssignment,
    TransportPickupPoint,
    TransportPickupPointFee,
    TransportRoute,
    TransportRouteStop,
    TransportRouteVehicle,
    TransportVehicle,
)
from app.modules.transport.schemas import (
    TransportReportRow,
    TransportSummary,
    TransportSummaryRow,
)
from app.modules.transport.service import reference_day

REPORT_SORT = {
    "student_name": Student.first_name,
    "admission_no": Student.admission_no,
    "route": TransportRoute.title,
    "pickup_point": TransportPickupPoint.name,
    "vehicle_no": TransportVehicle.vehicle_no,
    "pickup_time": TransportRouteStop.pickup_time,
}

CSV_HEADERS = (
    "admission_no", "student_name", "class_section", "guardian_name", "guardian_phone", "route",
    "stop_order", "pickup_point", "pickup_time", "drop_time", "distance_km", "vehicle_no",
    "driver_name", "driver_phone", "monthly_fee", "start_date", "end_date",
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


def _rows_stmt(
    year: AcademicYear,
    as_of: date,
    *,
    class_section_id: int | None,
    route_id: int | None,
    pickup_point_id: int | None,
    vehicle_id: int | None,
    search: str | None,
) -> Select[Any]:
    a = TransportAssignment
    stmt = (
        select(
            a,
            Student,
            Enrollment,
            TransportRoute,
            TransportPickupPoint,
            TransportRouteStop,
            TransportVehicle,
            TransportPickupPointFee.amount,
            Guardian,
        )
        .join(Student, Student.id == a.student_id)
        .join(Enrollment, Enrollment.id == a.enrollment_id)
        .join(TransportRoute, TransportRoute.id == a.route_id)
        .join(TransportPickupPoint, TransportPickupPoint.id == a.pickup_point_id)
        .outerjoin(
            TransportRouteStop,
            and_(
                TransportRouteStop.route_id == a.route_id,
                TransportRouteStop.pickup_point_id == a.pickup_point_id,
            ),
        )
        .outerjoin(TransportVehicle, TransportVehicle.id == a.vehicle_id)
        .outerjoin(
            TransportPickupPointFee,
            and_(
                TransportPickupPointFee.academic_year_id == a.academic_year_id,
                TransportPickupPointFee.pickup_point_id == a.pickup_point_id,
            ),
        )
        .outerjoin(
            StudentGuardian,
            and_(StudentGuardian.student_id == Student.id, StudentGuardian.is_primary.is_(True)),
        )
        .outerjoin(Guardian, Guardian.id == StudentGuardian.guardian_id)
        .where(a.academic_year_id == year.id, repo.active_on(as_of), Student.deleted_at.is_(None))
    )
    for column, value in (
        (Enrollment.class_section_id, class_section_id),
        (a.route_id, route_id),
        (a.pickup_point_id, pickup_point_id),
        (a.vehicle_id, vehicle_id),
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


def _guardian_phone(guardian: Guardian | None) -> str | None:
    if guardian is None:
        return None
    return guardian.guardian_phone or guardian.father_phone or guardian.mother_phone


def _row(raw: Sequence[Any]) -> TransportReportRow:
    assignment, student, enrollment, route, point, stop, vehicle, fee, guardian = raw
    return TransportReportRow(
        assignment_id=assignment.id,
        student_id=student.id,
        admission_no=student.admission_no,
        student_name=student.full_name,
        class_section_label=enrollment.class_section.label,
        guardian_name=guardian.display_name if guardian else None,
        guardian_phone=_guardian_phone(guardian),
        route_title=route.title,
        pickup_point_name=point.name,
        stop_order=stop.stop_order if stop else None,
        pickup_time=stop.pickup_time if stop else None,
        drop_time=stop.drop_time if stop else None,
        distance_km=stop.distance_km if stop else None,
        vehicle_no=vehicle.vehicle_no if vehicle else None,
        driver_name=vehicle.driver_name if vehicle else None,
        driver_phone=vehicle.driver_phone if vehicle else None,
        monthly_fee=fee,
        start_date=assignment.start_date,
        end_date=assignment.end_date,
    )


async def student_rows(
    db: AsyncSession,
    params: PageParams,
    year: AcademicYear,
    as_of: date,
    **filters: int | None,
) -> Page[TransportReportRow]:
    stmt = apply_sort(
        _rows_stmt(year, as_of, search=params.search, **filters),
        params.sort,
        REPORT_SORT,
        [TransportRoute.title, TransportRouteStop.stop_order, Student.first_name, Student.id],
    )
    rows, total = await paginate(db, stmt, params, scalars=False)
    return Page[TransportReportRow](
        items=[_row(r) for r in rows], total=total, page=params.page, size=params.size
    )


async def all_student_rows(
    db: AsyncSession, year: AcademicYear, as_of: date, search: str | None, **filters: int | None
) -> list[TransportReportRow]:
    stmt = _rows_stmt(year, as_of, search=search, **filters).order_by(
        TransportRoute.title, TransportRouteStop.stop_order, Student.first_name, Student.id
    )
    return [_row(r) for r in (await db.execute(stmt.limit(20_000))).all()]


def csv_values(row: TransportReportRow) -> list[Any]:
    return [
        row.admission_no, row.student_name, row.class_section_label, row.guardian_name,
        row.guardian_phone, row.route_title, row.stop_order, row.pickup_point_name,
        row.pickup_time, row.drop_time, row.distance_km, row.vehicle_no, row.driver_name,
        row.driver_phone, row.monthly_fee, row.start_date, row.end_date,
    ]  # fmt: skip


async def summary(
    db: AsyncSession, year: AcademicYear, as_of: date, group_by: str
) -> TransportSummary:
    a = TransportAssignment
    base = select(func.count()).where(
        a.academic_year_id == year.id,
        repo.active_on(as_of),
        a.student_id.in_(select(Student.id).where(Student.deleted_at.is_(None))),
    )
    rows: list[TransportSummaryRow] = []
    if group_by == "route":
        result = await db.execute(base.add_columns(a.route_id).group_by(a.route_id))
        counts = {route_id: int(n) for n, route_id in result.all()}
        fleet = (
            await db.execute(
                select(
                    TransportRouteVehicle.route_id,
                    func.count(),
                    func.coalesce(func.sum(TransportVehicle.capacity), 0),
                )
                .join(TransportVehicle, TransportVehicle.id == TransportRouteVehicle.vehicle_id)
                .where(TransportRouteVehicle.academic_year_id == year.id)
                .group_by(TransportRouteVehicle.route_id)
            )
        ).all()
        vehicles = {r: (int(n), int(c)) for r, n, c in fleet}
        routes = (
            await db.execute(
                select(TransportRoute)
                .where(TransportRoute.deleted_at.is_(None))
                .order_by(TransportRoute.title)
            )
        ).scalars()
        for route in routes:
            n, cap = vehicles.get(route.id, (0, 0))
            students = counts.get(route.id, 0)
            if not route.is_active and not students and not n:
                continue
            rows.append(
                TransportSummaryRow(
                    id=route.id,
                    label=route.title,
                    students=students,
                    vehicles=n,
                    capacity=cap if n else None,
                )
            )
    elif group_by == "pickup_point":
        result = await db.execute(base.add_columns(a.pickup_point_id).group_by(a.pickup_point_id))
        counts = {point_id: int(n) for n, point_id in result.all()}
        fees = await repo.point_fees(db, year.id)
        points = (
            await db.execute(
                select(TransportPickupPoint)
                .where(TransportPickupPoint.deleted_at.is_(None))
                .order_by(TransportPickupPoint.name)
            )
        ).scalars()
        rows = [
            TransportSummaryRow(
                id=p.id,
                label=p.name,
                students=counts.get(p.id, 0),
                monthly_fee=fees[p.id].amount if p.id in fees else None,
            )
            for p in points
        ]
    else:
        result = await db.execute(base.add_columns(a.vehicle_id).group_by(a.vehicle_id))
        counts = {vehicle_id: int(n) for n, vehicle_id in result.all()}
        in_year = select(TransportRouteVehicle.vehicle_id).where(
            TransportRouteVehicle.academic_year_id == year.id
        )
        vehicles = (
            await db.execute(
                select(TransportVehicle)
                .where(
                    TransportVehicle.deleted_at.is_(None),
                    or_(TransportVehicle.id.in_(in_year), TransportVehicle.id.in_(list(counts))),
                )
                .order_by(TransportVehicle.vehicle_no)
            )
        ).scalars()
        rows = [
            TransportSummaryRow(
                id=v.id,
                label=v.vehicle_no,
                students=counts.get(v.id, 0),
                vehicles=1,
                capacity=v.capacity,
            )
            for v in vehicles
        ]
        if counts.get(None):
            rows.append(TransportSummaryRow(id=None, label="", students=counts[None]))
    return TransportSummary(
        academic_year_id=year.id,
        as_of=as_of,
        group_by=group_by,  # type: ignore[arg-type]
        rows=rows,
        total_students=sum(r.students for r in rows),
    )
