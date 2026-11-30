"""Calendar & to-do: events with an audience, personal to-dos and the calendar feeds (staff
and portal). Annual-calendar entries live in ``annual_service``.

Legacy fixes (docs/44 §1.7): events and to-dos are ownership-checked on every read and
mutation (legacy let any student delete any event and rewrote other users' events into
tasks), "protected" no longer silently means "all staff", to-dos are a separate table keyed
by user (no ``event_for`` id collisions between staff and students), and the staff feed only
shows the selected range of holidays instead of every past session.
"""

from __future__ import annotations

from datetime import date
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import audit
from app.core.db import utcnow
from app.core.deps import CurrentUser
from app.core.errors import NotFound, PermissionDenied, ValidationFailed
from app.core.ownership import ensure_student_access
from app.core.pagination import Page, PageParams, apply_sort, paginate
from app.modules.academic_years.models import AcademicYear
from app.modules.calendar import repository as repo
from app.modules.calendar.models import (
    CalendarAnnualEntry,
    CalendarEvent,
    CalendarEventClassSection,
    CalendarEventRole,
    CalendarHolidayType,
    CalendarTodo,
    EventAudience,
)
from app.modules.calendar.schemas import (
    CalendarClassSectionRef,
    CalendarEventCreate,
    CalendarEventRead,
    CalendarEventUpdate,
    CalendarFeed,
    CalendarFeedItem,
    CalendarItemKind,
    CalendarRef,
    CalendarTodoCreate,
    CalendarTodoRead,
    CalendarTodoStatus,
    CalendarTodoUpdate,
    check_event,
)
from app.modules.core_students.models import Enrollment
from app.modules.dashboard.service import school_today
from app.modules.settings.service import is_module_enabled

EVENT_ENTITY = "calendar_event"
TODO_ENTITY = "calendar_todo"
MAX_FEED_DAYS = 100
PORTAL_FEATURE = "calendar_to_do_list"
EVENT_SORT = {
    "start_date": CalendarEvent.start_date,
    "title": CalendarEvent.title,
    "created_at": CalendarEvent.created_at,
}
TODO_SORT = {
    "due_date": CalendarTodo.due_date,
    "title": CalendarTodo.title,
    "is_done": CalendarTodo.is_done,
    "created_at": CalendarTodo.created_at,
}
EVENT_AUDITED = (
    "title", "description", "start_date", "end_date", "start_time", "end_time", "color",
    "audience",
)  # fmt: skip


def _field_error(field: str, message: str) -> ValidationFailed:
    return ValidationFailed(
        message, details=[{"loc": ["body", field], "msg": message, "type": "value"}]
    )


def check_range(start: date, end: date) -> None:
    if end < start:
        raise ValidationFailed("end cannot be before start", code="invalid_range")
    if (end - start).days + 1 > MAX_FEED_DAYS:
        raise ValidationFailed(
            f"The range can cover at most {MAX_FEED_DAYS} days", code="invalid_range"
        )


# --- Events -----------------------------------------------------------------------------------


def _visibility(actor: CurrentUser) -> Any:
    return repo.staff_event_visibility(actor.id, actor.user.role_id, actor.is_superadmin)


def _can_manage(actor: CurrentUser, event: CalendarEvent) -> bool:
    return event.created_by_user_id == actor.id or actor.is_superadmin


async def hydrate_events(
    db: AsyncSession, actor: CurrentUser | None, rows: list[CalendarEvent]
) -> list[CalendarEventRead]:
    ids = [r.id for r in rows]
    roles = await repo.event_roles(db, ids)
    sections = await repo.event_class_sections(db, ids)
    role_names = await repo.role_names(db, {r for v in roles.values() for r in v})
    labels = await repo.class_section_labels(db, {c for v in sections.values() for c in v})
    users = await repo.usernames(db, (r.created_by_user_id for r in rows))
    can_edit = actor is not None and actor.has("calendar_todo", "edit")
    result: list[CalendarEventRead] = []
    for r in rows:
        mine = actor is not None and r.created_by_user_id == actor.id
        result.append(
            CalendarEventRead(
                id=r.id,
                title=r.title,
                description=r.description,
                start_date=r.start_date,
                end_date=r.end_date,
                start_time=r.start_time,
                end_time=r.end_time,
                color=r.color,
                audience=r.audience,
                roles=[CalendarRef(id=i, name=role_names.get(i, "")) for i in sorted(roles[r.id])],
                class_sections=[
                    CalendarClassSectionRef(id=i, label=labels.get(i, ""))
                    for i in sorted(sections[r.id])
                ],
                created_by=users.get(r.created_by_user_id),
                is_mine=mine,
                can_edit=bool(actor is not None and can_edit and (mine or actor.is_superadmin)),
                created_at=r.created_at,
                updated_at=r.updated_at,
            )
        )
    return result


async def _visible_event_or_404(
    db: AsyncSession, actor: CurrentUser, event_id: int
) -> CalendarEvent:
    stmt = select(CalendarEvent).where(
        CalendarEvent.id == event_id, CalendarEvent.deleted_at.is_(None), _visibility(actor)
    )
    row = (await db.execute(stmt)).scalar_one_or_none()
    if row is None:
        raise NotFound("Event not found")
    return row


async def _managed_event(db: AsyncSession, actor: CurrentUser, event_id: int) -> CalendarEvent:
    row = await _visible_event_or_404(db, actor, event_id)
    if not _can_manage(actor, row):
        raise PermissionDenied("Only the person who created this event can change it")
    return row


async def list_events(
    db: AsyncSession,
    actor: CurrentUser,
    params: PageParams,
    *,
    date_from: date | None,
    date_to: date | None,
    audience: EventAudience | None,
    mine: bool,
) -> Page[CalendarEventRead]:
    stmt = repo.events_stmt(_visibility(actor), date_from, date_to, params.search)
    if audience is not None:
        stmt = stmt.where(CalendarEvent.audience == audience)
    if mine:
        stmt = stmt.where(CalendarEvent.created_by_user_id == actor.id)
    stmt = apply_sort(stmt, params.sort, EVENT_SORT, [CalendarEvent.start_date, CalendarEvent.id])
    rows, total = await paginate(db, stmt, params)
    return Page[CalendarEventRead](
        items=await hydrate_events(db, actor, rows),
        total=total,
        page=params.page,
        size=params.size,
    )


async def read_event(db: AsyncSession, actor: CurrentUser, event_id: int) -> CalendarEventRead:
    return (await hydrate_events(db, actor, [await _visible_event_or_404(db, actor, event_id)]))[0]


async def _check_targets(db: AsyncSession, role_ids: list[int], section_ids: list[int]) -> None:
    if role_ids:
        known = await repo.role_names(db, role_ids)
        missing = sorted(set(role_ids) - known.keys())
        if missing:
            raise _field_error("role_ids", f"Unknown role(s): {missing}")
    if section_ids:
        missing = sorted(set(section_ids) - await repo.active_class_section_ids(db, section_ids))
        if missing:
            raise _field_error("class_section_ids", f"Unknown class-section(s): {missing}")


async def _set_targets(
    db: AsyncSession, event: CalendarEvent, role_ids: list[int], section_ids: list[int]
) -> None:
    roles = await repo.event_roles(db, [event.id])
    sections = await repo.event_class_sections(db, [event.id])
    current_roles, current_sections = set(roles[event.id]), set(sections[event.id])
    if current_roles != set(role_ids):
        stmt = select(CalendarEventRole).where(CalendarEventRole.event_id == event.id)
        for link in (await db.execute(stmt)).scalars():
            if link.role_id not in role_ids:
                await db.delete(link)
        for role_id in set(role_ids) - current_roles:
            db.add(CalendarEventRole(event_id=event.id, role_id=role_id))
    if current_sections != set(section_ids):
        stmt2 = select(CalendarEventClassSection).where(
            CalendarEventClassSection.event_id == event.id
        )
        for link2 in (await db.execute(stmt2)).scalars():
            if link2.class_section_id not in section_ids:
                await db.delete(link2)
        for cs_id in set(section_ids) - current_sections:
            db.add(CalendarEventClassSection(event_id=event.id, class_section_id=cs_id))
    await db.flush()


async def create_event(
    db: AsyncSession, actor: CurrentUser, data: CalendarEventCreate
) -> CalendarEventRead:
    await _check_targets(db, data.role_ids, data.class_section_ids)
    row = CalendarEvent(
        **data.model_dump(exclude={"role_ids", "class_section_ids"}),
        created_by_user_id=actor.id,
    )
    db.add(row)
    await db.flush()
    await _set_targets(db, row, data.role_ids, data.class_section_ids)
    await audit.record(
        db,
        actor,
        "create",
        EVENT_ENTITY,
        row.id,
        {
            **audit.snapshot(row, EVENT_AUDITED),
            "role_ids": data.role_ids,
            "class_section_ids": data.class_section_ids,
        },
    )
    await db.commit()
    return (await hydrate_events(db, actor, [row]))[0]


async def update_event(
    db: AsyncSession, actor: CurrentUser, event_id: int, data: CalendarEventUpdate
) -> CalendarEventRead:
    row = await _managed_event(db, actor, event_id)
    changes = data.model_dump(exclude_unset=True)
    for key in ("title", "start_date", "end_date", "color", "audience"):
        if key in changes and changes[key] is None:
            changes.pop(key)
    roles = await repo.event_roles(db, [row.id])
    sections = await repo.event_class_sections(db, [row.id])
    audience = changes.get("audience", row.audience)
    role_ids = changes.pop("role_ids", None)
    section_ids = changes.pop("class_section_ids", None)
    role_ids = sorted(set(roles[row.id] if role_ids is None else role_ids))
    section_ids = sorted(set(sections[row.id] if section_ids is None else section_ids))
    # Changing the audience drops the targets of the old one unless new ones are sent.
    if audience is not EventAudience.ROLES:
        role_ids = [] if "role_ids" not in data.model_fields_set else role_ids
    if audience is not EventAudience.CLASS_SECTIONS:
        section_ids = [] if "class_section_ids" not in data.model_fields_set else section_ids
    start_date = changes.get("start_date", row.start_date)
    end_date = changes.get("end_date", row.end_date)
    start_time = changes.get("start_time", row.start_time)
    end_time = changes.get("end_time", row.end_time)
    try:
        check_event(start_date, end_date, start_time, end_time, audience, role_ids, section_ids)
    except ValueError as exc:
        raise _field_error("start_date", str(exc)) from exc
    await _check_targets(db, role_ids, section_ids)
    before = {
        **audit.snapshot(row, changes),
        "role_ids": sorted(roles[row.id]),
        "class_section_ids": sorted(sections[row.id]),
    }
    for key, value in changes.items():
        setattr(row, key, value)
    await _set_targets(db, row, role_ids, section_ids)
    after = {
        **audit.snapshot(row, changes),
        "role_ids": role_ids,
        "class_section_ids": section_ids,
    }
    diff = audit.diff(before, after)
    if diff:
        await audit.record(db, actor, "update", EVENT_ENTITY, row.id, diff)
    await db.commit()
    return (await hydrate_events(db, actor, [row]))[0]


async def delete_event(db: AsyncSession, actor: CurrentUser, event_id: int) -> None:
    row = await _managed_event(db, actor, event_id)
    await _set_targets(db, row, [], [])  # links would otherwise pin roles/class-sections
    row.soft_delete()
    await audit.record(
        db,
        actor,
        "delete",
        EVENT_ENTITY,
        row.id,
        {"title": row.title, "start_date": row.start_date},
    )
    await db.commit()


# --- To-dos (owner only, staff and portal accounts alike) -------------------------------------


def _todo_read(row: CalendarTodo, today: date) -> CalendarTodoRead:
    return CalendarTodoRead.model_validate(row).model_copy(
        update={"is_overdue": not row.is_done and row.due_date < today}
    )


async def _own_todo(db: AsyncSession, owner: CurrentUser, todo_id: int) -> CalendarTodo:
    row = await db.get(CalendarTodo, todo_id)
    if row is None or row.user_id != owner.id:
        raise NotFound("To-do not found")
    return row


async def list_todos(
    db: AsyncSession,
    owner: CurrentUser,
    params: PageParams,
    *,
    status: CalendarTodoStatus,
    date_from: date | None,
    date_to: date | None,
) -> Page[CalendarTodoRead]:
    t = CalendarTodo
    stmt = select(t).where(t.user_id == owner.id)
    if status is CalendarTodoStatus.OPEN:
        stmt = stmt.where(t.is_done.is_(False))
    elif status is CalendarTodoStatus.DONE:
        stmt = stmt.where(t.is_done.is_(True))
    if date_from is not None:
        stmt = stmt.where(t.due_date >= date_from)
    if date_to is not None:
        stmt = stmt.where(t.due_date <= date_to)
    if params.search:
        stmt = stmt.where(repo.ilike(t.title, params.search))
    stmt = apply_sort(stmt, params.sort, TODO_SORT, [t.is_done, t.due_date, t.id])
    rows, total = await paginate(db, stmt, params)
    today = await school_today(db)
    return Page[CalendarTodoRead](
        items=[_todo_read(r, today) for r in rows],
        total=total,
        page=params.page,
        size=params.size,
    )


async def create_todo(
    db: AsyncSession, owner: CurrentUser, data: CalendarTodoCreate
) -> CalendarTodoRead:
    row = CalendarTodo(
        user_id=owner.id,
        title=data.title,
        due_date=data.due_date,
        is_done=data.is_done,
        done_at=utcnow() if data.is_done else None,
    )
    db.add(row)
    await db.flush()
    await audit.record(db, owner, "create", TODO_ENTITY, row.id, data.model_dump())
    await db.commit()
    return _todo_read(row, await school_today(db))


async def update_todo(
    db: AsyncSession, owner: CurrentUser, todo_id: int, data: CalendarTodoUpdate
) -> CalendarTodoRead:
    row = await _own_todo(db, owner, todo_id)
    changes = {k: v for k, v in data.model_dump(exclude_unset=True).items() if v is not None}
    before = audit.snapshot(row, changes)
    for key, value in changes.items():
        setattr(row, key, value)
    if "is_done" in changes:
        row.done_at = utcnow() if row.is_done else None
    diff = audit.diff(before, audit.snapshot(row, changes))
    if diff:
        await audit.record(db, owner, "update", TODO_ENTITY, row.id, diff)
    await db.commit()
    return _todo_read(row, await school_today(db))


async def delete_todo(db: AsyncSession, owner: CurrentUser, todo_id: int) -> None:
    row = await _own_todo(db, owner, todo_id)
    await db.delete(row)
    await audit.record(db, owner, "delete", TODO_ENTITY, todo_id, {"title": row.title})
    await db.commit()


# --- Feeds ------------------------------------------------------------------------------------


def _event_item(r: CalendarEvent, can_edit: bool) -> CalendarFeedItem:
    return CalendarFeedItem(
        kind=CalendarItemKind.EVENT,
        id=r.id,
        title=r.title,
        description=r.description,
        start_date=r.start_date,
        end_date=r.end_date,
        start_time=r.start_time,
        end_time=r.end_time,
        color=r.color,
        audience=r.audience.value,
        can_edit=can_edit,
    )


async def _holiday_items(
    db: AsyncSession, start: date, end: date, visibility: Any | None, can_edit: bool
) -> list[CalendarFeedItem]:
    if not await is_module_enabled(db, "annual_calendar"):
        return []
    e = CalendarAnnualEntry
    stmt = (
        select(e, CalendarHolidayType)
        .join(CalendarHolidayType, CalendarHolidayType.id == e.holiday_type_id)
        .where(e.deleted_at.is_(None), e.start_date <= end, e.end_date >= start)
        .order_by(e.start_date, e.id)
    )
    if visibility is not None:
        stmt = stmt.where(visibility)
    return [
        CalendarFeedItem(
            kind=CalendarItemKind.HOLIDAY,
            id=entry.id,
            title=entry.title,
            description=entry.description,
            start_date=entry.start_date,
            end_date=entry.end_date,
            color=holiday_type.color,
            audience=entry.audience.value,
            holiday_type=holiday_type.name,
            counts_as_holiday=holiday_type.counts_as_holiday,
            can_edit=can_edit,
        )
        for entry, holiday_type in (await db.execute(stmt)).all()
    ]


async def _todo_items(
    db: AsyncSession, owner: CurrentUser, start: date, end: date
) -> list[CalendarFeedItem]:
    stmt = (
        select(CalendarTodo)
        .where(
            CalendarTodo.user_id == owner.id,
            CalendarTodo.due_date >= start,
            CalendarTodo.due_date <= end,
        )
        .order_by(CalendarTodo.due_date, CalendarTodo.id)
    )
    return [
        CalendarFeedItem(
            kind=CalendarItemKind.TODO,
            id=t.id,
            title=t.title,
            start_date=t.due_date,
            end_date=t.due_date,
            color="#64748b",
            is_done=t.is_done,
            can_edit=True,
        )
        for t in (await db.execute(stmt)).scalars()
    ]


async def staff_feed(db: AsyncSession, actor: CurrentUser, start: date, end: date) -> CalendarFeed:
    check_range(start, end)
    stmt = repo.events_stmt(_visibility(actor), start, end, None).order_by(
        CalendarEvent.start_date, CalendarEvent.start_time, CalendarEvent.id
    )
    can_edit = actor.has("calendar_todo", "edit")
    events = [
        _event_item(r, can_edit and _can_manage(actor, r))
        for r in (await db.execute(stmt)).scalars()
    ]
    holidays = await _holiday_items(db, start, end, None, actor.has("annual_calendar", "edit"))
    todos = await _todo_items(db, actor, start, end)
    return CalendarFeed(start=start, end=end, items=[*holidays, *events, *todos])


# --- Portal -----------------------------------------------------------------------------------


async def ensure_portal_feature(db: AsyncSession, current: CurrentUser) -> None:
    from app.modules.portal.service import ensure_feature

    await ensure_feature(db, current, PORTAL_FEATURE, "calendar_to_do_list")


async def portal_feed(
    db: AsyncSession,
    current: CurrentUser,
    student_id: int,
    year: AcademicYear,
    start: date,
    end: date,
) -> CalendarFeed:
    """Events and annual-calendar entries for the student's class-section in ``year``, plus
    the signed-in user's own to-dos. Ownership: the student, or a linked child (404)."""
    await ensure_portal_feature(db, current)
    await ensure_student_access(db, current, student_id)
    check_range(start, end)
    enrollment = (
        await db.execute(
            select(Enrollment).where(
                Enrollment.student_id == student_id, Enrollment.academic_year_id == year.id
            )
        )
    ).scalar_one_or_none()
    class_section_id = enrollment.class_section_id if enrollment else None
    stmt = repo.events_stmt(
        repo.portal_event_visibility(class_section_id), start, end, None
    ).order_by(CalendarEvent.start_date, CalendarEvent.start_time, CalendarEvent.id)
    events = [_event_item(r, False) for r in (await db.execute(stmt)).scalars()]
    holidays = await _holiday_items(
        db, start, end, repo.entry_visible_to_section(class_section_id), False
    )
    todos = await _todo_items(db, current, start, end)
    return CalendarFeed(start=start, end=end, items=[*holidays, *events, *todos])
