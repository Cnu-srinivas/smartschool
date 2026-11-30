"""Transport queries (no business rules)."""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from datetime import date
from typing import Any

from sqlalchemy import ColumnElement, Select, and_, exists, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.pagination import like_pattern
from app.modules.files.models import StoredFile
from app.modules.transport.models import (
    TransportAssignment,
    TransportFeeLine,
    TransportFeeMonth,
    TransportPickupPoint,
    TransportPickupPointFee,
    TransportRoute,
    TransportRouteStop,
    TransportRouteVehicle,
    TransportVehicle,
    TransportVehicleDocument,
)


def active_on(day: date) -> ColumnElement[bool]:
    """Assignments active on ``day``."""
    return and_(
        TransportAssignment.start_date <= day,
        or_(TransportAssignment.end_date.is_(None), TransportAssignment.end_date >= day),
    )


def not_empty() -> ColumnElement[bool]:
    return or_(
        TransportAssignment.end_date.is_(None),
        TransportAssignment.end_date >= TransportAssignment.start_date,
    )


def overlapping_from(day: date) -> ColumnElement[bool]:
    """Assignments still running on or after ``day`` (open, or ending on/after it)."""
    return and_(
        not_empty(),
        or_(TransportAssignment.end_date.is_(None), TransportAssignment.end_date >= day),
    )


def _name_taken(column: Any, value: str) -> ColumnElement[bool]:
    return func.lower(column) == value.strip().lower()


# --- Vehicles ----------------------------------------------------------------------------------


def list_vehicles_stmt(search: str | None, is_active: bool | None) -> Select[Any]:
    stmt = select(TransportVehicle).where(TransportVehicle.deleted_at.is_(None))
    if is_active is not None:
        stmt = stmt.where(TransportVehicle.is_active.is_(is_active))
    if search:
        pattern = like_pattern(search)
        stmt = stmt.where(
            or_(
                TransportVehicle.vehicle_no.ilike(pattern, escape="\\"),
                TransportVehicle.model.ilike(pattern, escape="\\"),
                TransportVehicle.registration_no.ilike(pattern, escape="\\"),
                TransportVehicle.driver_name.ilike(pattern, escape="\\"),
            )
        )
    return stmt


async def get_vehicle(db: AsyncSession, vehicle_id: int) -> TransportVehicle | None:
    obj = await db.get(TransportVehicle, vehicle_id)
    return obj if obj is not None and obj.deleted_at is None else None


async def vehicle_no_taken(
    db: AsyncSession, vehicle_no: str, exclude_id: int | None = None
) -> bool:
    stmt = select(TransportVehicle.id).where(
        _name_taken(TransportVehicle.vehicle_no, vehicle_no), TransportVehicle.deleted_at.is_(None)
    )
    if exclude_id is not None:
        stmt = stmt.where(TransportVehicle.id != exclude_id)
    return (await db.execute(stmt.limit(1))).first() is not None


async def vehicle_in_use(db: AsyncSession, vehicle_id: int) -> bool:
    linked = exists().where(TransportRouteVehicle.vehicle_id == vehicle_id)
    assigned = exists().where(TransportAssignment.vehicle_id == vehicle_id)
    return bool(await db.scalar(select(or_(linked, assigned))))


async def document_counts(db: AsyncSession, vehicle_ids: Sequence[int]) -> dict[int, int]:
    if not vehicle_ids:
        return {}
    stmt = (
        select(TransportVehicleDocument.vehicle_id, func.count())
        .where(
            TransportVehicleDocument.vehicle_id.in_(vehicle_ids),
            TransportVehicleDocument.deleted_at.is_(None),
        )
        .group_by(TransportVehicleDocument.vehicle_id)
    )
    return {k: int(v) for k, v in (await db.execute(stmt)).all()}


async def active_counts(
    db: AsyncSession, column: Any, year_id: int, day: date, ids: Sequence[int]
) -> dict[int, int]:
    """Assignments active on ``day`` grouped by ``column`` (vehicle / route / pickup point)."""
    if not ids:
        return {}
    stmt = (
        select(column, func.count())
        .where(
            TransportAssignment.academic_year_id == year_id,
            column.in_(ids),
            active_on(day),
        )
        .group_by(column)
    )
    return {k: int(v) for k, v in (await db.execute(stmt)).all()}


async def documents(
    db: AsyncSession, vehicle_id: int
) -> list[tuple[TransportVehicleDocument, StoredFile]]:
    stmt = (
        select(TransportVehicleDocument, StoredFile)
        .join(StoredFile, StoredFile.id == TransportVehicleDocument.file_id)
        .where(
            TransportVehicleDocument.vehicle_id == vehicle_id,
            TransportVehicleDocument.deleted_at.is_(None),
        )
        .order_by(TransportVehicleDocument.id)
    )
    return [(row[0], row[1]) for row in (await db.execute(stmt)).all()]


async def get_document(
    db: AsyncSession, vehicle_id: int, document_id: int
) -> TransportVehicleDocument | None:
    doc = await db.get(TransportVehicleDocument, document_id)
    if doc is None or doc.vehicle_id != vehicle_id or doc.deleted_at is not None:
        return None
    return doc


# --- Routes ------------------------------------------------------------------------------------


def list_routes_stmt(search: str | None, is_active: bool | None) -> Select[Any]:
    stmt = select(TransportRoute).where(TransportRoute.deleted_at.is_(None))
    if is_active is not None:
        stmt = stmt.where(TransportRoute.is_active.is_(is_active))
    if search:
        stmt = stmt.where(TransportRoute.title.ilike(like_pattern(search), escape="\\"))
    return stmt


async def get_route(db: AsyncSession, route_id: int) -> TransportRoute | None:
    obj = await db.get(TransportRoute, route_id)
    return obj if obj is not None and obj.deleted_at is None else None


async def route_title_taken(db: AsyncSession, title: str, exclude_id: int | None = None) -> bool:
    stmt = select(TransportRoute.id).where(
        _name_taken(TransportRoute.title, title), TransportRoute.deleted_at.is_(None)
    )
    if exclude_id is not None:
        stmt = stmt.where(TransportRoute.id != exclude_id)
    return (await db.execute(stmt.limit(1))).first() is not None


async def route_in_use(db: AsyncSession, route_id: int) -> bool:
    checks = or_(
        exists().where(TransportRouteStop.route_id == route_id),
        exists().where(TransportRouteVehicle.route_id == route_id),
        exists().where(TransportAssignment.route_id == route_id),
    )
    return bool(await db.scalar(select(checks)))


async def stop_counts(db: AsyncSession, route_ids: Sequence[int]) -> dict[int, int]:
    if not route_ids:
        return {}
    stmt = (
        select(TransportRouteStop.route_id, func.count())
        .where(TransportRouteStop.route_id.in_(route_ids))
        .group_by(TransportRouteStop.route_id)
    )
    return {k: int(v) for k, v in (await db.execute(stmt)).all()}


async def route_vehicle_counts(
    db: AsyncSession, year_id: int, route_ids: Sequence[int]
) -> dict[int, int]:
    if not route_ids:
        return {}
    stmt = (
        select(TransportRouteVehicle.route_id, func.count())
        .where(
            TransportRouteVehicle.academic_year_id == year_id,
            TransportRouteVehicle.route_id.in_(route_ids),
        )
        .group_by(TransportRouteVehicle.route_id)
    )
    return {k: int(v) for k, v in (await db.execute(stmt)).all()}


# --- Pickup points -----------------------------------------------------------------------------


def list_points_stmt(search: str | None, route_id: int | None) -> Select[Any]:
    stmt = select(TransportPickupPoint).where(TransportPickupPoint.deleted_at.is_(None))
    if route_id is not None:
        stmt = stmt.where(
            exists().where(
                TransportRouteStop.pickup_point_id == TransportPickupPoint.id,
                TransportRouteStop.route_id == route_id,
            )
        )
    if search:
        pattern = like_pattern(search)
        stmt = stmt.where(
            or_(
                TransportPickupPoint.name.ilike(pattern, escape="\\"),
                TransportPickupPoint.address.ilike(pattern, escape="\\"),
            )
        )
    return stmt


async def get_point(db: AsyncSession, point_id: int) -> TransportPickupPoint | None:
    obj = await db.get(TransportPickupPoint, point_id)
    return obj if obj is not None and obj.deleted_at is None else None


async def point_name_taken(db: AsyncSession, name: str, exclude_id: int | None = None) -> bool:
    stmt = select(TransportPickupPoint.id).where(
        _name_taken(TransportPickupPoint.name, name), TransportPickupPoint.deleted_at.is_(None)
    )
    if exclude_id is not None:
        stmt = stmt.where(TransportPickupPoint.id != exclude_id)
    return (await db.execute(stmt.limit(1))).first() is not None


async def point_in_use(db: AsyncSession, point_id: int) -> bool:
    checks = or_(
        exists().where(TransportRouteStop.pickup_point_id == point_id),
        exists().where(TransportPickupPointFee.pickup_point_id == point_id),
        exists().where(TransportAssignment.pickup_point_id == point_id),
    )
    return bool(await db.scalar(select(checks)))


async def route_counts_by_point(db: AsyncSession, point_ids: Sequence[int]) -> dict[int, int]:
    if not point_ids:
        return {}
    stmt = (
        select(TransportRouteStop.pickup_point_id, func.count())
        .where(TransportRouteStop.pickup_point_id.in_(point_ids))
        .group_by(TransportRouteStop.pickup_point_id)
    )
    return {k: int(v) for k, v in (await db.execute(stmt)).all()}


async def route_titles_by_point(db: AsyncSession) -> dict[int, list[str]]:
    stmt = (
        select(TransportRouteStop.pickup_point_id, TransportRoute.title)
        .join(TransportRoute, TransportRoute.id == TransportRouteStop.route_id)
        .where(TransportRoute.deleted_at.is_(None))
        .order_by(TransportRoute.title)
    )
    result: dict[int, list[str]] = {}
    for point_id, title in (await db.execute(stmt)).all():
        result.setdefault(point_id, []).append(title)
    return result


# --- Stops -------------------------------------------------------------------------------------


async def route_stops(
    db: AsyncSession, route_id: int, *, lock: bool = False
) -> list[TransportRouteStop]:
    stmt = (
        select(TransportRouteStop)
        .where(TransportRouteStop.route_id == route_id)
        .order_by(TransportRouteStop.stop_order, TransportRouteStop.id)
        .execution_options(populate_existing=True)
    )
    if lock:
        stmt = stmt.with_for_update()
    return list((await db.execute(stmt)).scalars().all())


def list_stops_stmt(
    route_id: int | None, pickup_point_id: int | None, search: str | None
) -> Select[Any]:
    stmt = (
        select(TransportRouteStop, TransportRoute, TransportPickupPoint)
        .join(TransportRoute, TransportRoute.id == TransportRouteStop.route_id)
        .join(TransportPickupPoint, TransportPickupPoint.id == TransportRouteStop.pickup_point_id)
        .where(TransportRoute.deleted_at.is_(None))
    )
    if route_id is not None:
        stmt = stmt.where(TransportRouteStop.route_id == route_id)
    if pickup_point_id is not None:
        stmt = stmt.where(TransportRouteStop.pickup_point_id == pickup_point_id)
    if search:
        pattern = like_pattern(search)
        stmt = stmt.where(
            or_(
                TransportPickupPoint.name.ilike(pattern, escape="\\"),
                TransportRoute.title.ilike(pattern, escape="\\"),
            )
        )
    return stmt


async def stop_for(db: AsyncSession, route_id: int, point_id: int) -> TransportRouteStop | None:
    stmt = select(TransportRouteStop).where(
        TransportRouteStop.route_id == route_id, TransportRouteStop.pickup_point_id == point_id
    )
    return (await db.execute(stmt)).scalar_one_or_none()


async def stop_active_counts(
    db: AsyncSession, year_id: int, day: date, route_ids: Iterable[int]
) -> dict[tuple[int, int], int]:
    ids = sorted(set(route_ids))
    if not ids:
        return {}
    stmt = (
        select(TransportAssignment.route_id, TransportAssignment.pickup_point_id, func.count())
        .where(
            TransportAssignment.academic_year_id == year_id,
            TransportAssignment.route_id.in_(ids),
            active_on(day),
        )
        .group_by(TransportAssignment.route_id, TransportAssignment.pickup_point_id)
    )
    return {(r, p): int(n) for r, p, n in (await db.execute(stmt)).all()}


async def stop_has_current_assignments(
    db: AsyncSession, route_id: int, point_id: int, day: date
) -> bool:
    stmt = select(
        exists().where(
            TransportAssignment.route_id == route_id,
            TransportAssignment.pickup_point_id == point_id,
            overlapping_from(day),
        )
    )
    return bool(await db.scalar(stmt))


# --- Vehicles per route ------------------------------------------------------------------------


def list_route_vehicles_stmt(
    year_id: int, route_id: int | None, vehicle_id: int | None, search: str | None
) -> Select[Any]:
    stmt = (
        select(TransportRouteVehicle, TransportRoute, TransportVehicle)
        .join(TransportRoute, TransportRoute.id == TransportRouteVehicle.route_id)
        .join(TransportVehicle, TransportVehicle.id == TransportRouteVehicle.vehicle_id)
        .where(TransportRouteVehicle.academic_year_id == year_id)
    )
    if route_id is not None:
        stmt = stmt.where(TransportRouteVehicle.route_id == route_id)
    if vehicle_id is not None:
        stmt = stmt.where(TransportRouteVehicle.vehicle_id == vehicle_id)
    if search:
        pattern = like_pattern(search)
        stmt = stmt.where(
            or_(
                TransportRoute.title.ilike(pattern, escape="\\"),
                TransportVehicle.vehicle_no.ilike(pattern, escape="\\"),
            )
        )
    return stmt


async def route_vehicle_exists(
    db: AsyncSession, year_id: int, route_id: int, vehicle_id: int
) -> bool:
    stmt = select(
        exists().where(
            TransportRouteVehicle.academic_year_id == year_id,
            TransportRouteVehicle.route_id == route_id,
            TransportRouteVehicle.vehicle_id == vehicle_id,
        )
    )
    return bool(await db.scalar(stmt))


async def route_vehicles(db: AsyncSession, year_id: int, route_id: int) -> list[TransportVehicle]:
    stmt = (
        select(TransportVehicle)
        .join(TransportRouteVehicle, TransportRouteVehicle.vehicle_id == TransportVehicle.id)
        .where(
            TransportRouteVehicle.academic_year_id == year_id,
            TransportRouteVehicle.route_id == route_id,
            TransportVehicle.deleted_at.is_(None),
        )
        .order_by(TransportVehicle.vehicle_no)
    )
    return list((await db.execute(stmt)).scalars().all())


async def route_vehicle_has_current_assignments(
    db: AsyncSession, link: TransportRouteVehicle, day: date
) -> bool:
    stmt = select(
        exists().where(
            TransportAssignment.academic_year_id == link.academic_year_id,
            TransportAssignment.route_id == link.route_id,
            TransportAssignment.vehicle_id == link.vehicle_id,
            overlapping_from(day),
        )
    )
    return bool(await db.scalar(stmt))


# --- Fee master --------------------------------------------------------------------------------


async def fee_months(db: AsyncSession, year_id: int) -> list[TransportFeeMonth]:
    stmt = (
        select(TransportFeeMonth)
        .where(TransportFeeMonth.academic_year_id == year_id)
        .order_by(TransportFeeMonth.month)
        .execution_options(populate_existing=True)
    )
    return list((await db.execute(stmt)).scalars().all())


async def point_fees(db: AsyncSession, year_id: int) -> dict[int, TransportPickupPointFee]:
    stmt = (
        select(TransportPickupPointFee)
        .where(TransportPickupPointFee.academic_year_id == year_id)
        .execution_options(populate_existing=True)
    )
    return {row.pickup_point_id: row for row in (await db.execute(stmt)).scalars()}


async def billed_counts_by_month(db: AsyncSession, year_id: int) -> dict[date, int]:
    stmt = (
        select(TransportFeeLine.month, func.count())
        .where(TransportFeeLine.academic_year_id == year_id)
        .group_by(TransportFeeLine.month)
    )
    return {k: int(v) for k, v in (await db.execute(stmt)).all()}


# --- Assignments -------------------------------------------------------------------------------


async def get_assignment(
    db: AsyncSession, assignment_id: int, *, lock: bool = False
) -> TransportAssignment | None:
    stmt = (
        select(TransportAssignment)
        .where(TransportAssignment.id == assignment_id)
        .execution_options(populate_existing=True)
    )
    if lock:
        stmt = stmt.with_for_update()
    return (await db.execute(stmt)).scalar_one_or_none()


async def enrollment_assignments(
    db: AsyncSession, enrollment_ids: Sequence[int]
) -> list[TransportAssignment]:
    if not enrollment_ids:
        return []
    stmt = (
        select(TransportAssignment)
        .where(TransportAssignment.enrollment_id.in_(enrollment_ids))
        .order_by(TransportAssignment.start_date, TransportAssignment.id)
        .execution_options(populate_existing=True)
    )
    return list((await db.execute(stmt)).scalars().all())


async def vehicle_occupancy(
    db: AsyncSession, year_id: int, vehicle_id: int, start: date, exclude_id: int | None
) -> int:
    """Students on ``vehicle_id`` from ``start`` on (open rows or rows ending later)."""
    stmt = select(func.count()).where(
        TransportAssignment.academic_year_id == year_id,
        TransportAssignment.vehicle_id == vehicle_id,
        overlapping_from(start),
    )
    if exclude_id is not None:
        stmt = stmt.where(TransportAssignment.id != exclude_id)
    return int(await db.scalar(stmt) or 0)


async def max_vehicle_load(db: AsyncSession, vehicle_id: int, day: date) -> int:
    """The biggest number of current or future students on the vehicle in any one year."""
    stmt = (
        select(func.count())
        .where(TransportAssignment.vehicle_id == vehicle_id, overlapping_from(day))
        .group_by(TransportAssignment.academic_year_id)
    )
    return max((int(n) for n in (await db.execute(stmt)).scalars()), default=0)


async def fee_lines(db: AsyncSession, enrollment_ids: Sequence[int]) -> list[TransportFeeLine]:
    if not enrollment_ids:
        return []
    stmt = (
        select(TransportFeeLine)
        .where(TransportFeeLine.enrollment_id.in_(enrollment_ids))
        .order_by(TransportFeeLine.enrollment_id, TransportFeeLine.month)
        .execution_options(populate_existing=True)
    )
    return list((await db.execute(stmt)).scalars().all())


async def names(db: AsyncSession, model: Any, column: Any, ids: Iterable[int]) -> dict[int, str]:
    wanted = sorted({i for i in ids if i is not None})
    if not wanted:
        return {}
    stmt = select(model.id, column).where(model.id.in_(wanted))
    return {int(k): str(v) for k, v in (await db.execute(stmt)).all()}
