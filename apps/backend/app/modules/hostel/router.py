"""Hostel API: hostels, room types, rooms, allocations + optional fees, reports and the portal
view. Every route declares its permission; lists used as pickers accept related view keys."""

from __future__ import annotations

from datetime import date
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, Query, status

from app.core.deps import (
    AcademicYearDep,
    CurrentUser,
    DbSession,
    require_any_permission,
    require_permission,
    require_portal_user,
)
from app.core.pagination import Page, PageParams, page_params
from app.modules.hostel import allocations, notifications, portal, reports, service
from app.modules.hostel.models import HostelKind
from app.modules.hostel.schemas import (
    HostelAllocationCreate,
    HostelAllocationRead,
    HostelAllocationResult,
    HostelAllocationTransfer,
    HostelAllocationVacate,
    HostelCreate,
    HostelFeeScheduleRead,
    HostelFeeScheduleUpdate,
    HostelGenerateRequest,
    HostelOccupancyReport,
    HostelPortalView,
    HostelRead,
    HostelReportRow,
    HostelRoomCreate,
    HostelRoomRead,
    HostelRoomTypeCreate,
    HostelRoomTypeRead,
    HostelRoomTypeUpdate,
    HostelRoomUpdate,
    HostelStaffOption,
    HostelStudentDetail,
    HostelStudentRow,
    HostelSyncResult,
    HostelUpdate,
)
from app.modules.transport.common import csv_response
from app.workers.queue import JobQueue, get_queue

hostel = APIRouter(prefix="/hostel", tags=["hostel"])
portal_router = APIRouter(prefix="/portal", tags=["portal", "hostel"])

Params = Annotated[PageParams, Depends(page_params)]
QueueDep = Annotated[JobQueue, Depends(get_queue)]
Format = Annotated[Literal["json", "csv"], Query(alias="format")]
OptId = Annotated[int | None, Query(ge=1)]
_CSV: dict[int | str, dict[str, Any]] = {200: {"content": {"text/csv": {}}}}


def _perm(resource: str, action: str) -> Any:
    return Annotated[CurrentUser, Depends(require_permission(resource, action))]


def _any(*keys: str) -> Any:
    return Annotated[CurrentUser, Depends(require_any_permission(*keys))]


HostelView = _perm("hostel", "view")
HostelAdd = _perm("hostel", "add")
HostelEdit = _perm("hostel", "edit")
HostelDelete = _perm("hostel", "delete")
HostelPicker = _any("hostel:view", "hostel_room:view", "hostel_report:view")
WardenPicker = _any("hostel:add", "hostel:edit")
TypeView = _perm("room_type", "view")
TypeAdd = _perm("room_type", "add")
TypeEdit = _perm("room_type", "edit")
TypeDelete = _perm("room_type", "delete")
TypePicker = _any("room_type:view", "hostel_room:view")
RoomView = _perm("hostel_room", "view")
RoomAdd = _perm("hostel_room", "add")
RoomEdit = _perm("hostel_room", "edit")
RoomDelete = _perm("hostel_room", "delete")
RoomPicker = _any("hostel_room:view", "hostel_report:view")
ReportView = _perm("hostel_report", "view")
Portal = Annotated[CurrentUser, Depends(require_portal_user())]


# --- Hostels -----------------------------------------------------------------------------------


@hostel.get("/hostels", response_model=Page[HostelRead], summary="List hostels")
async def list_hostels(
    db: DbSession,
    _: HostelPicker,
    params: Params,
    year: AcademicYearDep,
    is_active: Annotated[bool | None, Query()] = None,
    kind: Annotated[HostelKind | None, Query()] = None,
) -> Page[HostelRead]:
    return await service.list_hostels(db, params, year, is_active, kind)


@hostel.post("/hostels", response_model=HostelRead, status_code=201, summary="Add a hostel")
async def create_hostel(
    db: DbSession, actor: HostelAdd, year: AcademicYearDep, body: HostelCreate
) -> HostelRead:
    return await service.create_hostel(db, actor, body, year)


@hostel.get(
    "/warden-options",
    response_model=Page[HostelStaffOption],
    summary="Staff picker for hostel wardens",
)
async def warden_options(
    db: DbSession,
    _: WardenPicker,
    params: Params,
    include_inactive: Annotated[bool, Query()] = False,
) -> Page[HostelStaffOption]:
    return await service.warden_options(db, params, include_inactive)


@hostel.get("/hostels/{hostel_id}", response_model=HostelRead, summary="A hostel")
async def get_hostel(
    db: DbSession, _: HostelView, year: AcademicYearDep, hostel_id: int
) -> HostelRead:
    return await service.get_hostel(db, hostel_id, year)


@hostel.patch("/hostels/{hostel_id}", response_model=HostelRead, summary="Edit a hostel")
async def update_hostel(
    db: DbSession, actor: HostelEdit, year: AcademicYearDep, hostel_id: int, body: HostelUpdate
) -> HostelRead:
    return await service.update_hostel(db, actor, hostel_id, body, year)


@hostel.delete(
    "/hostels/{hostel_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Delete a hostel (refused while it has rooms)",
)
async def delete_hostel(db: DbSession, actor: HostelDelete, hostel_id: int) -> None:
    await service.delete_hostel(db, actor, hostel_id)


# --- Room types --------------------------------------------------------------------------------


@hostel.get("/room-types", response_model=Page[HostelRoomTypeRead], summary="List room types")
async def list_types(db: DbSession, _: TypePicker, params: Params) -> Page[HostelRoomTypeRead]:
    return await service.list_types(db, params)


@hostel.post(
    "/room-types", response_model=HostelRoomTypeRead, status_code=201, summary="Add a room type"
)
async def create_type(
    db: DbSession, actor: TypeAdd, body: HostelRoomTypeCreate
) -> HostelRoomTypeRead:
    return await service.create_type(db, actor, body)


@hostel.get("/room-types/{type_id}", response_model=HostelRoomTypeRead, summary="A room type")
async def get_type(db: DbSession, _: TypeView, type_id: int) -> HostelRoomTypeRead:
    return await service.get_type(db, type_id)


@hostel.patch(
    "/room-types/{type_id}", response_model=HostelRoomTypeRead, summary="Edit a room type"
)
async def update_type(
    db: DbSession, actor: TypeEdit, type_id: int, body: HostelRoomTypeUpdate
) -> HostelRoomTypeRead:
    return await service.update_type(db, actor, type_id, body)


@hostel.delete(
    "/room-types/{type_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Delete a room type (refused while rooms use it)",
)
async def delete_type(db: DbSession, actor: TypeDelete, type_id: int) -> None:
    await service.delete_type(db, actor, type_id)


# --- Rooms -------------------------------------------------------------------------------------


@hostel.get("/rooms", response_model=Page[HostelRoomRead], summary="List rooms with occupancy")
async def list_rooms(
    db: DbSession,
    _: RoomPicker,
    params: Params,
    year: AcademicYearDep,
    hostel_id: OptId = None,
    room_type_id: OptId = None,
    is_active: Annotated[bool | None, Query()] = None,
    available: Annotated[bool, Query(description="Only active rooms with a free bed")] = False,
) -> Page[HostelRoomRead]:
    return await service.list_rooms(
        db,
        params,
        year,
        hostel_id=hostel_id,
        room_type_id=room_type_id,
        is_active=is_active,
        available_only=available,
    )


@hostel.post("/rooms", response_model=HostelRoomRead, status_code=201, summary="Add a room")
async def create_room(
    db: DbSession, actor: RoomAdd, year: AcademicYearDep, body: HostelRoomCreate
) -> HostelRoomRead:
    return await service.create_room(db, actor, body, year)


@hostel.get("/rooms/{room_id}", response_model=HostelRoomRead, summary="A room")
async def get_room(
    db: DbSession, _: RoomView, year: AcademicYearDep, room_id: int
) -> HostelRoomRead:
    return await service.get_room(db, room_id, year)


@hostel.patch("/rooms/{room_id}", response_model=HostelRoomRead, summary="Edit a room")
async def update_room(
    db: DbSession, actor: RoomEdit, year: AcademicYearDep, room_id: int, body: HostelRoomUpdate
) -> HostelRoomRead:
    return await service.update_room(db, actor, room_id, body, year)


@hostel.delete(
    "/rooms/{room_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Delete a room (refused once students were allocated to it)",
)
async def delete_room(db: DbSession, actor: RoomDelete, room_id: int) -> None:
    await service.delete_room(db, actor, room_id)


# --- Students / allocations --------------------------------------------------------------------


@hostel.get(
    "/students",
    response_model=Page[HostelStudentRow],
    summary="Enrolled students with their current bed and hostel fee totals",
)
async def list_students(
    db: DbSession,
    _: RoomView,
    params: Params,
    year: AcademicYearDep,
    class_section_id: OptId = None,
    hostel_id: OptId = None,
    allocated: Annotated[bool | None, Query()] = None,
) -> Page[HostelStudentRow]:
    return await allocations.list_students(
        db,
        params,
        year,
        class_section_id=class_section_id,
        hostel_id=hostel_id,
        allocated=allocated,
    )


@hostel.get(
    "/students/{student_id}",
    response_model=HostelStudentDetail,
    summary="A student's allocations and hostel fee lines in the academic year",
)
async def student_detail(
    db: DbSession, _: RoomView, year: AcademicYearDep, student_id: int
) -> HostelStudentDetail:
    return await allocations.student_detail(db, student_id, year)


@hostel.get(
    "/allocations",
    response_model=Page[HostelAllocationRead],
    summary="Bed allocations (current, ended or all)",
)
async def list_allocations(
    db: DbSession,
    _: RoomView,
    params: Params,
    year: AcademicYearDep,
    status_filter: Annotated[Literal["current", "ended", "all"], Query(alias="status")] = "current",
    hostel_id: OptId = None,
    room_id: OptId = None,
    class_section_id: OptId = None,
    student_id: OptId = None,
) -> Page[HostelAllocationRead]:
    return await allocations.list_allocations(
        db,
        params,
        year,
        status=status_filter,
        hostel_id=hostel_id,
        room_id=room_id,
        class_section_id=class_section_id,
        student_id=student_id,
    )


@hostel.post(
    "/allocations",
    response_model=HostelAllocationResult,
    status_code=201,
    summary="Allocate a bed to a student (checks free beds)",
)
async def create_allocation(
    db: DbSession,
    actor: RoomAdd,
    year: AcademicYearDep,
    queue: QueueDep,
    body: HostelAllocationCreate,
) -> HostelAllocationResult:
    result = await allocations.create_allocation(db, actor, body, year)
    await notifications.notify_allocated(db, result.allocation.id, queue=queue, actor_id=actor.id)
    return result


@hostel.post(
    "/allocations/{allocation_id}/transfer",
    response_model=HostelAllocationResult,
    summary="Move a student to another room from a date (keeps the history)",
)
async def transfer_allocation(
    db: DbSession,
    actor: RoomEdit,
    queue: QueueDep,
    allocation_id: int,
    body: HostelAllocationTransfer,
) -> HostelAllocationResult:
    result = await allocations.transfer_allocation(db, actor, allocation_id, body)
    await notifications.notify_allocated(db, result.allocation.id, queue=queue, actor_id=actor.id)
    return result


@hostel.post(
    "/allocations/{allocation_id}/vacate",
    response_model=HostelAllocationResult,
    summary="Vacate a bed (unpaid later periods are removed)",
)
async def vacate_allocation(
    db: DbSession, actor: RoomEdit, allocation_id: int, body: HostelAllocationVacate
) -> HostelAllocationResult:
    return await allocations.vacate_allocation(db, actor, allocation_id, body)


# --- Fees --------------------------------------------------------------------------------------


@hostel.get(
    "/fee-schedule",
    response_model=HostelFeeScheduleRead,
    summary="Hostel fee periods of the academic year",
)
async def get_schedule(
    db: DbSession, _: HostelView, year: AcademicYearDep
) -> HostelFeeScheduleRead:
    return await service.fee_schedule(db, year)


@hostel.put(
    "/fee-schedule",
    response_model=HostelFeeScheduleRead,
    summary="Replace the hostel fee periods (months or terms)",
)
async def replace_schedule(
    db: DbSession, actor: HostelEdit, year: AcademicYearDep, body: HostelFeeScheduleUpdate
) -> HostelFeeScheduleRead:
    return await service.replace_schedule(db, actor, body, year)


@hostel.post(
    "/fees/generate",
    response_model=HostelSyncResult,
    summary="Re-sync hostel fee lines with the schedule and room prices (unpaid lines only)",
)
async def generate_fees(
    db: DbSession, actor: RoomEdit, year: AcademicYearDep, body: HostelGenerateRequest
) -> HostelSyncResult:
    return await allocations.generate_fees(db, actor, body, year)


# --- Reports -----------------------------------------------------------------------------------


@hostel.get(
    "/reports/occupancy",
    response_model=HostelOccupancyReport,
    responses=_CSV,
    summary="Beds, occupied and free per hostel or room on a date",
)
async def report_occupancy(
    db: DbSession,
    _: ReportView,
    year: AcademicYearDep,
    group_by: Annotated[Literal["hostel", "room"], Query()] = "hostel",
    hostel_id: OptId = None,
    as_of: Annotated[date | None, Query()] = None,
    fmt: Format = "json",
) -> Any:
    day = await reports.as_of_date(db, year, as_of)
    result = await reports.occupancy(db, year, day, group_by, hostel_id)
    if fmt == "csv":
        return csv_response(
            f"hostel-occupancy-{group_by}-{day.isoformat()}",
            ["hostel", "room", "room_type", "beds", "occupied", "available", "occupancy_percent"],
            (
                [
                    r.hostel_name,
                    r.label if group_by == "room" else "",
                    r.room_type_name,
                    r.beds,
                    r.occupied,
                    r.available,
                    r.occupancy_percent,
                ]
                for r in result.rows
            ),
        )
    return result


@hostel.get(
    "/reports/students",
    response_model=Page[HostelReportRow],
    responses=_CSV,
    summary="Students in the hostels on a date (JSON page, or CSV of every row)",
)
async def report_students(
    db: DbSession,
    _: ReportView,
    params: Params,
    year: AcademicYearDep,
    as_of: Annotated[date | None, Query()] = None,
    hostel_id: OptId = None,
    room_id: OptId = None,
    class_section_id: OptId = None,
    fmt: Format = "json",
) -> Any:
    day = await reports.as_of_date(db, year, as_of)
    filters = {"hostel_id": hostel_id, "room_id": room_id, "class_section_id": class_section_id}
    if fmt == "csv":
        rows = await reports.all_student_rows(db, year, day, params.search, **filters)
        return csv_response(
            f"hostel-students-{day.isoformat()}",
            reports.CSV_HEADERS,
            (reports.csv_values(r) for r in rows),
        )
    return await reports.student_rows(db, params, year, day, **filters)


# --- Portal ------------------------------------------------------------------------------------


@portal_router.get(
    "/students/{student_id}/hostel",
    response_model=HostelPortalView,
    summary="The student's / linked child's hostel room (roommates as a count only)",
)
async def portal_hostel(db: DbSession, current: Portal, student_id: int) -> HostelPortalView:
    return await portal.portal_view(db, current, student_id)


# Discovered by app.main (``app.modules.hostel.router:router``).
router = APIRouter()
router.include_router(hostel)
router.include_router(portal_router)
