"""Calendar queries (no business rules)."""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable
from datetime import date
from typing import Any

from sqlalchemy import ColumnElement, Select, and_, exists, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.pagination import like_pattern
from app.modules.calendar.models import (
    CalendarAnnualEntry,
    CalendarAnnualEntryClassSection,
    CalendarAnnualEntryHoliday,
    CalendarEvent,
    CalendarEventClassSection,
    CalendarEventRole,
    CalendarHolidayType,
    EntryAudience,
    EventAudience,
)
from app.modules.core_academics.models import ClassSection, SchoolClass, Section
from app.modules.roles.models import Role
from app.modules.users.models import User


def ilike(column: Any, term: str) -> ColumnElement[bool]:
    result: ColumnElement[bool] = column.ilike(like_pattern(term), escape="\\")
    return result


def overlaps(start_col: Any, end_col: Any, start: date | None, end: date | None) -> list[Any]:
    clauses: list[Any] = []
    if start is not None:
        clauses.append(end_col >= start)
    if end is not None:
        clauses.append(start_col <= end)
    return clauses


async def usernames(db: AsyncSession, ids: Iterable[int | None]) -> dict[int, str]:
    wanted = {i for i in ids if i is not None}
    if not wanted:
        return {}
    rows = await db.execute(select(User.id, User.username).where(User.id.in_(wanted)))
    return {row[0]: row[1] for row in rows.all()}


async def class_section_labels(db: AsyncSession, ids: Iterable[int]) -> dict[int, str]:
    wanted = set(ids)
    if not wanted:
        return {}
    rows = (await db.execute(select(ClassSection).where(ClassSection.id.in_(wanted)))).scalars()
    return {cs.id: cs.label for cs in rows}


async def active_class_section_ids(db: AsyncSession, ids: Iterable[int]) -> set[int]:
    wanted = set(ids)
    if not wanted:
        return set()
    stmt = (
        select(ClassSection.id)
        .join(SchoolClass, SchoolClass.id == ClassSection.class_id)
        .join(Section, Section.id == ClassSection.section_id)
        .where(
            ClassSection.id.in_(wanted),
            ClassSection.is_active.is_(True),
            SchoolClass.deleted_at.is_(None),
            Section.deleted_at.is_(None),
        )
    )
    return set((await db.execute(stmt)).scalars().all())


async def role_names(db: AsyncSession, ids: Iterable[int]) -> dict[int, str]:
    wanted = set(ids)
    if not wanted:
        return {}
    rows = await db.execute(select(Role.id, Role.name).where(Role.id.in_(wanted)))
    return {row[0]: row[1] for row in rows.all()}


def class_section_options_stmt(search: str | None) -> Select[Any]:
    stmt = (
        select(ClassSection)
        .join(SchoolClass, SchoolClass.id == ClassSection.class_id)
        .join(Section, Section.id == ClassSection.section_id)
        .where(
            ClassSection.is_active.is_(True),
            SchoolClass.deleted_at.is_(None),
            Section.deleted_at.is_(None),
        )
    )
    if search:
        stmt = stmt.where(
            or_(
                ilike(SchoolClass.name, search),
                ilike(Section.name, search),
                ilike(SchoolClass.name + " - " + Section.name, search),
            )
        )
    return stmt.order_by(SchoolClass.sort_order, SchoolClass.name, Section.name)


def role_options_stmt(search: str | None) -> Select[Any]:
    stmt = select(Role).where(Role.is_active.is_(True))
    if search:
        stmt = stmt.where(ilike(Role.name, search))
    return stmt.order_by(Role.name)


# --- Holiday types / entries -------------------------------------------------------------------


async def entry_counts_by_type(db: AsyncSession, type_ids: Iterable[int]) -> dict[int, int]:
    wanted = set(type_ids)
    if not wanted:
        return {}
    stmt = (
        select(CalendarAnnualEntry.holiday_type_id, func.count())
        .where(
            CalendarAnnualEntry.holiday_type_id.in_(wanted),
            CalendarAnnualEntry.deleted_at.is_(None),
        )
        .group_by(CalendarAnnualEntry.holiday_type_id)
    )
    return {row[0]: int(row[1]) for row in (await db.execute(stmt)).all()}


async def types_by_id(db: AsyncSession, ids: Iterable[int]) -> dict[int, CalendarHolidayType]:
    wanted = set(ids)
    if not wanted:
        return {}
    stmt = select(CalendarHolidayType).where(CalendarHolidayType.id.in_(wanted))
    return {t.id: t for t in (await db.execute(stmt)).scalars()}


async def entry_class_sections(db: AsyncSession, entry_ids: Iterable[int]) -> dict[int, list[int]]:
    wanted = set(entry_ids)
    result: dict[int, list[int]] = defaultdict(list)
    if not wanted:
        return result
    stmt = (
        select(CalendarAnnualEntryClassSection)
        .where(CalendarAnnualEntryClassSection.entry_id.in_(wanted))
        .order_by(CalendarAnnualEntryClassSection.class_section_id)
    )
    for link in (await db.execute(stmt)).scalars():
        result[link.entry_id].append(link.class_section_id)
    return result


async def entry_links(db: AsyncSession, entry_id: int) -> list[CalendarAnnualEntryClassSection]:
    stmt = select(CalendarAnnualEntryClassSection).where(
        CalendarAnnualEntryClassSection.entry_id == entry_id
    )
    return list((await db.execute(stmt)).scalars().all())


async def owned_holidays(db: AsyncSession, entry_id: int) -> list[CalendarAnnualEntryHoliday]:
    stmt = select(CalendarAnnualEntryHoliday).where(CalendarAnnualEntryHoliday.entry_id == entry_id)
    return list((await db.execute(stmt)).scalars().all())


async def owned_holiday_counts(db: AsyncSession, entry_ids: Iterable[int]) -> dict[int, int]:
    wanted = set(entry_ids)
    if not wanted:
        return {}
    stmt = (
        select(CalendarAnnualEntryHoliday.entry_id, func.count())
        .where(CalendarAnnualEntryHoliday.entry_id.in_(wanted))
        .group_by(CalendarAnnualEntryHoliday.entry_id)
    )
    return {row[0]: int(row[1]) for row in (await db.execute(stmt)).all()}


def entries_stmt(
    *,
    year_id: int | None,
    holiday_type_id: int | None,
    date_from: date | None,
    date_to: date | None,
    class_section_id: int | None,
    search: str | None,
) -> Select[Any]:
    e = CalendarAnnualEntry
    stmt = select(e).where(e.deleted_at.is_(None))
    if year_id is not None:
        stmt = stmt.where(e.academic_year_id == year_id)
    if holiday_type_id is not None:
        stmt = stmt.where(e.holiday_type_id == holiday_type_id)
    stmt = stmt.where(*overlaps(e.start_date, e.end_date, date_from, date_to))
    if class_section_id is not None:
        stmt = stmt.where(entry_visible_to_section(class_section_id))
    if search:
        stmt = stmt.where(or_(ilike(e.title, search), ilike(e.description, search)))
    return stmt


def entry_visible_to_section(class_section_id: int | None) -> ColumnElement[bool]:
    """School-wide entries, plus those targeting ``class_section_id``."""
    school: ColumnElement[bool] = CalendarAnnualEntry.audience == EntryAudience.SCHOOL
    if class_section_id is None:
        return school
    linked = exists().where(
        CalendarAnnualEntryClassSection.entry_id == CalendarAnnualEntry.id,
        CalendarAnnualEntryClassSection.class_section_id == class_section_id,
    )
    return or_(school, linked)


async def counting_entries_overlapping(
    db: AsyncSession, start: date, end: date, exclude_ids: Iterable[int]
) -> list[CalendarAnnualEntry]:
    e = CalendarAnnualEntry
    stmt = (
        select(e)
        .join(CalendarHolidayType, CalendarHolidayType.id == e.holiday_type_id)
        .where(
            e.deleted_at.is_(None),
            CalendarHolidayType.counts_as_holiday.is_(True),
            e.start_date <= end,
            e.end_date >= start,
        )
        .order_by(e.id)
    )
    excluded = set(exclude_ids)
    if excluded:
        stmt = stmt.where(e.id.not_in(excluded))
    return list((await db.execute(stmt)).scalars().all())


async def entries_of_type(db: AsyncSession, type_id: int) -> list[CalendarAnnualEntry]:
    stmt = select(CalendarAnnualEntry).where(
        CalendarAnnualEntry.holiday_type_id == type_id, CalendarAnnualEntry.deleted_at.is_(None)
    )
    return list((await db.execute(stmt)).scalars().all())


# --- Events ------------------------------------------------------------------------------------


def staff_event_visibility(user_id: int, role_id: int | None, superadmin: bool) -> Any:
    """What a staff user sees: their own events, every shared event except role-targeted
    ones of other roles (superadmins see those too); never someone else's private event."""
    shared = CalendarEvent.audience.in_(
        (
            EventAudience.PUBLIC,
            EventAudience.STAFF,
            EventAudience.STUDENTS,
            EventAudience.CLASS_SECTIONS,
        )
    )
    clauses: list[Any] = [CalendarEvent.created_by_user_id == user_id, shared]
    if superadmin:
        clauses.append(CalendarEvent.audience == EventAudience.ROLES)
    elif role_id is not None:
        clauses.append(
            and_(
                CalendarEvent.audience == EventAudience.ROLES,
                exists().where(
                    CalendarEventRole.event_id == CalendarEvent.id,
                    CalendarEventRole.role_id == role_id,
                ),
            )
        )
    return or_(*clauses)


def portal_event_visibility(class_section_id: int | None) -> Any:
    """Students/parents: public, all-students events, and their class-section's events."""
    clauses: list[Any] = [
        CalendarEvent.audience.in_((EventAudience.PUBLIC, EventAudience.STUDENTS))
    ]
    if class_section_id is not None:
        clauses.append(
            and_(
                CalendarEvent.audience == EventAudience.CLASS_SECTIONS,
                exists().where(
                    CalendarEventClassSection.event_id == CalendarEvent.id,
                    CalendarEventClassSection.class_section_id == class_section_id,
                ),
            )
        )
    return or_(*clauses)


def events_stmt(
    visibility: Any, start: date | None, end: date | None, search: str | None
) -> Select[Any]:
    stmt = select(CalendarEvent).where(CalendarEvent.deleted_at.is_(None), visibility)
    stmt = stmt.where(*overlaps(CalendarEvent.start_date, CalendarEvent.end_date, start, end))
    if search:
        stmt = stmt.where(
            or_(ilike(CalendarEvent.title, search), ilike(CalendarEvent.description, search))
        )
    return stmt


async def event_roles(db: AsyncSession, event_ids: Iterable[int]) -> dict[int, list[int]]:
    wanted = set(event_ids)
    result: dict[int, list[int]] = defaultdict(list)
    if not wanted:
        return result
    stmt = select(CalendarEventRole).where(CalendarEventRole.event_id.in_(wanted))
    for link in (await db.execute(stmt)).scalars():
        result[link.event_id].append(link.role_id)
    return result


async def event_class_sections(db: AsyncSession, event_ids: Iterable[int]) -> dict[int, list[int]]:
    wanted = set(event_ids)
    result: dict[int, list[int]] = defaultdict(list)
    if not wanted:
        return result
    stmt = select(CalendarEventClassSection).where(CalendarEventClassSection.event_id.in_(wanted))
    for link in (await db.execute(stmt)).scalars():
        result[link.event_id].append(link.class_section_id)
    return result
