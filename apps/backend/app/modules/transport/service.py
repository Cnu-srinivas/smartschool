"""Transport masters: vehicles (+ documents), routes, pickup points, route stops, vehicles per
route and year, and the transport fee master (month schedule + fee per pickup point)."""

from __future__ import annotations

from datetime import date
from typing import Any

from fastapi import UploadFile
from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import audit
from app.core.deps import CurrentUser
from app.core.errors import Conflict, NotFound, ValidationFailed
from app.core.pagination import Page, PageParams, apply_sort, paginate
from app.core.storage import FileKind, Storage
from app.modules.academic_years.models import AcademicYear
from app.modules.dashboard.service import school_today
from app.modules.fees import calc as fee_calc
from app.modules.files import service as files_service
from app.modules.transport import repository as repo
from app.modules.transport.common import clamp, month_start, year_months
from app.modules.transport.models import (
    TransportAssignment,
    TransportFeeMonth,
    TransportPickupPoint,
    TransportPickupPointFee,
    TransportRoute,
    TransportRouteStop,
    TransportRouteVehicle,
    TransportVehicle,
    TransportVehicleDocument,
)
from app.modules.transport.schemas import (
    TransportFeeMasterRead,
    TransportFeeMonthInput,
    TransportFeeMonthRead,
    TransportFeeScheduleUpdate,
    TransportPickupPointCreate,
    TransportPickupPointRead,
    TransportPickupPointUpdate,
    TransportPointFeeRead,
    TransportPointFeesUpdate,
    TransportRouteCreate,
    TransportRouteRead,
    TransportRouteStopCreate,
    TransportRouteStopOrder,
    TransportRouteStopRead,
    TransportRouteStopUpdate,
    TransportRouteUpdate,
    TransportRouteVehicleCreate,
    TransportRouteVehicleRead,
    TransportSignedUrl,
    TransportVehicleCreate,
    TransportVehicleDocumentRead,
    TransportVehicleRead,
    TransportVehicleUpdate,
)

VEHICLE_FIELDS = (
    "vehicle_no", "model", "manufacture_year", "registration_no", "chassis_no", "capacity",
    "driver_name", "driver_licence", "driver_phone", "note", "is_active",
)  # fmt: skip
ROUTE_FIELDS = ("title", "description", "is_active")
POINT_FIELDS = ("name", "address", "latitude", "longitude")
STOP_FIELDS = ("pickup_time", "drop_time", "distance_km", "stop_order")
DOCUMENT_CATEGORY = "transport_vehicle_document"


async def reference_day(db: AsyncSession, year: AcademicYear) -> date:
    """Today, moved into the academic year (for "students today" counts and defaults)."""
    return clamp(await school_today(db), year.start_date, year.end_date)


def _not_null(changes: dict[str, Any], *keys: str) -> None:
    for key in keys:
        if key in changes and changes[key] is None:
            raise ValidationFailed(f"{key} cannot be null", details={key: "required"})


# --- Vehicles ----------------------------------------------------------------------------------

VEHICLE_SORT = {
    "vehicle_no": TransportVehicle.vehicle_no,
    "model": TransportVehicle.model,
    "capacity": TransportVehicle.capacity,
    "driver_name": TransportVehicle.driver_name,
    "created_at": TransportVehicle.created_at,
}


async def _vehicle_or_404(db: AsyncSession, vehicle_id: int) -> TransportVehicle:
    obj = await repo.get_vehicle(db, vehicle_id)
    if obj is None:
        raise NotFound("Vehicle not found")
    return obj


async def _vehicle_reads(
    db: AsyncSession, rows: list[TransportVehicle], year: AcademicYear
) -> list[TransportVehicleRead]:
    ids = [r.id for r in rows]
    docs = await repo.document_counts(db, ids)
    day = await reference_day(db, year)
    loads = await repo.active_counts(db, TransportAssignment.vehicle_id, year.id, day, ids)
    result = []
    for row in rows:
        read = TransportVehicleRead.model_validate(row)
        read.document_count = docs.get(row.id, 0)
        read.assigned_students = loads.get(row.id, 0)
        result.append(read)
    return result


async def list_vehicles(
    db: AsyncSession, params: PageParams, year: AcademicYear, is_active: bool | None
) -> Page[TransportVehicleRead]:
    stmt = apply_sort(
        repo.list_vehicles_stmt(params.search, is_active),
        params.sort,
        VEHICLE_SORT,
        [TransportVehicle.vehicle_no, TransportVehicle.id],
    )
    rows, total = await paginate(db, stmt, params)
    return Page[TransportVehicleRead](
        items=await _vehicle_reads(db, rows, year), total=total, page=params.page, size=params.size
    )


async def get_vehicle(
    db: AsyncSession, vehicle_id: int, year: AcademicYear
) -> TransportVehicleRead:
    return (await _vehicle_reads(db, [await _vehicle_or_404(db, vehicle_id)], year))[0]


async def create_vehicle(
    db: AsyncSession, actor: CurrentUser, data: TransportVehicleCreate, year: AcademicYear
) -> TransportVehicleRead:
    if await repo.vehicle_no_taken(db, data.vehicle_no):
        raise Conflict("A vehicle with this number already exists", code="duplicate_vehicle_no")
    obj = TransportVehicle(**data.model_dump())
    db.add(obj)
    await db.flush()
    await audit.record(
        db, actor, "create", "transport_vehicle", obj.id, audit.snapshot(obj, VEHICLE_FIELDS)
    )
    await db.commit()
    return await get_vehicle(db, obj.id, year)


async def update_vehicle(
    db: AsyncSession,
    actor: CurrentUser,
    vehicle_id: int,
    data: TransportVehicleUpdate,
    year: AcademicYear,
) -> TransportVehicleRead:
    obj = await _vehicle_or_404(db, vehicle_id)
    changes = data.model_dump(exclude_unset=True)
    _not_null(changes, "vehicle_no", "capacity", "is_active")
    if "vehicle_no" in changes and await repo.vehicle_no_taken(db, changes["vehicle_no"], obj.id):
        raise Conflict("A vehicle with this number already exists", code="duplicate_vehicle_no")
    if "capacity" in changes and changes["capacity"] < obj.capacity:
        load = await repo.max_vehicle_load(db, obj.id, await reference_day(db, year))
        if changes["capacity"] < load:
            raise Conflict(
                f"{load} students are assigned to this vehicle; the capacity cannot be lower",
                code="capacity_below_assigned",
                details={"assigned": load},
            )
    before = audit.snapshot(obj, VEHICLE_FIELDS)
    for key, value in changes.items():
        setattr(obj, key, value)
    await audit.record(
        db,
        actor,
        "update",
        "transport_vehicle",
        obj.id,
        audit.diff(before, audit.snapshot(obj, VEHICLE_FIELDS)),
    )
    await db.commit()
    return await get_vehicle(db, obj.id, year)


async def delete_vehicle(db: AsyncSession, actor: CurrentUser, vehicle_id: int) -> None:
    obj = await _vehicle_or_404(db, vehicle_id)
    if await repo.vehicle_in_use(db, obj.id):
        raise Conflict(
            "This vehicle is assigned to routes or students; deactivate it instead",
            code="in_use",
        )
    obj.soft_delete()
    await audit.record(
        db, actor, "delete", "transport_vehicle", obj.id, {"vehicle_no": obj.vehicle_no}
    )
    await db.commit()


# --- Vehicle documents -------------------------------------------------------------------------


async def list_documents(db: AsyncSession, vehicle_id: int) -> list[TransportVehicleDocumentRead]:
    await _vehicle_or_404(db, vehicle_id)
    return [
        TransportVehicleDocumentRead(
            id=doc.id,
            vehicle_id=doc.vehicle_id,
            title=doc.title,
            file_id=doc.file_id,
            original_name=file.original_name,
            content_type=file.content_type,
            size_bytes=file.size_bytes,
            created_at=doc.created_at,
        )
        for doc, file in await repo.documents(db, vehicle_id)
    ]


async def add_document(
    db: AsyncSession,
    storage: Storage,
    actor: CurrentUser,
    vehicle_id: int,
    title: str,
    upload: UploadFile,
) -> TransportVehicleDocumentRead:
    vehicle = await _vehicle_or_404(db, vehicle_id)
    title = title.strip()
    if not title or len(title) > 150:
        raise ValidationFailed(
            "Title is required (max 150 characters)", details={"title": "required"}
        )
    stored = await files_service.save_upload(
        db, storage, actor, upload, kind=FileKind.ANY, category=DOCUMENT_CATEGORY
    )
    doc = TransportVehicleDocument(
        vehicle_id=vehicle.id, title=title, file_id=stored.id, uploaded_by_id=actor.id
    )
    db.add(doc)
    await db.flush()
    await audit.record(
        db,
        actor,
        "add_document",
        "transport_vehicle",
        vehicle.id,
        {"document_id": doc.id, "title": title, "file_id": stored.id},
    )
    await db.commit()
    return TransportVehicleDocumentRead(
        id=doc.id,
        vehicle_id=vehicle.id,
        title=doc.title,
        file_id=stored.id,
        original_name=stored.original_name,
        content_type=stored.content_type,
        size_bytes=stored.size_bytes,
        created_at=doc.created_at,
    )


async def _document_or_404(
    db: AsyncSession, vehicle_id: int, document_id: int
) -> TransportVehicleDocument:
    await _vehicle_or_404(db, vehicle_id)
    doc = await repo.get_document(db, vehicle_id, document_id)
    if doc is None:
        raise NotFound("Document not found")
    return doc


async def document_url(db: AsyncSession, vehicle_id: int, document_id: int) -> TransportSignedUrl:
    doc = await _document_or_404(db, vehicle_id, document_id)
    url, expires_at = files_service.signed_url(doc.file_id)
    return TransportSignedUrl(url=url, expires_at=expires_at)


async def delete_document(
    db: AsyncSession, actor: CurrentUser, vehicle_id: int, document_id: int
) -> None:
    doc = await _document_or_404(db, vehicle_id, document_id)
    doc.soft_delete()
    await audit.record(
        db,
        actor,
        "delete_document",
        "transport_vehicle",
        vehicle_id,
        {"document_id": doc.id, "title": doc.title},
    )
    await db.commit()


# --- Routes ------------------------------------------------------------------------------------

ROUTE_SORT = {"title": TransportRoute.title, "created_at": TransportRoute.created_at}


async def _route_or_404(db: AsyncSession, route_id: int) -> TransportRoute:
    obj = await repo.get_route(db, route_id)
    if obj is None:
        raise NotFound("Route not found")
    return obj


async def _route_reads(
    db: AsyncSession, rows: list[TransportRoute], year: AcademicYear
) -> list[TransportRouteRead]:
    ids = [r.id for r in rows]
    stops = await repo.stop_counts(db, ids)
    vehicles = await repo.route_vehicle_counts(db, year.id, ids)
    day = await reference_day(db, year)
    students = await repo.active_counts(db, TransportAssignment.route_id, year.id, day, ids)
    result = []
    for row in rows:
        read = TransportRouteRead.model_validate(row)
        read.stop_count = stops.get(row.id, 0)
        read.vehicle_count = vehicles.get(row.id, 0)
        read.assigned_students = students.get(row.id, 0)
        result.append(read)
    return result


async def list_routes(
    db: AsyncSession, params: PageParams, year: AcademicYear, is_active: bool | None
) -> Page[TransportRouteRead]:
    stmt = apply_sort(
        repo.list_routes_stmt(params.search, is_active),
        params.sort,
        ROUTE_SORT,
        [TransportRoute.title, TransportRoute.id],
    )
    rows, total = await paginate(db, stmt, params)
    return Page[TransportRouteRead](
        items=await _route_reads(db, rows, year), total=total, page=params.page, size=params.size
    )


async def get_route(db: AsyncSession, route_id: int, year: AcademicYear) -> TransportRouteRead:
    return (await _route_reads(db, [await _route_or_404(db, route_id)], year))[0]


async def create_route(
    db: AsyncSession, actor: CurrentUser, data: TransportRouteCreate, year: AcademicYear
) -> TransportRouteRead:
    if await repo.route_title_taken(db, data.title):
        raise Conflict("A route with this title already exists", code="duplicate_title")
    obj = TransportRoute(**data.model_dump())
    db.add(obj)
    await db.flush()
    await audit.record(
        db, actor, "create", "transport_route", obj.id, audit.snapshot(obj, ROUTE_FIELDS)
    )
    await db.commit()
    return await get_route(db, obj.id, year)


async def update_route(
    db: AsyncSession,
    actor: CurrentUser,
    route_id: int,
    data: TransportRouteUpdate,
    year: AcademicYear,
) -> TransportRouteRead:
    obj = await _route_or_404(db, route_id)
    changes = data.model_dump(exclude_unset=True)
    _not_null(changes, "title", "is_active")
    if "title" in changes and await repo.route_title_taken(db, changes["title"], obj.id):
        raise Conflict("A route with this title already exists", code="duplicate_title")
    before = audit.snapshot(obj, ROUTE_FIELDS)
    for key, value in changes.items():
        setattr(obj, key, value)
    await audit.record(
        db,
        actor,
        "update",
        "transport_route",
        obj.id,
        audit.diff(before, audit.snapshot(obj, ROUTE_FIELDS)),
    )
    await db.commit()
    return await get_route(db, obj.id, year)


async def delete_route(db: AsyncSession, actor: CurrentUser, route_id: int) -> None:
    obj = await _route_or_404(db, route_id)
    if await repo.route_in_use(db, obj.id):
        raise Conflict(
            "This route has stops, vehicles or student assignments; deactivate it instead",
            code="in_use",
        )
    obj.soft_delete()
    await audit.record(db, actor, "delete", "transport_route", obj.id, {"title": obj.title})
    await db.commit()


# --- Pickup points -----------------------------------------------------------------------------

POINT_SORT = {"name": TransportPickupPoint.name, "created_at": TransportPickupPoint.created_at}


async def _point_or_404(db: AsyncSession, point_id: int) -> TransportPickupPoint:
    obj = await repo.get_point(db, point_id)
    if obj is None:
        raise NotFound("Pickup point not found")
    return obj


async def _point_reads(
    db: AsyncSession, rows: list[TransportPickupPoint]
) -> list[TransportPickupPointRead]:
    counts = await repo.route_counts_by_point(db, [r.id for r in rows])
    result = []
    for row in rows:
        read = TransportPickupPointRead.model_validate(row)
        read.route_count = counts.get(row.id, 0)
        result.append(read)
    return result


def _check_coordinates(latitude: object, longitude: object) -> None:
    if (latitude is None) != (longitude is None):
        raise ValidationFailed(
            "Give both latitude and longitude, or neither", details={"latitude": "pair"}
        )


async def list_points(
    db: AsyncSession, params: PageParams, route_id: int | None
) -> Page[TransportPickupPointRead]:
    stmt = apply_sort(
        repo.list_points_stmt(params.search, route_id),
        params.sort,
        POINT_SORT,
        [TransportPickupPoint.name, TransportPickupPoint.id],
    )
    rows, total = await paginate(db, stmt, params)
    return Page[TransportPickupPointRead](
        items=await _point_reads(db, rows), total=total, page=params.page, size=params.size
    )


async def get_point(db: AsyncSession, point_id: int) -> TransportPickupPointRead:
    return (await _point_reads(db, [await _point_or_404(db, point_id)]))[0]


async def create_point(
    db: AsyncSession, actor: CurrentUser, data: TransportPickupPointCreate
) -> TransportPickupPointRead:
    _check_coordinates(data.latitude, data.longitude)
    if await repo.point_name_taken(db, data.name):
        raise Conflict("A pickup point with this name already exists", code="duplicate_name")
    obj = TransportPickupPoint(**data.model_dump())
    db.add(obj)
    await db.flush()
    await audit.record(
        db, actor, "create", "transport_pickup_point", obj.id, audit.snapshot(obj, POINT_FIELDS)
    )
    await db.commit()
    return await get_point(db, obj.id)


async def update_point(
    db: AsyncSession, actor: CurrentUser, point_id: int, data: TransportPickupPointUpdate
) -> TransportPickupPointRead:
    obj = await _point_or_404(db, point_id)
    changes = data.model_dump(exclude_unset=True)
    _not_null(changes, "name")
    _check_coordinates(
        changes.get("latitude", obj.latitude), changes.get("longitude", obj.longitude)
    )
    if "name" in changes and await repo.point_name_taken(db, changes["name"], obj.id):
        raise Conflict("A pickup point with this name already exists", code="duplicate_name")
    before = audit.snapshot(obj, POINT_FIELDS)
    for key, value in changes.items():
        setattr(obj, key, value)
    await audit.record(
        db,
        actor,
        "update",
        "transport_pickup_point",
        obj.id,
        audit.diff(before, audit.snapshot(obj, POINT_FIELDS)),
    )
    await db.commit()
    return await get_point(db, obj.id)


async def delete_point(db: AsyncSession, actor: CurrentUser, point_id: int) -> None:
    obj = await _point_or_404(db, point_id)
    if await repo.point_in_use(db, obj.id):
        raise Conflict(
            "This pickup point is on a route, has a fee or has student assignments",
            code="in_use",
        )
    obj.soft_delete()
    await audit.record(db, actor, "delete", "transport_pickup_point", obj.id, {"name": obj.name})
    await db.commit()


# --- Route stops -------------------------------------------------------------------------------

STOP_SORT = {
    "stop_order": TransportRouteStop.stop_order,
    "route": TransportRoute.title,
    "pickup_point": TransportPickupPoint.name,
    "pickup_time": TransportRouteStop.pickup_time,
}


def _stop_read(
    stop: TransportRouteStop, route: TransportRoute, point: TransportPickupPoint, count: int
) -> TransportRouteStopRead:
    return TransportRouteStopRead(
        id=stop.id,
        route_id=route.id,
        route_title=route.title,
        pickup_point_id=point.id,
        pickup_point_name=point.name,
        address=point.address,
        latitude=point.latitude,
        longitude=point.longitude,
        stop_order=stop.stop_order,
        pickup_time=stop.pickup_time,
        drop_time=stop.drop_time,
        distance_km=stop.distance_km,
        assigned_students=count,
    )


async def list_stops(
    db: AsyncSession,
    params: PageParams,
    year: AcademicYear,
    route_id: int | None,
    pickup_point_id: int | None,
) -> Page[TransportRouteStopRead]:
    stmt = apply_sort(
        repo.list_stops_stmt(route_id, pickup_point_id, params.search),
        params.sort,
        STOP_SORT,
        [TransportRoute.title, TransportRouteStop.stop_order, TransportRouteStop.id],
    )
    rows, total = await paginate(db, stmt, params, scalars=False)
    day = await reference_day(db, year)
    counts = await repo.stop_active_counts(db, year.id, day, [r[1].id for r in rows])
    items = [
        _stop_read(stop, route, point, counts.get((route.id, point.id), 0))
        for stop, route, point in rows
    ]
    return Page[TransportRouteStopRead](
        items=items, total=total, page=params.page, size=params.size
    )


async def _stop_read_by_id(
    db: AsyncSession, stop_id: int, year: AcademicYear
) -> TransportRouteStopRead:
    stop = await db.get(TransportRouteStop, stop_id)
    if stop is None:
        raise NotFound("Stop not found")
    route = await _route_or_404(db, stop.route_id)
    point = await db.get(TransportPickupPoint, stop.pickup_point_id)
    if point is None:  # pragma: no cover - RESTRICT FK
        raise NotFound("Pickup point not found")
    day = await reference_day(db, year)
    counts = await repo.stop_active_counts(db, year.id, day, [route.id])
    return _stop_read(stop, route, point, counts.get((route.id, point.id), 0))


def _renumber(stops: list[TransportRouteStop]) -> None:
    for index, stop in enumerate(stops, start=1):
        stop.stop_order = index


async def _apply_order(db: AsyncSession, stops: list[TransportRouteStop]) -> None:
    _renumber(stops)
    await db.flush()


async def add_stop(
    db: AsyncSession,
    actor: CurrentUser,
    route_id: int,
    data: TransportRouteStopCreate,
    year: AcademicYear,
) -> TransportRouteStopRead:
    route = await _route_or_404(db, route_id)
    point = await repo.get_point(db, data.pickup_point_id)
    if point is None:
        raise ValidationFailed(
            "Unknown pickup point", details={"pickup_point_id": data.pickup_point_id}
        )
    stops = await repo.route_stops(db, route.id, lock=True)
    if any(s.pickup_point_id == point.id for s in stops):
        raise Conflict("This pickup point is already on the route", code="duplicate_stop")
    stop = TransportRouteStop(
        route_id=route.id,
        pickup_point_id=point.id,
        stop_order=len(stops) + 1,
        pickup_time=data.pickup_time,
        drop_time=data.drop_time,
        distance_km=data.distance_km,
    )
    db.add(stop)
    await db.flush()
    position = min(data.stop_order or len(stops) + 1, len(stops) + 1)
    ordered = [*stops]
    ordered.insert(position - 1, stop)
    await _apply_order(db, ordered)
    await audit.record(
        db,
        actor,
        "add_stop",
        "transport_route",
        route.id,
        {"stop_id": stop.id, "pickup_point_id": point.id} | audit.snapshot(stop, STOP_FIELDS),
    )
    await db.commit()
    return await _stop_read_by_id(db, stop.id, year)


async def update_stop(
    db: AsyncSession,
    actor: CurrentUser,
    stop_id: int,
    data: TransportRouteStopUpdate,
    year: AcademicYear,
) -> TransportRouteStopRead:
    stop = await db.get(TransportRouteStop, stop_id)
    if stop is None or await repo.get_route(db, stop.route_id) is None:
        raise NotFound("Stop not found")
    changes = data.model_dump(exclude_unset=True)
    before = audit.snapshot(stop, STOP_FIELDS)
    for key, value in changes.items():
        setattr(stop, key, value)
    await audit.record(
        db,
        actor,
        "update_stop",
        "transport_route",
        stop.route_id,
        {"stop_id": stop.id} | audit.diff(before, audit.snapshot(stop, STOP_FIELDS)),
    )
    await db.commit()
    return await _stop_read_by_id(db, stop.id, year)


async def delete_stop(db: AsyncSession, actor: CurrentUser, stop_id: int) -> None:
    stop = await db.get(TransportRouteStop, stop_id)
    if stop is None or await repo.get_route(db, stop.route_id) is None:
        raise NotFound("Stop not found")
    if await repo.stop_has_current_assignments(
        db, stop.route_id, stop.pickup_point_id, await school_today(db)
    ):
        raise Conflict(
            "Students use this stop now or later; change or cancel their transport first",
            code="in_use",
        )
    route_id, point_id = stop.route_id, stop.pickup_point_id
    await db.delete(stop)
    await db.flush()
    remaining = await repo.route_stops(db, route_id, lock=True)
    await _apply_order(db, remaining)
    await audit.record(
        db,
        actor,
        "remove_stop",
        "transport_route",
        route_id,
        {"stop_id": stop_id, "pickup_point_id": point_id},
    )
    await db.commit()


async def reorder_stops(
    db: AsyncSession,
    actor: CurrentUser,
    route_id: int,
    data: TransportRouteStopOrder,
    year: AcademicYear,
) -> list[TransportRouteStopRead]:
    route = await _route_or_404(db, route_id)
    stops = await repo.route_stops(db, route.id, lock=True)
    by_id = {s.id: s for s in stops}
    if len(data.stop_ids) != len(set(data.stop_ids)) or set(data.stop_ids) != set(by_id):
        raise ValidationFailed(
            "Send every stop of the route exactly once",
            code="invalid_order",
            details={"stop_ids": sorted(by_id)},
        )
    await _apply_order(db, [by_id[i] for i in data.stop_ids])
    await audit.record(
        db, actor, "reorder_stops", "transport_route", route.id, {"stop_ids": data.stop_ids}
    )
    await db.commit()
    page = await list_stops(db, PageParams(page=1, size=500), year, route.id, None)
    return page.items


# --- Vehicles per route ------------------------------------------------------------------------

ROUTE_VEHICLE_SORT = {"route": TransportRoute.title, "vehicle_no": TransportVehicle.vehicle_no}


def _route_vehicle_read(
    link: TransportRouteVehicle, route: TransportRoute, vehicle: TransportVehicle, count: int
) -> TransportRouteVehicleRead:
    return TransportRouteVehicleRead(
        id=link.id,
        academic_year_id=link.academic_year_id,
        route_id=route.id,
        route_title=route.title,
        vehicle_id=vehicle.id,
        vehicle_no=vehicle.vehicle_no,
        vehicle_model=vehicle.model,
        capacity=vehicle.capacity,
        driver_name=vehicle.driver_name,
        driver_phone=vehicle.driver_phone,
        assigned_students=count,
    )


async def _route_vehicle_counts(
    db: AsyncSession, year: AcademicYear, links: list[TransportRouteVehicle]
) -> dict[tuple[int, int], int]:
    if not links:
        return {}
    day = await reference_day(db, year)
    stmt = (
        select(TransportAssignment.route_id, TransportAssignment.vehicle_id, func.count())
        .where(
            TransportAssignment.academic_year_id == year.id,
            TransportAssignment.vehicle_id.in_({link.vehicle_id for link in links}),
            repo.active_on(day),
        )
        .group_by(TransportAssignment.route_id, TransportAssignment.vehicle_id)
    )
    return {(r, v): int(n) for r, v, n in (await db.execute(stmt)).all()}


async def list_route_vehicles(
    db: AsyncSession,
    params: PageParams,
    year: AcademicYear,
    route_id: int | None,
    vehicle_id: int | None,
) -> Page[TransportRouteVehicleRead]:
    stmt = apply_sort(
        repo.list_route_vehicles_stmt(year.id, route_id, vehicle_id, params.search),
        params.sort,
        ROUTE_VEHICLE_SORT,
        [TransportRoute.title, TransportVehicle.vehicle_no, TransportRouteVehicle.id],
    )
    rows, total = await paginate(db, stmt, params, scalars=False)
    counts = await _route_vehicle_counts(db, year, [r[0] for r in rows])
    items = [
        _route_vehicle_read(link, route, vehicle, counts.get((route.id, vehicle.id), 0))
        for link, route, vehicle in rows
    ]
    return Page[TransportRouteVehicleRead](
        items=items, total=total, page=params.page, size=params.size
    )


async def add_route_vehicle(
    db: AsyncSession, actor: CurrentUser, data: TransportRouteVehicleCreate, year: AcademicYear
) -> TransportRouteVehicleRead:
    route = await repo.get_route(db, data.route_id)
    if route is None:
        raise ValidationFailed("Unknown route", details={"route_id": data.route_id})
    vehicle = await repo.get_vehicle(db, data.vehicle_id)
    if vehicle is None:
        raise ValidationFailed("Unknown vehicle", details={"vehicle_id": data.vehicle_id})
    if not route.is_active or not vehicle.is_active:
        raise Conflict("The route or the vehicle is inactive", code="inactive")
    if await repo.route_vehicle_exists(db, year.id, route.id, vehicle.id):
        raise Conflict(
            "This vehicle already serves the route in this academic year", code="duplicate"
        )
    link = TransportRouteVehicle(academic_year_id=year.id, route_id=route.id, vehicle_id=vehicle.id)
    db.add(link)
    await db.flush()
    await audit.record(
        db,
        actor,
        "assign_vehicle",
        "transport_route",
        route.id,
        {"route_vehicle_id": link.id, "vehicle_id": vehicle.id, "academic_year_id": year.id},
    )
    await db.commit()
    return _route_vehicle_read(link, route, vehicle, 0)


async def remove_route_vehicle(db: AsyncSession, actor: CurrentUser, link_id: int) -> None:
    link = await db.get(TransportRouteVehicle, link_id)
    if link is None:
        raise NotFound("Route vehicle not found")
    if await repo.route_vehicle_has_current_assignments(db, link, await school_today(db)):
        raise Conflict(
            "Students ride this vehicle on this route now or later; change their transport first",
            code="in_use",
        )
    payload = {
        "route_vehicle_id": link.id,
        "vehicle_id": link.vehicle_id,
        "academic_year_id": link.academic_year_id,
    }
    route_id = link.route_id
    await db.delete(link)
    await audit.record(db, actor, "unassign_vehicle", "transport_route", route_id, payload)
    await db.commit()


# --- Fee master --------------------------------------------------------------------------------


async def fee_master(db: AsyncSession, year: AcademicYear) -> TransportFeeMasterRead:
    months = await repo.fee_months(db, year.id)
    billed = await repo.billed_counts_by_month(db, year.id)
    fees = await repo.point_fees(db, year.id)
    points = (
        (
            await db.execute(
                select(TransportPickupPoint)
                .where(TransportPickupPoint.deleted_at.is_(None))
                .order_by(TransportPickupPoint.name)
            )
        )
        .scalars()
        .all()
    )
    routes = await repo.route_titles_by_point(db)
    day = await reference_day(db, year)
    students = await repo.active_counts(
        db, TransportAssignment.pickup_point_id, year.id, day, [p.id for p in points]
    )
    return TransportFeeMasterRead(
        academic_year_id=year.id,
        academic_year_name=year.name,
        year_start=year.start_date,
        year_end=year.end_date,
        available_months=year_months(year.start_date, year.end_date),
        months=[
            TransportFeeMonthRead(
                id=m.id,
                month=m.month,
                due_date=m.due_date,
                fine_rule=fee_calc.parse_rule(m.fine_rule),
                billed_lines=billed.get(m.month, 0),
            )
            for m in months
        ],
        pickup_point_fees=[
            TransportPointFeeRead(
                pickup_point_id=p.id,
                pickup_point_name=p.name,
                amount=fees[p.id].amount if p.id in fees else None,
                route_titles=routes.get(p.id, []),
                assigned_students=students.get(p.id, 0),
            )
            for p in points
        ],
    )


async def replace_schedule(
    db: AsyncSession, actor: CurrentUser, data: TransportFeeScheduleUpdate, year: AcademicYear
) -> TransportFeeMasterRead:
    """Replace the billed months. Lines already generated are snapshots: run "Generate"
    (``POST /transport/fees/generate``) to apply the new schedule to unpaid lines."""
    allowed = set(year_months(year.start_date, year.end_date))
    wanted: dict[date, TransportFeeMonthInput] = {}
    for item in data.months:
        month = month_start(item.month)
        if month not in allowed:
            raise ValidationFailed(
                "Months must be within the academic year",
                code="month_outside_year",
                details={"month": month.isoformat()},
            )
        if month in wanted:
            raise ValidationFailed(
                "A month is listed twice",
                code="duplicate_month",
                details={"month": month.isoformat()},
            )
        wanted[month] = item
    existing = {m.month: m for m in await repo.fee_months(db, year.id)}
    before = [
        {"month": m.isoformat(), "due_date": r.due_date.isoformat(), "fine_rule": r.fine_rule}
        for m, r in sorted(existing.items())
    ]
    for month, row in existing.items():
        if month not in wanted:
            await db.delete(row)
    for month, item in sorted(wanted.items()):
        rule = fee_calc.dump_rule(item.fine_rule)
        row = existing.get(month)
        if row is None:
            db.add(
                TransportFeeMonth(
                    academic_year_id=year.id, month=month, due_date=item.due_date, fine_rule=rule
                )
            )
        else:
            row.due_date = item.due_date
            row.fine_rule = rule
    await db.flush()
    after = [
        {
            "month": m.isoformat(),
            "due_date": i.due_date.isoformat(),
            "fine_rule": fee_calc.dump_rule(i.fine_rule),
        }
        for m, i in sorted(wanted.items())
    ]
    await audit.record(
        db,
        actor,
        "update_schedule",
        "transport_fee_master",
        year.id,
        {"months": {"from": before, "to": after}},
    )
    await db.commit()
    return await fee_master(db, year)


async def replace_point_fees(
    db: AsyncSession, actor: CurrentUser, data: TransportPointFeesUpdate, year: AcademicYear
) -> TransportFeeMasterRead:
    ids = [f.pickup_point_id for f in data.fees]
    if len(ids) != len(set(ids)):
        raise ValidationFailed("A pickup point is listed twice", code="duplicate_pickup_point")
    for point_id in ids:
        if await repo.get_point(db, point_id) is None:
            raise ValidationFailed("Unknown pickup point", details={"pickup_point_id": point_id})
    existing = await repo.point_fees(db, year.id)
    changes: dict[str, Any] = {}
    for item in data.fees:
        row = existing.get(item.pickup_point_id)
        old = str(row.amount) if row else None
        new = str(item.amount) if item.amount is not None else None
        if old == new:
            continue
        changes[str(item.pickup_point_id)] = {"from": old, "to": new}
        if item.amount is None:
            if row is not None:
                await db.execute(
                    delete(TransportPickupPointFee).where(TransportPickupPointFee.id == row.id)
                )
        elif row is None:
            db.add(
                TransportPickupPointFee(
                    academic_year_id=year.id,
                    pickup_point_id=item.pickup_point_id,
                    amount=item.amount,
                )
            )
        else:
            row.amount = item.amount
    await db.flush()
    if changes:
        await audit.record(
            db, actor, "update_fees", "transport_fee_master", year.id, {"pickup_points": changes}
        )
    await db.commit()
    return await fee_master(db, year)
