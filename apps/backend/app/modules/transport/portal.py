"""Student / parent portal: the student's (or linked child's) transport for the current year.

Gate: the ``transport`` module and the panel's ``transport_routes`` feature (403
``feature_disabled``), then ownership (404). Only the student's own assignment is shown, plus
public route data: the stop list and times, and the vehicle / driver contact.
"""

from __future__ import annotations

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.deps import CurrentUser, resolve_academic_year
from app.core.ownership import ensure_student_access
from app.modules.transport import repository as repo
from app.modules.transport.assignments import current_assignment, enrollment_for
from app.modules.transport.common import ensure_portal_feature
from app.modules.transport.models import TransportPickupPoint, TransportVehicle
from app.modules.transport.schemas import (
    TransportPortalAssignment,
    TransportPortalStop,
    TransportPortalVehicle,
    TransportPortalView,
)
from app.modules.transport.service import reference_day


def _vehicle(v: TransportVehicle) -> TransportPortalVehicle:
    return TransportPortalVehicle(
        vehicle_no=v.vehicle_no,
        model=v.model,
        driver_name=v.driver_name,
        driver_phone=v.driver_phone,
    )


async def portal_view(
    db: AsyncSession, current: CurrentUser, student_id: int
) -> TransportPortalView:
    await ensure_portal_feature(db, current, "transport_routes", "transport")
    await ensure_student_access(db, current, student_id)
    year = await resolve_academic_year(db, None)
    view = TransportPortalView(
        student_id=student_id,
        academic_year_id=year.id,
        academic_year_name=year.name,
        assignment=None,
        vehicles=[],
        stops=[],
    )
    enrollment = await enrollment_for(db, student_id, year.id)
    if enrollment is None:
        return view
    day = await reference_day(db, year)
    assignment = current_assignment(await repo.enrollment_assignments(db, [enrollment.id]), day)
    if assignment is None:
        return view
    route = await repo.get_route(db, assignment.route_id)
    point = await db.get(TransportPickupPoint, assignment.pickup_point_id)
    if route is None or point is None:  # pragma: no cover - RESTRICT FKs / in-use checks
        return view
    stops = await repo.route_stops(db, route.id)
    names = await repo.names(
        db, TransportPickupPoint, TransportPickupPoint.name, (s.pickup_point_id for s in stops)
    )
    mine = next((s for s in stops if s.pickup_point_id == point.id), None)
    fee = (await repo.point_fees(db, year.id)).get(point.id)
    if assignment.vehicle_id is not None:
        own = await repo.get_vehicle(db, assignment.vehicle_id)
        vehicles = [own] if own is not None else []
    else:
        vehicles = await repo.route_vehicles(db, year.id, route.id)
    view.assignment = TransportPortalAssignment(
        route_title=route.title,
        pickup_point_name=point.name,
        pickup_point_address=point.address,
        latitude=point.latitude,
        longitude=point.longitude,
        pickup_time=mine.pickup_time if mine else None,
        drop_time=mine.drop_time if mine else None,
        distance_km=mine.distance_km if mine else None,
        start_date=assignment.start_date,
        end_date=assignment.end_date,
        monthly_fee=fee.amount if fee else None,
    )
    view.vehicles = [_vehicle(v) for v in vehicles]
    view.stops = [
        TransportPortalStop(
            stop_order=s.stop_order,
            pickup_point_name=names.get(s.pickup_point_id, ""),
            pickup_time=s.pickup_time,
            drop_time=s.drop_time,
            distance_km=s.distance_km,
            is_mine=s.pickup_point_id == point.id,
        )
        for s in stops
    ]
    return view
