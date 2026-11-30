"""Annual calendar: holiday types and holiday/vacation/activity entries.

Days off stay single-sourced in the attendance module: an entry whose type counts as a
holiday owns one ``attendance_holidays`` row per date (school-wide, or per targeted
class-section), kept in step through ``attendance.service.sync_owned_holidays`` whenever
the entry, its type's ``counts_as_holiday`` flag or an overlapping entry changes. This
module never reads or writes the attendance tables itself.

Legacy fixes (docs/44 §2.7): every action is permission-checked (add/type CRUD had none),
deleting a type that is still used is refused (legacy orphaned entries), the colour comes
from the type (legacy hard-coded ``#008000``), ``end_date`` is a date, and entries are
scoped to an academic year.
"""

from __future__ import annotations

from datetime import date, timedelta
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import audit
from app.core.deps import CurrentUser
from app.core.errors import Conflict, NotFound, ValidationFailed
from app.core.pagination import Page, PageParams, apply_sort, paginate
from app.modules.academic_years.models import AcademicYear
from app.modules.attendance import service as attendance_service
from app.modules.calendar import repository as repo
from app.modules.calendar.models import (
    CalendarAnnualEntry,
    CalendarAnnualEntryClassSection,
    CalendarAnnualEntryHoliday,
    CalendarHolidayType,
    EntryAudience,
)
from app.modules.calendar.schemas import (
    CalendarAnnualEntryCreate,
    CalendarAnnualEntryRead,
    CalendarAnnualEntryUpdate,
    CalendarClassSectionRef,
    CalendarHolidayTypeBrief,
    CalendarHolidayTypeCreate,
    CalendarHolidayTypeRead,
    CalendarHolidayTypeUpdate,
    CalendarRef,
    check_entry,
)

TYPE_ENTITY = "calendar_holiday_type"
ENTRY_ENTITY = "calendar_annual_entry"
DEFAULT_TYPES: tuple[dict[str, Any], ...] = (
    {"name": "Holiday", "color": "#dc2626", "counts_as_holiday": True, "sort_order": 1},
    {"name": "Vacation", "color": "#2563eb", "counts_as_holiday": True, "sort_order": 2},
    {"name": "Activity", "color": "#16a34a", "counts_as_holiday": False, "sort_order": 3},
)
TYPE_SORT = {
    "name": CalendarHolidayType.name,
    "sort_order": CalendarHolidayType.sort_order,
    "created_at": CalendarHolidayType.created_at,
}
ENTRY_SORT = {
    "start_date": CalendarAnnualEntry.start_date,
    "end_date": CalendarAnnualEntry.end_date,
    "title": CalendarAnnualEntry.title,
    "created_at": CalendarAnnualEntry.created_at,
}
ENTRY_AUDITED = (
    "holiday_type_id", "title", "description", "start_date", "end_date", "audience", "is_public",
)  # fmt: skip


def field_error(field: str, message: str) -> ValidationFailed:
    return ValidationFailed(
        message, details=[{"loc": ["body", field], "msg": message, "type": "value"}]
    )


# --- Holiday types ----------------------------------------------------------------------------


async def ensure_default_types(db: AsyncSession) -> None:
    """Create Holiday / Vacation / Activity when no type exists yet (idempotent; the
    coordinator may also call it from the seeds)."""
    if (await db.execute(select(CalendarHolidayType.id).limit(1))).first() is not None:
        return
    for spec in DEFAULT_TYPES:
        db.add(CalendarHolidayType(**spec))
    await db.flush()
    await db.commit()


async def _type_or_404(db: AsyncSession, type_id: int) -> CalendarHolidayType:
    row = await db.get(CalendarHolidayType, type_id)
    if row is None or row.deleted_at is not None:
        raise NotFound("Holiday type not found")
    return row


async def _ensure_unique_type_name(
    db: AsyncSession, name: str, exclude_id: int | None = None
) -> None:
    stmt = select(CalendarHolidayType.id).where(
        func.lower(CalendarHolidayType.name) == name.lower(),
        CalendarHolidayType.deleted_at.is_(None),
    )
    if exclude_id is not None:
        stmt = stmt.where(CalendarHolidayType.id != exclude_id)
    if (await db.execute(stmt.limit(1))).first() is not None:
        raise Conflict(f"Holiday type '{name}' already exists", code="duplicate_name")


async def list_types(
    db: AsyncSession, params: PageParams, is_active: bool | None
) -> Page[CalendarHolidayTypeRead]:
    await ensure_default_types(db)
    t = CalendarHolidayType
    stmt = select(t).where(t.deleted_at.is_(None))
    if is_active is not None:
        stmt = stmt.where(t.is_active.is_(is_active))
    if params.search:
        stmt = stmt.where(repo.ilike(t.name, params.search))
    stmt = apply_sort(stmt, params.sort, TYPE_SORT, [t.sort_order, t.name, t.id])
    rows, total = await paginate(db, stmt, params)
    counts = await repo.entry_counts_by_type(db, [r.id for r in rows])
    items = [
        CalendarHolidayTypeRead.model_validate(r).model_copy(
            update={"entry_count": counts.get(r.id, 0)}
        )
        for r in rows
    ]
    return Page[CalendarHolidayTypeRead](
        items=items, total=total, page=params.page, size=params.size
    )


async def create_type(
    db: AsyncSession, actor: CurrentUser, data: CalendarHolidayTypeCreate
) -> CalendarHolidayTypeRead:
    await _ensure_unique_type_name(db, data.name)
    row = CalendarHolidayType(**data.model_dump())
    db.add(row)
    await db.flush()
    await audit.record(db, actor, "create", TYPE_ENTITY, row.id, data.model_dump())
    await db.commit()
    return CalendarHolidayTypeRead.model_validate(row)


async def update_type(
    db: AsyncSession, actor: CurrentUser, type_id: int, data: CalendarHolidayTypeUpdate
) -> CalendarHolidayTypeRead:
    row = await _type_or_404(db, type_id)
    changes = {k: v for k, v in data.model_dump(exclude_unset=True).items() if v is not None}
    if "name" in changes:
        await _ensure_unique_type_name(db, changes["name"], exclude_id=row.id)
    before = audit.snapshot(row, changes)
    flag_changed = (
        "counts_as_holiday" in changes and changes["counts_as_holiday"] != row.counts_as_holiday
    )
    for key, value in changes.items():
        setattr(row, key, value)
    diff = audit.diff(before, audit.snapshot(row, changes))
    if diff:
        await audit.record(db, actor, "update", TYPE_ENTITY, row.id, diff)
    await db.flush()
    if flag_changed:
        # Every entry of this type starts/stops being a day off in attendance.
        removed: set[date] = set()
        entries = await repo.entries_of_type(db, row.id)
        for entry in entries:
            removed |= await sync_entry(db, actor, entry)
        await resync_overlaps(db, actor, removed, {e.id for e in entries})
    await db.commit()
    counts = await repo.entry_counts_by_type(db, [row.id])
    return CalendarHolidayTypeRead.model_validate(row).model_copy(
        update={"entry_count": counts.get(row.id, 0)}
    )


async def delete_type(db: AsyncSession, actor: CurrentUser, type_id: int) -> None:
    row = await _type_or_404(db, type_id)
    used = (await repo.entry_counts_by_type(db, [row.id])).get(row.id, 0)
    if used:
        raise Conflict(
            f"Holiday type '{row.name}' is used by {used} calendar entr"
            f"{'y' if used == 1 else 'ies'}; deactivate it instead",
            code="in_use",
            details={"entry_count": used},
        )
    row.soft_delete()
    await audit.record(db, actor, "delete", TYPE_ENTITY, row.id, {"name": row.name})
    await db.commit()


# --- Attendance holiday sync ------------------------------------------------------------------


def daterange(start: date, end: date) -> list[date]:
    return [start + timedelta(days=i) for i in range((end - start).days + 1)]


async def wanted_holidays(
    db: AsyncSession, entry: CalendarAnnualEntry
) -> set[tuple[date, int | None]]:
    """The attendance holidays ``entry`` should own right now."""
    if entry.deleted_at is not None:
        return set()
    holiday_type = await db.get(CalendarHolidayType, entry.holiday_type_id)
    if holiday_type is None or not holiday_type.counts_as_holiday:
        return set()
    scopes: list[int | None]
    if entry.audience is EntryAudience.SCHOOL:
        scopes = [None]
    else:
        scopes = [link.class_section_id for link in await repo.entry_links(db, entry.id)]
    return {(day, scope) for day in daterange(entry.start_date, entry.end_date) for scope in scopes}


async def sync_entry(
    db: AsyncSession, actor: CurrentUser | None, entry: CalendarAnnualEntry
) -> set[date]:
    """Bring the entry's attendance holidays in line; returns the dates it gave up."""
    links = await repo.owned_holidays(db, entry.id)
    owned = await attendance_service.sync_owned_holidays(
        db,
        actor,
        owned_ids=[link.attendance_holiday_id for link in links],
        wanted=await wanted_holidays(db, entry),
        name=entry.title[:150],
    )
    kept_ids = set(owned.values())
    removed: set[date] = set()
    known_ids: set[int] = set()
    for link in links:
        if link.attendance_holiday_id in kept_ids:
            known_ids.add(link.attendance_holiday_id)
            continue
        removed.add(link.date)
        await db.delete(link)
    for (day, class_section_id), holiday_id in owned.items():
        if holiday_id not in known_ids:
            db.add(
                CalendarAnnualEntryHoliday(
                    entry_id=entry.id,
                    attendance_holiday_id=holiday_id,
                    date=day,
                    class_section_id=class_section_id,
                )
            )
    await db.flush()
    return removed


async def resync_overlaps(
    db: AsyncSession, actor: CurrentUser | None, dates: set[date], exclude_ids: set[int]
) -> None:
    """Dates an entry gave up may still be days off for another (overlapping) entry that did
    not own them; let those entries take them over."""
    if not dates:
        return
    others = await repo.counting_entries_overlapping(db, min(dates), max(dates), exclude_ids)
    for other in others:
        await sync_entry(db, actor, other)


# --- Entries ----------------------------------------------------------------------------------


async def _entry_or_404(db: AsyncSession, entry_id: int) -> CalendarAnnualEntry:
    row = await db.get(CalendarAnnualEntry, entry_id)
    if row is None or row.deleted_at is not None:
        raise NotFound("Calendar entry not found")
    return row


async def hydrate_entries(
    db: AsyncSession, rows: list[CalendarAnnualEntry]
) -> list[CalendarAnnualEntryRead]:
    types = await repo.types_by_id(db, (r.holiday_type_id for r in rows))
    sections = await repo.entry_class_sections(db, (r.id for r in rows))
    labels = await repo.class_section_labels(db, {cs for ids in sections.values() for cs in ids})
    holidays = await repo.owned_holiday_counts(db, (r.id for r in rows))
    users = await repo.usernames(db, (r.created_by_user_id for r in rows))
    years = (
        {
            y.id: y.name
            for y in (
                await db.execute(
                    select(AcademicYear).where(
                        AcademicYear.id.in_({r.academic_year_id for r in rows})
                    )
                )
            ).scalars()
        }
        if rows
        else {}
    )
    result: list[CalendarAnnualEntryRead] = []
    for r in rows:
        t = types[r.holiday_type_id]
        result.append(
            CalendarAnnualEntryRead(
                id=r.id,
                academic_year=CalendarRef(
                    id=r.academic_year_id, name=years.get(r.academic_year_id, "")
                ),
                holiday_type=CalendarHolidayTypeBrief(
                    id=t.id, name=t.name, color=t.color, counts_as_holiday=t.counts_as_holiday
                ),
                title=r.title,
                description=r.description,
                start_date=r.start_date,
                end_date=r.end_date,
                days=(r.end_date - r.start_date).days + 1,
                audience=r.audience,
                class_sections=[
                    CalendarClassSectionRef(id=cs, label=labels.get(cs, ""))
                    for cs in sections.get(r.id, [])
                ],
                is_public=r.is_public,
                holiday_days=holidays.get(r.id, 0),
                created_by=users.get(r.created_by_user_id or 0),
                created_at=r.created_at,
                updated_at=r.updated_at,
            )
        )
    return result


async def list_entries(
    db: AsyncSession,
    params: PageParams,
    year: AcademicYear,
    *,
    holiday_type_id: int | None,
    date_from: date | None,
    date_to: date | None,
    class_section_id: int | None,
) -> Page[CalendarAnnualEntryRead]:
    stmt = repo.entries_stmt(
        year_id=year.id,
        holiday_type_id=holiday_type_id,
        date_from=date_from,
        date_to=date_to,
        class_section_id=class_section_id,
        search=params.search,
    )
    stmt = apply_sort(
        stmt, params.sort, ENTRY_SORT, [CalendarAnnualEntry.start_date, CalendarAnnualEntry.id]
    )
    rows, total = await paginate(db, stmt, params)
    return Page[CalendarAnnualEntryRead](
        items=await hydrate_entries(db, rows), total=total, page=params.page, size=params.size
    )


async def read_entry(db: AsyncSession, entry_id: int) -> CalendarAnnualEntryRead:
    return (await hydrate_entries(db, [await _entry_or_404(db, entry_id)]))[0]


async def _check_type(db: AsyncSession, type_id: int, current: int | None) -> None:
    if type_id == current:
        return
    row = await db.get(CalendarHolidayType, type_id)
    if row is None or row.deleted_at is not None or not row.is_active:
        raise field_error("holiday_type_id", "Unknown or inactive holiday type")


async def _check_sections(db: AsyncSession, ids: list[int]) -> None:
    missing = set(ids) - await repo.active_class_section_ids(db, ids)
    if missing:
        raise ValidationFailed(
            "Unknown or inactive class-section",
            details=[
                {
                    "loc": ["body", "class_section_ids"],
                    "msg": f"Unknown or inactive class-section(s): {sorted(missing)}",
                    "type": "value",
                }
            ],
        )


def _check_in_year(year: AcademicYear, start: date, end: date) -> None:
    if start < year.start_date or end > year.end_date:
        raise field_error(
            "start_date",
            f"Dates must fall inside the academic year {year.name} "
            f"({year.start_date.isoformat()} to {year.end_date.isoformat()})",
        )


async def _set_sections(db: AsyncSession, entry: CalendarAnnualEntry, ids: list[int]) -> None:
    current = {link.class_section_id: link for link in await repo.entry_links(db, entry.id)}
    for cs_id, link in current.items():
        if cs_id not in ids:
            await db.delete(link)
    for cs_id in ids:
        if cs_id not in current:
            db.add(CalendarAnnualEntryClassSection(entry_id=entry.id, class_section_id=cs_id))
    await db.flush()


async def create_entry(
    db: AsyncSession, actor: CurrentUser, year: AcademicYear, data: CalendarAnnualEntryCreate
) -> CalendarAnnualEntryRead:
    assert data.end_date is not None  # noqa: S101 - set by the schema validator
    await _check_type(db, data.holiday_type_id, None)
    await _check_sections(db, data.class_section_ids)
    _check_in_year(year, data.start_date, data.end_date)
    row = CalendarAnnualEntry(
        academic_year_id=year.id,
        **data.model_dump(exclude={"class_section_ids"}),
        created_by_user_id=actor.id,
    )
    db.add(row)
    await db.flush()
    await _set_sections(db, row, data.class_section_ids)
    await sync_entry(db, actor, row)
    await audit.record(
        db,
        actor,
        "create",
        ENTRY_ENTITY,
        row.id,
        {**audit.snapshot(row, ENTRY_AUDITED), "class_section_ids": data.class_section_ids},
    )
    await db.commit()
    return (await hydrate_entries(db, [row]))[0]


async def update_entry(
    db: AsyncSession, actor: CurrentUser, entry_id: int, data: CalendarAnnualEntryUpdate
) -> CalendarAnnualEntryRead:
    row = await _entry_or_404(db, entry_id)
    changes = data.model_dump(exclude_unset=True)
    for key in ("holiday_type_id", "title", "start_date", "end_date", "audience", "is_public"):
        if key in changes and changes[key] is None:
            changes.pop(key)
    sections = changes.pop("class_section_ids", None)
    audience = changes.get("audience", row.audience)
    if sections is None:
        current = [link.class_section_id for link in await repo.entry_links(db, row.id)]
        sections = [] if audience is EntryAudience.SCHOOL else current
    sections = sorted(set(sections))
    start = changes.get("start_date", row.start_date)
    end = changes.get("end_date", row.end_date)
    try:
        check_entry(start, end, audience, sections)
    except ValueError as exc:
        raise field_error("start_date", str(exc)) from exc
    if "holiday_type_id" in changes:
        await _check_type(db, changes["holiday_type_id"], row.holiday_type_id)
    await _check_sections(db, sections)
    year = await db.get(AcademicYear, row.academic_year_id)
    if year is not None:
        _check_in_year(year, start, end)
    old_sections = [link.class_section_id for link in await repo.entry_links(db, row.id)]
    before = audit.snapshot(row, changes)
    for key, value in changes.items():
        setattr(row, key, value)
    await db.flush()
    await _set_sections(db, row, sections)
    removed = await sync_entry(db, actor, row)
    await resync_overlaps(db, actor, removed, {row.id})
    diff = audit.diff(before, audit.snapshot(row, changes))
    if old_sections != sections:
        diff["class_section_ids"] = {"from": old_sections, "to": sections}
    if diff:
        await audit.record(db, actor, "update", ENTRY_ENTITY, row.id, diff)
    await db.commit()
    return (await hydrate_entries(db, [row]))[0]


async def delete_entry(db: AsyncSession, actor: CurrentUser, entry_id: int) -> None:
    row = await _entry_or_404(db, entry_id)
    row.soft_delete()
    await db.flush()
    removed = await sync_entry(db, actor, row)  # deleted: gives up every owned holiday
    await resync_overlaps(db, actor, removed, {row.id})
    for link in await repo.entry_links(db, row.id):
        await db.delete(link)
    await audit.record(
        db,
        actor,
        "delete",
        ENTRY_ENTITY,
        row.id,
        {"title": row.title, "start_date": row.start_date, "end_date": row.end_date},
    )
    await db.commit()


# --- Public helpers for other modules -----------------------------------------------------------


async def public_entries(db: AsyncSession, year_id: int) -> list[CalendarAnnualEntryRead]:
    """Entries flagged for the public website in ``year_id`` (for the front CMS)."""
    stmt = (
        select(CalendarAnnualEntry)
        .where(
            CalendarAnnualEntry.deleted_at.is_(None),
            CalendarAnnualEntry.academic_year_id == year_id,
            CalendarAnnualEntry.is_public.is_(True),
        )
        .order_by(CalendarAnnualEntry.start_date, CalendarAnnualEntry.id)
    )
    return await hydrate_entries(db, list((await db.execute(stmt)).scalars().all()))
