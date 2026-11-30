"""Hostel queries (no business rules)."""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from datetime import date
from typing import Any

from sqlalchemy import ColumnElement, Select, and_, exists, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.pagination import like_pattern
from app.modules.hostel.models import (
    Hostel,
    HostelAllocation,
    HostelFeeLine,
    HostelFeePeriod,
    HostelKind,
    HostelRoom,
    HostelRoomType,
)


def active_on(day: date) -> ColumnElement[bool]:
    return and_(
        HostelAllocation.start_date <= day,
        or_(HostelAllocation.end_date.is_(None), HostelAllocation.end_date >= day),
    )


def overlapping_from(day: date) -> ColumnElement[bool]:
    """Allocations still running on or after ``day`` (open, or ending on/after it)."""
    return and_(
        or_(
            HostelAllocation.end_date.is_(None),
            HostelAllocation.end_date >= HostelAllocation.start_date,
        ),
        or_(HostelAllocation.end_date.is_(None), HostelAllocation.end_date >= day),
    )


def _same_name(column: Any, value: str) -> ColumnElement[bool]:
    return func.lower(column) == value.strip().lower()


async def names(db: AsyncSession, model: Any, column: Any, ids: Iterable[int]) -> dict[int, str]:
    wanted = sorted({i for i in ids if i is not None})
    if not wanted:
        return {}
    stmt = select(model.id, column).where(model.id.in_(wanted))
    return {int(k): str(v) for k, v in (await db.execute(stmt)).all()}


# --- Hostels -----------------------------------------------------------------------------------


def list_hostels_stmt(
    search: str | None, is_active: bool | None, kind: HostelKind | None
) -> Select[Any]:
    stmt = select(Hostel).where(Hostel.deleted_at.is_(None))
    if is_active is not None:
        stmt = stmt.where(Hostel.is_active.is_(is_active))
    if kind is not None:
        stmt = stmt.where(Hostel.kind == kind)
    if search:
        pattern = like_pattern(search)
        stmt = stmt.where(
            or_(Hostel.name.ilike(pattern, escape="\\"), Hostel.address.ilike(pattern, escape="\\"))
        )
    return stmt


async def get_hostel(db: AsyncSession, hostel_id: int) -> Hostel | None:
    obj = await db.get(Hostel, hostel_id)
    return obj if obj is not None and obj.deleted_at is None else None


async def hostel_name_taken(db: AsyncSession, name: str, exclude_id: int | None = None) -> bool:
    stmt = select(Hostel.id).where(_same_name(Hostel.name, name), Hostel.deleted_at.is_(None))
    if exclude_id is not None:
        stmt = stmt.where(Hostel.id != exclude_id)
    return (await db.execute(stmt.limit(1))).first() is not None


async def hostel_has_rooms(db: AsyncSession, hostel_id: int) -> bool:
    stmt = select(
        exists().where(HostelRoom.hostel_id == hostel_id, HostelRoom.deleted_at.is_(None))
    )
    return bool(await db.scalar(stmt))


async def room_stats_by_hostel(
    db: AsyncSession, hostel_ids: Sequence[int]
) -> dict[int, tuple[int, int]]:
    if not hostel_ids:
        return {}
    stmt = (
        select(HostelRoom.hostel_id, func.count(), func.coalesce(func.sum(HostelRoom.beds), 0))
        .where(HostelRoom.hostel_id.in_(hostel_ids), HostelRoom.deleted_at.is_(None))
        .group_by(HostelRoom.hostel_id)
    )
    return {h: (int(n), int(b)) for h, n, b in (await db.execute(stmt)).all()}


async def occupied_by_hostel(
    db: AsyncSession, year_id: int, day: date, hostel_ids: Sequence[int]
) -> dict[int, int]:
    if not hostel_ids:
        return {}
    stmt = (
        select(HostelRoom.hostel_id, func.count())
        .select_from(HostelAllocation)
        .join(HostelRoom, HostelRoom.id == HostelAllocation.room_id)
        .where(
            HostelAllocation.academic_year_id == year_id,
            HostelRoom.hostel_id.in_(hostel_ids),
            active_on(day),
        )
        .group_by(HostelRoom.hostel_id)
    )
    return {int(h): int(n) for h, n in (await db.execute(stmt)).all()}


# --- Room types --------------------------------------------------------------------------------


def list_types_stmt(search: str | None) -> Select[Any]:
    stmt = select(HostelRoomType).where(HostelRoomType.deleted_at.is_(None))
    if search:
        stmt = stmt.where(HostelRoomType.name.ilike(like_pattern(search), escape="\\"))
    return stmt


async def get_type(db: AsyncSession, type_id: int) -> HostelRoomType | None:
    obj = await db.get(HostelRoomType, type_id)
    return obj if obj is not None and obj.deleted_at is None else None


async def type_name_taken(db: AsyncSession, name: str, exclude_id: int | None = None) -> bool:
    stmt = select(HostelRoomType.id).where(
        _same_name(HostelRoomType.name, name), HostelRoomType.deleted_at.is_(None)
    )
    if exclude_id is not None:
        stmt = stmt.where(HostelRoomType.id != exclude_id)
    return (await db.execute(stmt.limit(1))).first() is not None


async def room_counts_by_type(db: AsyncSession, type_ids: Sequence[int]) -> dict[int, int]:
    if not type_ids:
        return {}
    stmt = (
        select(HostelRoom.room_type_id, func.count())
        .where(HostelRoom.room_type_id.in_(type_ids), HostelRoom.deleted_at.is_(None))
        .group_by(HostelRoom.room_type_id)
    )
    return {int(t): int(n) for t, n in (await db.execute(stmt)).all()}


async def type_in_use(db: AsyncSession, type_id: int) -> bool:
    return bool(await db.scalar(select(exists().where(HostelRoom.room_type_id == type_id))))


# --- Rooms -------------------------------------------------------------------------------------


def list_rooms_stmt(
    search: str | None,
    hostel_id: int | None,
    room_type_id: int | None,
    is_active: bool | None,
) -> Select[Any]:
    stmt = (
        select(HostelRoom, Hostel, HostelRoomType)
        .join(Hostel, Hostel.id == HostelRoom.hostel_id)
        .join(HostelRoomType, HostelRoomType.id == HostelRoom.room_type_id)
        .where(HostelRoom.deleted_at.is_(None), Hostel.deleted_at.is_(None))
    )
    if hostel_id is not None:
        stmt = stmt.where(HostelRoom.hostel_id == hostel_id)
    if room_type_id is not None:
        stmt = stmt.where(HostelRoom.room_type_id == room_type_id)
    if is_active is not None:
        stmt = stmt.where(HostelRoom.is_active.is_(is_active))
    if search:
        pattern = like_pattern(search)
        stmt = stmt.where(
            or_(
                HostelRoom.room_no.ilike(pattern, escape="\\"),
                HostelRoom.floor.ilike(pattern, escape="\\"),
                Hostel.name.ilike(pattern, escape="\\"),
            )
        )
    return stmt


async def get_room(db: AsyncSession, room_id: int) -> HostelRoom | None:
    obj = await db.get(HostelRoom, room_id)
    return obj if obj is not None and obj.deleted_at is None else None


async def room_no_taken(
    db: AsyncSession, hostel_id: int, room_no: str, exclude_id: int | None = None
) -> bool:
    stmt = select(HostelRoom.id).where(
        HostelRoom.hostel_id == hostel_id,
        _same_name(HostelRoom.room_no, room_no),
        HostelRoom.deleted_at.is_(None),
    )
    if exclude_id is not None:
        stmt = stmt.where(HostelRoom.id != exclude_id)
    return (await db.execute(stmt.limit(1))).first() is not None


async def room_has_allocations(db: AsyncSession, room_id: int) -> bool:
    return bool(await db.scalar(select(exists().where(HostelAllocation.room_id == room_id))))


async def occupied_by_room(
    db: AsyncSession, year_id: int, day: date, room_ids: Sequence[int]
) -> dict[int, int]:
    if not room_ids:
        return {}
    stmt = (
        select(HostelAllocation.room_id, func.count())
        .where(
            HostelAllocation.academic_year_id == year_id,
            HostelAllocation.room_id.in_(room_ids),
            active_on(day),
        )
        .group_by(HostelAllocation.room_id)
    )
    return {int(r): int(n) for r, n in (await db.execute(stmt)).all()}


async def room_load_from(
    db: AsyncSession, year_id: int, room_id: int, start: date, exclude_id: int | None
) -> int:
    stmt = select(func.count()).where(
        HostelAllocation.academic_year_id == year_id,
        HostelAllocation.room_id == room_id,
        overlapping_from(start),
    )
    if exclude_id is not None:
        stmt = stmt.where(HostelAllocation.id != exclude_id)
    return int(await db.scalar(stmt) or 0)


async def max_room_load(db: AsyncSession, room_id: int, day: date) -> int:
    stmt = (
        select(func.count())
        .where(HostelAllocation.room_id == room_id, overlapping_from(day))
        .group_by(HostelAllocation.academic_year_id)
    )
    return max((int(n) for n in (await db.execute(stmt)).scalars()), default=0)


async def room_has_current_allocations(db: AsyncSession, room_id: int, day: date) -> bool:
    stmt = select(exists().where(HostelAllocation.room_id == room_id, overlapping_from(day)))
    return bool(await db.scalar(stmt))


# --- Allocations -------------------------------------------------------------------------------


async def get_allocation(
    db: AsyncSession, allocation_id: int, *, lock: bool = False
) -> HostelAllocation | None:
    stmt = (
        select(HostelAllocation)
        .where(HostelAllocation.id == allocation_id)
        .execution_options(populate_existing=True)
    )
    if lock:
        stmt = stmt.with_for_update()
    return (await db.execute(stmt)).scalar_one_or_none()


async def enrollment_allocations(
    db: AsyncSession, enrollment_ids: Sequence[int]
) -> list[HostelAllocation]:
    if not enrollment_ids:
        return []
    stmt = (
        select(HostelAllocation)
        .where(HostelAllocation.enrollment_id.in_(enrollment_ids))
        .order_by(HostelAllocation.start_date, HostelAllocation.id)
        .execution_options(populate_existing=True)
    )
    return list((await db.execute(stmt)).scalars().all())


async def room_mates(db: AsyncSession, room_id: int, day: date, exclude_id: int) -> int:
    stmt = select(func.count()).where(
        HostelAllocation.room_id == room_id,
        HostelAllocation.id != exclude_id,
        active_on(day),
    )
    return int(await db.scalar(stmt) or 0)


# --- Fees --------------------------------------------------------------------------------------


async def fee_periods(db: AsyncSession, year_id: int) -> list[HostelFeePeriod]:
    stmt = (
        select(HostelFeePeriod)
        .where(HostelFeePeriod.academic_year_id == year_id)
        .order_by(HostelFeePeriod.start_date)
        .execution_options(populate_existing=True)
    )
    return list((await db.execute(stmt)).scalars().all())


async def billed_counts_by_period(db: AsyncSession, year_id: int) -> dict[date, int]:
    stmt = (
        select(HostelFeeLine.period_start, func.count())
        .where(HostelFeeLine.academic_year_id == year_id)
        .group_by(HostelFeeLine.period_start)
    )
    return {k: int(v) for k, v in (await db.execute(stmt)).all()}


async def fee_lines(db: AsyncSession, enrollment_ids: Sequence[int]) -> list[HostelFeeLine]:
    if not enrollment_ids:
        return []
    stmt = (
        select(HostelFeeLine)
        .where(HostelFeeLine.enrollment_id.in_(enrollment_ids))
        .order_by(HostelFeeLine.enrollment_id, HostelFeeLine.period_start)
        .execution_options(populate_existing=True)
    )
    return list((await db.execute(stmt)).scalars().all())
