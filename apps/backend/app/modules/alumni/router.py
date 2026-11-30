"""Alumni API (auto-discovered by ``app.main``). Static paths precede ``/alumni/{student_id}``."""

from __future__ import annotations

from typing import Annotated, Literal

from fastapi import APIRouter, Depends, File, Form, Query, UploadFile, status
from fastapi.responses import Response

from app.core.deps import CurrentUser, DbSession, require_any_permission, require_permission
from app.core.pagination import Page, PageParams, page_params
from app.core.storage import Storage, get_storage
from app.modules.alumni import events_service, service
from app.modules.alumni.schemas import (
    AlumniEventCreate,
    AlumniEventNotify,
    AlumniEventNotifyResult,
    AlumniEventRead,
    AlumniEventUpdate,
    AlumniFilters,
    AlumniProfileUpdate,
    AlumniRead,
    AlumniStatus,
)
from app.modules.certificates.rendering import csv_response
from app.modules.dashboard.service import school_today
from app.workers.queue import JobQueue, get_queue

router = APIRouter(prefix="/alumni", tags=["alumni"])

Params = Annotated[PageParams, Depends(page_params)]
StorageDep = Annotated[Storage, Depends(get_storage)]
QueueDep = Annotated[JobQueue, Depends(get_queue)]
AlumniView = Annotated[CurrentUser, Depends(require_permission("alumni", "view"))]
AlumniWrite = Annotated[CurrentUser, Depends(require_any_permission("alumni:add", "alumni:edit"))]
AlumniEdit = Annotated[CurrentUser, Depends(require_permission("alumni", "edit"))]
AlumniDelete = Annotated[CurrentUser, Depends(require_permission("alumni", "delete"))]
AlumniOrReport = Annotated[
    CurrentUser, Depends(require_any_permission("alumni:view", "alumni_report:view"))
]
AnyAlumni = Annotated[
    CurrentUser,
    Depends(require_any_permission("alumni:view", "alumni_report:view", "alumni_event:view")),
]
ReportView = Annotated[CurrentUser, Depends(require_permission("alumni_report", "view"))]
EventView = Annotated[CurrentUser, Depends(require_permission("alumni_event", "view"))]
EventAdd = Annotated[CurrentUser, Depends(require_permission("alumni_event", "add"))]
EventEdit = Annotated[CurrentUser, Depends(require_permission("alumni_event", "edit"))]
EventDelete = Annotated[CurrentUser, Depends(require_permission("alumni_event", "delete"))]
YearQ = Annotated[int | None, Query(ge=1)]
StatusQ = Annotated[AlumniStatus | None, Query(alias="status")]


@router.get("", response_model=Page[AlumniRead], summary="List alumni")
async def list_alumni(
    db: DbSession,
    _: AlumniView,
    params: Params,
    pass_out_year_id: YearQ = None,
    class_id: YearQ = None,
    class_section_id: YearQ = None,
    alumni_status: StatusQ = None,
) -> Page[AlumniRead]:
    return await service.list_alumni(
        db,
        params,
        pass_out_year_id=pass_out_year_id,
        class_id=class_id,
        class_section_id=class_section_id,
        status=alumni_status,
    )


@router.get(
    "/filters", response_model=AlumniFilters, summary="Pass-out years and classes with alumni"
)
async def alumni_filters(db: DbSession, _: AnyAlumni) -> AlumniFilters:
    return await service.filters(db)


@router.get("/report", response_model=Page[AlumniRead], summary="Alumni report")
async def alumni_report(
    db: DbSession,
    _: ReportView,
    params: Params,
    pass_out_year_id: YearQ = None,
    class_id: YearQ = None,
    class_section_id: YearQ = None,
    alumni_status: StatusQ = None,
) -> Page[AlumniRead]:
    return await service.list_alumni(
        db,
        params,
        pass_out_year_id=pass_out_year_id,
        class_id=class_id,
        class_section_id=class_section_id,
        status=alumni_status,
    )


@router.get(
    "/report/export",
    response_class=Response,
    responses={200: {"content": {"text/csv": {}}}},
    summary="Alumni report as CSV (all matching rows, up to 5000)",
)
async def alumni_report_csv(
    db: DbSession,
    _: ReportView,
    pass_out_year_id: YearQ = None,
    class_id: YearQ = None,
    class_section_id: YearQ = None,
    alumni_status: StatusQ = None,
    q: Annotated[str | None, Query(max_length=200)] = None,
) -> Response:
    content = await service.report_csv(
        db,
        pass_out_year_id=pass_out_year_id,
        class_id=class_id,
        class_section_id=class_section_id,
        status=alumni_status,
        search=(q or "").strip() or None,
    )
    return csv_response(content, "alumni-report.csv")


# --- Events ----------------------------------------------------------------------------------


@router.get("/events", response_model=Page[AlumniEventRead], summary="List alumni events")
async def list_events(
    db: DbSession,
    _: EventView,
    params: Params,
    when: Annotated[Literal["upcoming", "past"] | None, Query()] = None,
) -> Page[AlumniEventRead]:
    return await events_service.list_events(db, params, when, await school_today(db))


@router.post(
    "/events",
    response_model=AlumniEventRead,
    status_code=status.HTTP_201_CREATED,
    summary="Create an alumni event",
)
async def create_event(db: DbSession, actor: EventAdd, body: AlumniEventCreate) -> AlumniEventRead:
    return await events_service.create_event(db, actor, body)


@router.get("/events/{event_id}", response_model=AlumniEventRead, summary="Get an alumni event")
async def get_event(db: DbSession, _: EventView, event_id: int) -> AlumniEventRead:
    return await events_service.read_event(db, await events_service.event_or_404(db, event_id))


@router.patch(
    "/events/{event_id}", response_model=AlumniEventRead, summary="Update an alumni event"
)
async def update_event(
    db: DbSession, actor: EventEdit, event_id: int, body: AlumniEventUpdate
) -> AlumniEventRead:
    return await events_service.update_event(db, actor, event_id, body)


@router.delete(
    "/events/{event_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    response_class=Response,
    summary="Delete an alumni event",
)
async def delete_event(db: DbSession, actor: EventDelete, event_id: int) -> Response:
    await events_service.delete_event(db, actor, event_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post(
    "/events/{event_id}/photos",
    response_model=AlumniEventRead,
    status_code=status.HTTP_201_CREATED,
    summary="Add a photo to an alumni event",
)
async def add_event_photo(
    db: DbSession,
    actor: EventEdit,
    storage: StorageDep,
    event_id: int,
    file: Annotated[UploadFile, File()],
    caption: Annotated[str | None, Form(max_length=200)] = None,
) -> AlumniEventRead:
    return await events_service.add_photo(db, storage, actor, event_id, file, caption)


@router.delete(
    "/events/{event_id}/photos/{photo_id}",
    response_model=AlumniEventRead,
    summary="Remove a photo from an alumni event",
)
async def remove_event_photo(
    db: DbSession, actor: EventEdit, event_id: int, photo_id: int
) -> AlumniEventRead:
    return await events_service.remove_photo(db, actor, event_id, photo_id)


@router.post(
    "/events/{event_id}/notify",
    response_model=AlumniEventNotifyResult,
    summary="Notify the event's alumni audience by email and/or SMS",
)
async def notify_event(
    db: DbSession, actor: EventEdit, queue: QueueDep, event_id: int, body: AlumniEventNotify
) -> AlumniEventNotifyResult:
    return await events_service.notify_event(db, actor, queue, event_id, body)


# --- One alumnus -----------------------------------------------------------------------------


@router.get("/{student_id}", response_model=AlumniRead, summary="Get an alumnus")
async def get_alumnus(db: DbSession, _: AlumniOrReport, student_id: int) -> AlumniRead:
    return await service.get_alumnus(db, student_id)


@router.put(
    "/{student_id}/profile",
    response_model=AlumniRead,
    summary="Create or update the alumni profile (contact, occupation...)",
)
async def upsert_profile(
    db: DbSession, actor: AlumniWrite, student_id: int, body: AlumniProfileUpdate
) -> AlumniRead:
    return await service.upsert_profile(db, actor, student_id, body)


@router.delete(
    "/{student_id}/profile",
    status_code=status.HTTP_204_NO_CONTENT,
    response_class=Response,
    summary="Remove the alumni profile extras (the student record is kept)",
)
async def delete_profile(db: DbSession, actor: AlumniDelete, student_id: int) -> Response:
    await service.delete_profile(db, actor, student_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post("/{student_id}/photo", response_model=AlumniRead, summary="Upload the alumni photo")
async def upload_photo(
    db: DbSession,
    actor: AlumniEdit,
    storage: StorageDep,
    student_id: int,
    file: Annotated[UploadFile, File()],
) -> AlumniRead:
    return await service.set_photo(db, storage, actor, student_id, file)


@router.delete("/{student_id}/photo", response_model=AlumniRead, summary="Remove the photo")
async def remove_photo(db: DbSession, actor: AlumniEdit, student_id: int) -> AlumniRead:
    return await service.remove_photo(db, actor, student_id)
