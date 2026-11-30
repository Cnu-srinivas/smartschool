"""Calendar router (auto-discovered): holiday types, annual calendar, events, to-dos, the
staff feed and the portal calendar."""

from __future__ import annotations

from datetime import date
from typing import Annotated

from fastapi import APIRouter, Depends, Query, status

from app.core.deps import (
    AcademicYearDep,
    CurrentUser,
    DbSession,
    require_any_permission,
    require_permission,
    require_portal_user,
)
from app.core.pagination import Page, PageParams, page_params, paginate
from app.modules.calendar import annual_service, service
from app.modules.calendar import repository as repo
from app.modules.calendar.models import EventAudience
from app.modules.calendar.schemas import (
    CalendarAnnualEntryCreate,
    CalendarAnnualEntryRead,
    CalendarAnnualEntryUpdate,
    CalendarClassSectionRef,
    CalendarEventCreate,
    CalendarEventRead,
    CalendarEventUpdate,
    CalendarFeed,
    CalendarHolidayTypeCreate,
    CalendarHolidayTypeRead,
    CalendarHolidayTypeUpdate,
    CalendarRef,
    CalendarTodoCreate,
    CalendarTodoRead,
    CalendarTodoStatus,
    CalendarTodoUpdate,
)

Params = Annotated[PageParams, Depends(page_params)]


def _perm(resource: str, action: str) -> object:
    return Depends(require_permission(resource, action))


TypeRead = Annotated[
    CurrentUser,
    Depends(require_any_permission("holiday_type:view", "annual_calendar:view")),
]
TypeAdd = Annotated[CurrentUser, _perm("holiday_type", "add")]
TypeEdit = Annotated[CurrentUser, _perm("holiday_type", "edit")]
TypeDelete = Annotated[CurrentUser, _perm("holiday_type", "delete")]
EntryView = Annotated[CurrentUser, _perm("annual_calendar", "view")]
EntryAdd = Annotated[CurrentUser, _perm("annual_calendar", "add")]
EntryEdit = Annotated[CurrentUser, _perm("annual_calendar", "edit")]
EntryDelete = Annotated[CurrentUser, _perm("annual_calendar", "delete")]
CalView = Annotated[CurrentUser, _perm("calendar_todo", "view")]
CalAdd = Annotated[CurrentUser, _perm("calendar_todo", "add")]
CalEdit = Annotated[CurrentUser, _perm("calendar_todo", "edit")]
CalDelete = Annotated[CurrentUser, _perm("calendar_todo", "delete")]
Pickers = Annotated[
    CurrentUser,
    Depends(require_any_permission("annual_calendar:view", "calendar_todo:view")),
]
Portal = Annotated[CurrentUser, Depends(require_portal_user())]

staff = APIRouter(prefix="/calendar", tags=["calendar"])


# --- Holiday types ----------------------------------------------------------------------------


@staff.get(
    "/holiday-types",
    response_model=Page[CalendarHolidayTypeRead],
    summary="Holiday types (Holiday / Vacation / Activity are created on first use)",
)
async def list_holiday_types(
    db: DbSession, _: TypeRead, params: Params, is_active: bool | None = None
) -> Page[CalendarHolidayTypeRead]:
    return await annual_service.list_types(db, params, is_active)


@staff.post(
    "/holiday-types",
    response_model=CalendarHolidayTypeRead,
    status_code=status.HTTP_201_CREATED,
    summary="Add a holiday type",
)
async def create_holiday_type(
    db: DbSession, actor: TypeAdd, body: CalendarHolidayTypeCreate
) -> CalendarHolidayTypeRead:
    return await annual_service.create_type(db, actor, body)


@staff.patch(
    "/holiday-types/{type_id}",
    response_model=CalendarHolidayTypeRead,
    summary="Update a holiday type (changing 'counts as holiday' re-syncs attendance holidays)",
)
async def update_holiday_type(
    db: DbSession, actor: TypeEdit, type_id: int, body: CalendarHolidayTypeUpdate
) -> CalendarHolidayTypeRead:
    return await annual_service.update_type(db, actor, type_id, body)


@staff.delete(
    "/holiday-types/{type_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Delete a holiday type (refused while entries use it)",
)
async def delete_holiday_type(db: DbSession, actor: TypeDelete, type_id: int) -> None:
    await annual_service.delete_type(db, actor, type_id)


# --- Annual calendar --------------------------------------------------------------------------


@staff.get(
    "/annual-entries",
    response_model=Page[CalendarAnnualEntryRead],
    summary="Annual calendar of the academic year (sort: start_date, end_date, title)",
)
async def list_entries(
    db: DbSession,
    _: EntryView,
    params: Params,
    year: AcademicYearDep,
    holiday_type_id: Annotated[int | None, Query(ge=1)] = None,
    date_from: date | None = None,
    date_to: date | None = None,
    class_section_id: Annotated[
        int | None, Query(ge=1, description="School-wide entries plus this class-section's")
    ] = None,
) -> Page[CalendarAnnualEntryRead]:
    return await annual_service.list_entries(
        db,
        params,
        year,
        holiday_type_id=holiday_type_id,
        date_from=date_from,
        date_to=date_to,
        class_section_id=class_section_id,
    )


@staff.post(
    "/annual-entries",
    response_model=CalendarAnnualEntryRead,
    status_code=status.HTTP_201_CREATED,
    summary="Add a holiday / vacation / activity (holiday types create attendance holidays)",
)
async def create_entry(
    db: DbSession, actor: EntryAdd, year: AcademicYearDep, body: CalendarAnnualEntryCreate
) -> CalendarAnnualEntryRead:
    return await annual_service.create_entry(db, actor, year, body)


@staff.get(
    "/annual-entries/{entry_id}", response_model=CalendarAnnualEntryRead, summary="Calendar entry"
)
async def read_entry(db: DbSession, _: EntryView, entry_id: int) -> CalendarAnnualEntryRead:
    return await annual_service.read_entry(db, entry_id)


@staff.patch(
    "/annual-entries/{entry_id}",
    response_model=CalendarAnnualEntryRead,
    summary="Update a calendar entry (attendance holidays follow)",
)
async def update_entry(
    db: DbSession, actor: EntryEdit, entry_id: int, body: CalendarAnnualEntryUpdate
) -> CalendarAnnualEntryRead:
    return await annual_service.update_entry(db, actor, entry_id, body)


@staff.delete(
    "/annual-entries/{entry_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Delete a calendar entry (and the attendance holidays it created)",
)
async def delete_entry(db: DbSession, actor: EntryDelete, entry_id: int) -> None:
    await annual_service.delete_entry(db, actor, entry_id)


# --- Pickers ----------------------------------------------------------------------------------


@staff.get(
    "/options/class-sections",
    response_model=Page[CalendarClassSectionRef],
    summary="Active class-sections (audience picker)",
)
async def class_section_options(
    db: DbSession, _: Pickers, params: Params
) -> Page[CalendarClassSectionRef]:
    rows, total = await paginate(db, repo.class_section_options_stmt(params.search), params)
    return Page[CalendarClassSectionRef](
        items=[CalendarClassSectionRef(id=cs.id, label=cs.label) for cs in rows],
        total=total,
        page=params.page,
        size=params.size,
    )


@staff.get(
    "/options/roles", response_model=Page[CalendarRef], summary="Active staff roles (audience)"
)
async def role_options(db: DbSession, _: CalView, params: Params) -> Page[CalendarRef]:
    rows, total = await paginate(db, repo.role_options_stmt(params.search), params)
    return Page[CalendarRef](
        items=[CalendarRef(id=r.id, name=r.name) for r in rows],
        total=total,
        page=params.page,
        size=params.size,
    )


# --- Feed / events / to-dos -------------------------------------------------------------------


@staff.get(
    "/feed",
    response_model=CalendarFeed,
    summary="Everything to draw for a date range: visible events, annual calendar, own to-dos",
)
async def staff_feed(db: DbSession, actor: CalView, start: date, end: date) -> CalendarFeed:
    return await service.staff_feed(db, actor, start, end)


@staff.get(
    "/events",
    response_model=Page[CalendarEventRead],
    summary="Events visible to me (sort: start_date, title)",
)
async def list_events(
    db: DbSession,
    actor: CalView,
    params: Params,
    date_from: date | None = None,
    date_to: date | None = None,
    audience: EventAudience | None = None,
    mine: bool = False,
) -> Page[CalendarEventRead]:
    return await service.list_events(
        db, actor, params, date_from=date_from, date_to=date_to, audience=audience, mine=mine
    )


@staff.post(
    "/events",
    response_model=CalendarEventRead,
    status_code=status.HTTP_201_CREATED,
    summary="Create an event for an audience",
)
async def create_event(
    db: DbSession, actor: CalAdd, body: CalendarEventCreate
) -> CalendarEventRead:
    return await service.create_event(db, actor, body)


@staff.get("/events/{event_id}", response_model=CalendarEventRead, summary="Event")
async def read_event(db: DbSession, actor: CalView, event_id: int) -> CalendarEventRead:
    return await service.read_event(db, actor, event_id)


@staff.patch(
    "/events/{event_id}",
    response_model=CalendarEventRead,
    summary="Update an event (creator or superadmin)",
)
async def update_event(
    db: DbSession, actor: CalEdit, event_id: int, body: CalendarEventUpdate
) -> CalendarEventRead:
    return await service.update_event(db, actor, event_id, body)


@staff.delete(
    "/events/{event_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Delete an event (creator or superadmin)",
)
async def delete_event(db: DbSession, actor: CalDelete, event_id: int) -> None:
    await service.delete_event(db, actor, event_id)


@staff.get(
    "/todos", response_model=Page[CalendarTodoRead], summary="My to-dos (sort: due_date, title)"
)
async def list_todos(
    db: DbSession,
    actor: CalView,
    params: Params,
    status_: Annotated[CalendarTodoStatus, Query(alias="status")] = CalendarTodoStatus.ALL,
    date_from: date | None = None,
    date_to: date | None = None,
) -> Page[CalendarTodoRead]:
    return await service.list_todos(
        db, actor, params, status=status_, date_from=date_from, date_to=date_to
    )


@staff.post(
    "/todos",
    response_model=CalendarTodoRead,
    status_code=status.HTTP_201_CREATED,
    summary="Add a to-do",
)
async def create_todo(db: DbSession, actor: CalAdd, body: CalendarTodoCreate) -> CalendarTodoRead:
    return await service.create_todo(db, actor, body)


@staff.patch(
    "/todos/{todo_id}", response_model=CalendarTodoRead, summary="Update / tick off my to-do"
)
async def update_todo(
    db: DbSession, actor: CalEdit, todo_id: int, body: CalendarTodoUpdate
) -> CalendarTodoRead:
    return await service.update_todo(db, actor, todo_id, body)


@staff.delete("/todos/{todo_id}", status_code=status.HTTP_204_NO_CONTENT, summary="Delete my to-do")
async def delete_todo(db: DbSession, actor: CalDelete, todo_id: int) -> None:
    await service.delete_todo(db, actor, todo_id)


# --- Portal -----------------------------------------------------------------------------------

portal = APIRouter(prefix="/portal", tags=["portal"])


@portal.get(
    "/students/{student_id}/calendar",
    response_model=CalendarFeed,
    summary="Calendar of the student / linked child: events, holidays and my to-dos",
)
async def portal_calendar(
    db: DbSession,
    current: Portal,
    year: AcademicYearDep,
    student_id: int,
    start: date,
    end: date,
) -> CalendarFeed:
    return await service.portal_feed(db, current, student_id, year, start, end)


@portal.get("/calendar/todos", response_model=Page[CalendarTodoRead], summary="My to-dos")
async def portal_list_todos(
    db: DbSession,
    current: Portal,
    params: Params,
    status_: Annotated[CalendarTodoStatus, Query(alias="status")] = CalendarTodoStatus.ALL,
    date_from: date | None = None,
    date_to: date | None = None,
) -> Page[CalendarTodoRead]:
    await service.ensure_portal_feature(db, current)
    return await service.list_todos(
        db, current, params, status=status_, date_from=date_from, date_to=date_to
    )


@portal.post(
    "/calendar/todos",
    response_model=CalendarTodoRead,
    status_code=status.HTTP_201_CREATED,
    summary="Add a to-do",
)
async def portal_create_todo(
    db: DbSession, current: Portal, body: CalendarTodoCreate
) -> CalendarTodoRead:
    await service.ensure_portal_feature(db, current)
    return await service.create_todo(db, current, body)


@portal.patch(
    "/calendar/todos/{todo_id}", response_model=CalendarTodoRead, summary="Update my to-do"
)
async def portal_update_todo(
    db: DbSession, current: Portal, todo_id: int, body: CalendarTodoUpdate
) -> CalendarTodoRead:
    await service.ensure_portal_feature(db, current)
    return await service.update_todo(db, current, todo_id, body)


@portal.delete(
    "/calendar/todos/{todo_id}", status_code=status.HTTP_204_NO_CONTENT, summary="Delete my to-do"
)
async def portal_delete_todo(db: DbSession, current: Portal, todo_id: int) -> None:
    await service.ensure_portal_feature(db, current)
    await service.delete_todo(db, current, todo_id)


router = APIRouter()
router.include_router(staff)
router.include_router(portal)
