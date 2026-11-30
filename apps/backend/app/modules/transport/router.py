"""Transport API: masters, fee master, student assignments + fees, reports and the portal view.

Every route declares its permission; list endpoints that other transport screens use as pickers
accept any of the related ``view`` keys.
"""

from __future__ import annotations

from datetime import date
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, File, Form, Query, UploadFile, status

from app.core.deps import (
    AcademicYearDep,
    CurrentUser,
    DbSession,
    require_any_permission,
    require_permission,
    require_portal_user,
)
from app.core.pagination import Page, PageParams, page_params
from app.core.storage import Storage, get_storage
from app.modules.transport import assignments, notifications, portal, reports, service
from app.modules.transport.common import csv_response
from app.modules.transport.schemas import (
    TransportAssignmentCancel,
    TransportAssignmentChange,
    TransportAssignmentCreate,
    TransportAssignmentRead,
    TransportAssignmentResult,
    TransportFeeMasterRead,
    TransportFeeScheduleUpdate,
    TransportGenerateRequest,
    TransportPickupPointCreate,
    TransportPickupPointRead,
    TransportPickupPointUpdate,
    TransportPointFeesUpdate,
    TransportPortalView,
    TransportReportRow,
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
    TransportStudentDetail,
    TransportStudentRow,
    TransportSummary,
    TransportSyncResult,
    TransportVehicleCreate,
    TransportVehicleDocumentRead,
    TransportVehicleRead,
    TransportVehicleUpdate,
)
from app.workers.queue import JobQueue, get_queue

transport = APIRouter(prefix="/transport", tags=["transport"])
portal_router = APIRouter(prefix="/portal", tags=["portal", "transport"])

Params = Annotated[PageParams, Depends(page_params)]
StorageDep = Annotated[Storage, Depends(get_storage)]
QueueDep = Annotated[JobQueue, Depends(get_queue)]
Format = Annotated[Literal["json", "csv"], Query(alias="format")]
OptId = Annotated[int | None, Query(ge=1)]
_CSV: dict[int | str, dict[str, Any]] = {200: {"content": {"text/csv": {}}}}


def _perm(resource: str, action: str) -> Any:
    return Annotated[CurrentUser, Depends(require_permission(resource, action))]


def _any(*keys: str) -> Any:
    return Annotated[CurrentUser, Depends(require_any_permission(*keys))]


VehicleView = _perm("vehicle", "view")
VehicleAdd = _perm("vehicle", "add")
VehicleEdit = _perm("vehicle", "edit")
VehicleDelete = _perm("vehicle", "delete")
VehiclePicker = _any(
    "vehicle:view", "assign_vehicle:view", "student_transport_fees:view", "transport_report:view"
)
RouteView = _perm("route", "view")
RouteAdd = _perm("route", "add")
RouteEdit = _perm("route", "edit")
RouteDelete = _perm("route", "delete")
RoutePicker = _any(
    "route:view",
    "route_pickup_point:view",
    "assign_vehicle:view",
    "student_transport_fees:view",
    "transport_fees_master:view",
    "transport_report:view",
)
PointView = _perm("pickup_point", "view")
PointAdd = _perm("pickup_point", "add")
PointEdit = _perm("pickup_point", "edit")
PointDelete = _perm("pickup_point", "delete")
PointPicker = _any(
    "pickup_point:view",
    "route_pickup_point:view",
    "transport_fees_master:view",
    "student_transport_fees:view",
    "transport_report:view",
)
StopPicker = _any("route_pickup_point:view", "student_transport_fees:view", "transport_report:view")
StopAdd = _perm("route_pickup_point", "add")
StopEdit = _perm("route_pickup_point", "edit")
StopDelete = _perm("route_pickup_point", "delete")
RouteVehiclePicker = _any("assign_vehicle:view", "student_transport_fees:view")
RouteVehicleAdd = _perm("assign_vehicle", "add")
RouteVehicleDelete = _perm("assign_vehicle", "delete")
FeeMasterView = _perm("transport_fees_master", "view")
FeeMasterEdit = _perm("transport_fees_master", "edit")
StudentsView = _perm("student_transport_fees", "view")
StudentsAdd = _perm("student_transport_fees", "add")
StudentsEdit = _perm("student_transport_fees", "edit")
ReportView = _perm("transport_report", "view")
Portal = Annotated[CurrentUser, Depends(require_portal_user())]


# --- Vehicles ----------------------------------------------------------------------------------


@transport.get("/vehicles", response_model=Page[TransportVehicleRead], summary="List vehicles")
async def list_vehicles(
    db: DbSession,
    _: VehiclePicker,
    params: Params,
    year: AcademicYearDep,
    is_active: Annotated[bool | None, Query()] = None,
) -> Page[TransportVehicleRead]:
    return await service.list_vehicles(db, params, year, is_active)


@transport.post(
    "/vehicles", response_model=TransportVehicleRead, status_code=201, summary="Add a vehicle"
)
async def create_vehicle(
    db: DbSession, actor: VehicleAdd, year: AcademicYearDep, body: TransportVehicleCreate
) -> TransportVehicleRead:
    return await service.create_vehicle(db, actor, body, year)


@transport.get("/vehicles/{vehicle_id}", response_model=TransportVehicleRead, summary="A vehicle")
async def get_vehicle(
    db: DbSession, _: VehicleView, year: AcademicYearDep, vehicle_id: int
) -> TransportVehicleRead:
    return await service.get_vehicle(db, vehicle_id, year)


@transport.patch(
    "/vehicles/{vehicle_id}", response_model=TransportVehicleRead, summary="Edit a vehicle"
)
async def update_vehicle(
    db: DbSession,
    actor: VehicleEdit,
    year: AcademicYearDep,
    vehicle_id: int,
    body: TransportVehicleUpdate,
) -> TransportVehicleRead:
    return await service.update_vehicle(db, actor, vehicle_id, body, year)


@transport.delete(
    "/vehicles/{vehicle_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Delete a vehicle (refused while it is used)",
)
async def delete_vehicle(db: DbSession, actor: VehicleDelete, vehicle_id: int) -> None:
    await service.delete_vehicle(db, actor, vehicle_id)


@transport.get(
    "/vehicles/{vehicle_id}/documents",
    response_model=list[TransportVehicleDocumentRead],
    summary="Vehicle documents",
)
async def list_documents(
    db: DbSession, _: VehicleView, vehicle_id: int
) -> list[TransportVehicleDocumentRead]:
    return await service.list_documents(db, vehicle_id)


@transport.post(
    "/vehicles/{vehicle_id}/documents",
    response_model=TransportVehicleDocumentRead,
    status_code=201,
    summary="Upload a vehicle document (validated by extension, content and size)",
)
async def add_document(
    db: DbSession,
    actor: VehicleEdit,
    storage: StorageDep,
    vehicle_id: int,
    title: Annotated[str, Form(min_length=1, max_length=150)],
    file: Annotated[UploadFile, File()],
) -> TransportVehicleDocumentRead:
    return await service.add_document(db, storage, actor, vehicle_id, title, file)


@transport.get(
    "/vehicles/{vehicle_id}/documents/{document_id}/url",
    response_model=TransportSignedUrl,
    summary="Short-lived download URL of a vehicle document",
)
async def document_url(
    db: DbSession, _: VehicleView, vehicle_id: int, document_id: int
) -> TransportSignedUrl:
    return await service.document_url(db, vehicle_id, document_id)


@transport.delete(
    "/vehicles/{vehicle_id}/documents/{document_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Delete a vehicle document",
)
async def delete_document(
    db: DbSession, actor: VehicleEdit, vehicle_id: int, document_id: int
) -> None:
    await service.delete_document(db, actor, vehicle_id, document_id)


# --- Routes ------------------------------------------------------------------------------------


@transport.get("/routes", response_model=Page[TransportRouteRead], summary="List routes")
async def list_routes(
    db: DbSession,
    _: RoutePicker,
    params: Params,
    year: AcademicYearDep,
    is_active: Annotated[bool | None, Query()] = None,
) -> Page[TransportRouteRead]:
    return await service.list_routes(db, params, year, is_active)


@transport.post(
    "/routes", response_model=TransportRouteRead, status_code=201, summary="Add a route"
)
async def create_route(
    db: DbSession, actor: RouteAdd, year: AcademicYearDep, body: TransportRouteCreate
) -> TransportRouteRead:
    return await service.create_route(db, actor, body, year)


@transport.get("/routes/{route_id}", response_model=TransportRouteRead, summary="A route")
async def get_route(
    db: DbSession, _: RouteView, year: AcademicYearDep, route_id: int
) -> TransportRouteRead:
    return await service.get_route(db, route_id, year)


@transport.patch("/routes/{route_id}", response_model=TransportRouteRead, summary="Edit a route")
async def update_route(
    db: DbSession,
    actor: RouteEdit,
    year: AcademicYearDep,
    route_id: int,
    body: TransportRouteUpdate,
) -> TransportRouteRead:
    return await service.update_route(db, actor, route_id, body, year)


@transport.delete(
    "/routes/{route_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Delete a route (refused while it has stops, vehicles or students)",
)
async def delete_route(db: DbSession, actor: RouteDelete, route_id: int) -> None:
    await service.delete_route(db, actor, route_id)


# --- Route stops (route pickup points) ---------------------------------------------------------


@transport.get(
    "/route-stops", response_model=Page[TransportRouteStopRead], summary="Stops of the routes"
)
async def list_stops(
    db: DbSession,
    _: StopPicker,
    params: Params,
    year: AcademicYearDep,
    route_id: OptId = None,
    pickup_point_id: OptId = None,
) -> Page[TransportRouteStopRead]:
    return await service.list_stops(db, params, year, route_id, pickup_point_id)


@transport.post(
    "/routes/{route_id}/stops",
    response_model=TransportRouteStopRead,
    status_code=201,
    summary="Add a pickup point to a route",
)
async def add_stop(
    db: DbSession,
    actor: StopAdd,
    year: AcademicYearDep,
    route_id: int,
    body: TransportRouteStopCreate,
) -> TransportRouteStopRead:
    return await service.add_stop(db, actor, route_id, body, year)


@transport.put(
    "/routes/{route_id}/stops/order",
    response_model=list[TransportRouteStopRead],
    summary="Reorder a route's stops (every stop id, in the new order)",
)
async def reorder_stops(
    db: DbSession,
    actor: StopEdit,
    year: AcademicYearDep,
    route_id: int,
    body: TransportRouteStopOrder,
) -> list[TransportRouteStopRead]:
    return await service.reorder_stops(db, actor, route_id, body, year)


@transport.patch(
    "/route-stops/{stop_id}",
    response_model=TransportRouteStopRead,
    summary="Edit a stop's times and distance",
)
async def update_stop(
    db: DbSession,
    actor: StopEdit,
    year: AcademicYearDep,
    stop_id: int,
    body: TransportRouteStopUpdate,
) -> TransportRouteStopRead:
    return await service.update_stop(db, actor, stop_id, body, year)


@transport.delete(
    "/route-stops/{stop_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Remove a stop from its route (refused while students use it)",
)
async def delete_stop(db: DbSession, actor: StopDelete, stop_id: int) -> None:
    await service.delete_stop(db, actor, stop_id)


# --- Pickup points -----------------------------------------------------------------------------


@transport.get(
    "/pickup-points", response_model=Page[TransportPickupPointRead], summary="List pickup points"
)
async def list_points(
    db: DbSession, _: PointPicker, params: Params, route_id: OptId = None
) -> Page[TransportPickupPointRead]:
    return await service.list_points(db, params, route_id)


@transport.post(
    "/pickup-points",
    response_model=TransportPickupPointRead,
    status_code=201,
    summary="Add a pickup point",
)
async def create_point(
    db: DbSession, actor: PointAdd, body: TransportPickupPointCreate
) -> TransportPickupPointRead:
    return await service.create_point(db, actor, body)


@transport.get(
    "/pickup-points/{point_id}", response_model=TransportPickupPointRead, summary="A pickup point"
)
async def get_point(db: DbSession, _: PointView, point_id: int) -> TransportPickupPointRead:
    return await service.get_point(db, point_id)


@transport.patch(
    "/pickup-points/{point_id}",
    response_model=TransportPickupPointRead,
    summary="Edit a pickup point",
)
async def update_point(
    db: DbSession, actor: PointEdit, point_id: int, body: TransportPickupPointUpdate
) -> TransportPickupPointRead:
    return await service.update_point(db, actor, point_id, body)


@transport.delete(
    "/pickup-points/{point_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Delete a pickup point (refused while it is used)",
)
async def delete_point(db: DbSession, actor: PointDelete, point_id: int) -> None:
    await service.delete_point(db, actor, point_id)


# --- Vehicles per route ------------------------------------------------------------------------


@transport.get(
    "/route-vehicles",
    response_model=Page[TransportRouteVehicleRead],
    summary="Vehicles serving each route in the academic year",
)
async def list_route_vehicles(
    db: DbSession,
    _: RouteVehiclePicker,
    params: Params,
    year: AcademicYearDep,
    route_id: OptId = None,
    vehicle_id: OptId = None,
) -> Page[TransportRouteVehicleRead]:
    return await service.list_route_vehicles(db, params, year, route_id, vehicle_id)


@transport.post(
    "/route-vehicles",
    response_model=TransportRouteVehicleRead,
    status_code=201,
    summary="Assign a vehicle to a route for the academic year",
)
async def add_route_vehicle(
    db: DbSession, actor: RouteVehicleAdd, year: AcademicYearDep, body: TransportRouteVehicleCreate
) -> TransportRouteVehicleRead:
    return await service.add_route_vehicle(db, actor, body, year)


@transport.delete(
    "/route-vehicles/{link_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Remove a vehicle from a route (refused while students ride it)",
)
async def remove_route_vehicle(db: DbSession, actor: RouteVehicleDelete, link_id: int) -> None:
    await service.remove_route_vehicle(db, actor, link_id)


# --- Fee master --------------------------------------------------------------------------------


@transport.get(
    "/fee-master",
    response_model=TransportFeeMasterRead,
    summary="Transport fee master of the academic year (months + fee per pickup point)",
)
async def get_fee_master(
    db: DbSession, _: FeeMasterView, year: AcademicYearDep
) -> TransportFeeMasterRead:
    return await service.fee_master(db, year)


@transport.put(
    "/fee-master/schedule",
    response_model=TransportFeeMasterRead,
    summary="Replace the billed months (due dates, fine rules)",
)
async def replace_schedule(
    db: DbSession, actor: FeeMasterEdit, year: AcademicYearDep, body: TransportFeeScheduleUpdate
) -> TransportFeeMasterRead:
    return await service.replace_schedule(db, actor, body, year)


@transport.put(
    "/fee-master/pickup-point-fees",
    response_model=TransportFeeMasterRead,
    summary="Set the monthly fee of pickup points (null removes it)",
)
async def replace_point_fees(
    db: DbSession, actor: FeeMasterEdit, year: AcademicYearDep, body: TransportPointFeesUpdate
) -> TransportFeeMasterRead:
    return await service.replace_point_fees(db, actor, body, year)


# --- Students ----------------------------------------------------------------------------------


@transport.get(
    "/students",
    response_model=Page[TransportStudentRow],
    summary="Enrolled students with their current transport and transport fee totals",
)
async def list_students(
    db: DbSession,
    _: StudentsView,
    params: Params,
    year: AcademicYearDep,
    class_section_id: OptId = None,
    route_id: OptId = None,
    assigned: Annotated[bool | None, Query()] = None,
) -> Page[TransportStudentRow]:
    return await assignments.list_students(
        db, params, year, class_section_id=class_section_id, route_id=route_id, assigned=assigned
    )


@transport.get(
    "/students/{student_id}",
    response_model=TransportStudentDetail,
    summary="A student's transport history and fee lines in the academic year",
)
async def student_detail(
    db: DbSession, _: StudentsView, year: AcademicYearDep, student_id: int
) -> TransportStudentDetail:
    return await assignments.student_detail(db, student_id, year)


@transport.get(
    "/assignments",
    response_model=Page[TransportAssignmentRead],
    summary="Student transport assignments (current, ended or all)",
)
async def list_assignments(
    db: DbSession,
    _: StudentsView,
    params: Params,
    year: AcademicYearDep,
    status_filter: Annotated[Literal["current", "ended", "all"], Query(alias="status")] = "current",
    route_id: OptId = None,
    pickup_point_id: OptId = None,
    vehicle_id: OptId = None,
    class_section_id: OptId = None,
    student_id: OptId = None,
) -> Page[TransportAssignmentRead]:
    return await assignments.list_assignments(
        db,
        params,
        year,
        status=status_filter,
        route_id=route_id,
        pickup_point_id=pickup_point_id,
        vehicle_id=vehicle_id,
        class_section_id=class_section_id,
        student_id=student_id,
    )


@transport.post(
    "/assignments",
    response_model=TransportAssignmentResult,
    status_code=201,
    summary="Give a student transport (bills the year's months through fees)",
)
async def create_assignment(
    db: DbSession,
    actor: StudentsAdd,
    year: AcademicYearDep,
    queue: QueueDep,
    body: TransportAssignmentCreate,
) -> TransportAssignmentResult:
    result = await assignments.create_assignment(db, actor, body, year)
    await notifications.notify_assigned(db, result.assignment.id, queue=queue, actor_id=actor.id)
    return result


@transport.post(
    "/assignments/{assignment_id}/change",
    response_model=TransportAssignmentResult,
    summary="Change route / pickup point / vehicle from a date (keeps the history)",
)
async def change_assignment(
    db: DbSession,
    actor: StudentsEdit,
    queue: QueueDep,
    assignment_id: int,
    body: TransportAssignmentChange,
) -> TransportAssignmentResult:
    result = await assignments.change_assignment(db, actor, assignment_id, body)
    await notifications.notify_assigned(db, result.assignment.id, queue=queue, actor_id=actor.id)
    return result


@transport.post(
    "/assignments/{assignment_id}/cancel",
    response_model=TransportAssignmentResult,
    summary="Stop a student's transport from a date (unpaid later months are removed)",
)
async def cancel_assignment(
    db: DbSession, actor: StudentsEdit, assignment_id: int, body: TransportAssignmentCancel
) -> TransportAssignmentResult:
    return await assignments.cancel_assignment(db, actor, assignment_id, body)


@transport.post(
    "/fees/generate",
    response_model=TransportSyncResult,
    summary="Re-sync transport fee lines with the fee master (unpaid lines only)",
)
async def generate_fees(
    db: DbSession, actor: StudentsEdit, year: AcademicYearDep, body: TransportGenerateRequest
) -> TransportSyncResult:
    return await assignments.generate_fees(db, actor, body, year)


# --- Reports -----------------------------------------------------------------------------------


@transport.get(
    "/reports/students",
    response_model=Page[TransportReportRow],
    responses=_CSV,
    summary="Students on transport on a date (JSON page, or CSV of every row)",
)
async def report_students(
    db: DbSession,
    _: ReportView,
    params: Params,
    year: AcademicYearDep,
    as_of: Annotated[date | None, Query()] = None,
    class_section_id: OptId = None,
    route_id: OptId = None,
    pickup_point_id: OptId = None,
    vehicle_id: OptId = None,
    fmt: Format = "json",
) -> Any:
    day = await reports.as_of_date(db, year, as_of)
    filters = {
        "class_section_id": class_section_id,
        "route_id": route_id,
        "pickup_point_id": pickup_point_id,
        "vehicle_id": vehicle_id,
    }
    if fmt == "csv":
        rows = await reports.all_student_rows(db, year, day, params.search, **filters)
        return csv_response(
            f"transport-students-{day.isoformat()}",
            reports.CSV_HEADERS,
            (reports.csv_values(r) for r in rows),
        )
    return await reports.student_rows(db, params, year, day, **filters)


@transport.get(
    "/reports/summary",
    response_model=TransportSummary,
    responses=_CSV,
    summary="Students per route, pickup point or vehicle on a date",
)
async def report_summary(
    db: DbSession,
    _: ReportView,
    year: AcademicYearDep,
    group_by: Annotated[Literal["route", "pickup_point", "vehicle"], Query()] = "route",
    as_of: Annotated[date | None, Query()] = None,
    fmt: Format = "json",
) -> Any:
    day = await reports.as_of_date(db, year, as_of)
    result = await reports.summary(db, year, day, group_by)
    if fmt == "csv":
        return csv_response(
            f"transport-by-{group_by}-{day.isoformat()}",
            [group_by, "students", "vehicles", "capacity", "monthly_fee"],
            (
                [r.label or "-", r.students, r.vehicles, r.capacity, r.monthly_fee]
                for r in result.rows
            ),
        )
    return result


# --- Portal ------------------------------------------------------------------------------------


@portal_router.get(
    "/students/{student_id}/transport",
    response_model=TransportPortalView,
    summary="The student's / linked child's route, stop, timings and vehicle",
)
async def portal_transport(db: DbSession, current: Portal, student_id: int) -> TransportPortalView:
    return await portal.portal_view(db, current, student_id)


# Discovered by app.main (``app.modules.transport.router:router``).
router = APIRouter()
router.include_router(transport)
router.include_router(portal_router)
