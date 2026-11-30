"""Hostel masters: hostels, room types, rooms, the warden picker and the hostel fee schedule."""

from __future__ import annotations

from datetime import date
from typing import Any

from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import audit
from app.core.deps import CurrentUser
from app.core.errors import Conflict, NotFound, ValidationFailed
from app.core.pagination import Page, PageParams, apply_sort, like_pattern, paginate
from app.modules.academic_years.models import AcademicYear
from app.modules.core_staff.models import Staff
from app.modules.dashboard.service import school_today
from app.modules.fees import calc as fee_calc
from app.modules.hostel import repository as repo
from app.modules.hostel.models import (
    Hostel,
    HostelAllocation,
    HostelFeePeriod,
    HostelKind,
    HostelRoom,
    HostelRoomType,
)
from app.modules.hostel.schemas import (
    HostelCreate,
    HostelFeePeriodInput,
    HostelFeePeriodRead,
    HostelFeeScheduleRead,
    HostelFeeScheduleUpdate,
    HostelRead,
    HostelRoomCreate,
    HostelRoomRead,
    HostelRoomTypeCreate,
    HostelRoomTypeRead,
    HostelRoomTypeUpdate,
    HostelRoomUpdate,
    HostelStaffOption,
    HostelUpdate,
)
from app.modules.transport.common import clamp, periods_from_starts

HOSTEL_FIELDS = (
    "name", "kind", "address", "intake", "warden_staff_id", "phone", "description", "is_active",
)  # fmt: skip
TYPE_FIELDS = ("name", "description")
ROOM_FIELDS = (
    "hostel_id", "room_type_id", "room_no", "floor", "beds", "cost_per_bed", "description",
    "is_active",
)  # fmt: skip


async def reference_day(db: AsyncSession, year: AcademicYear) -> date:
    """Today, moved into the academic year (for "occupied today" counts and defaults)."""
    return clamp(await school_today(db), year.start_date, year.end_date)


def _not_null(changes: dict[str, Any], *keys: str) -> None:
    for key in keys:
        if key in changes and changes[key] is None:
            raise ValidationFailed(f"{key} cannot be null", details={key: "required"})


# --- Hostels -----------------------------------------------------------------------------------

HOSTEL_SORT = {"name": Hostel.name, "kind": Hostel.kind, "created_at": Hostel.created_at}


async def _hostel_or_404(db: AsyncSession, hostel_id: int) -> Hostel:
    obj = await repo.get_hostel(db, hostel_id)
    if obj is None:
        raise NotFound("Hostel not found")
    return obj


async def _hostel_reads(
    db: AsyncSession, rows: list[Hostel], year: AcademicYear
) -> list[HostelRead]:
    ids = [r.id for r in rows]
    stats = await repo.room_stats_by_hostel(db, ids)
    occupied = await repo.occupied_by_hostel(db, year.id, await reference_day(db, year), ids)
    wardens = {
        s.id: s.full_name
        for s in (
            await db.execute(
                select(Staff).where(
                    Staff.id.in_({r.warden_staff_id for r in rows if r.warden_staff_id})
                )
            )
        ).scalars()
    }
    result = []
    for row in rows:
        read = HostelRead.model_validate(row)
        read.room_count, read.beds = stats.get(row.id, (0, 0))
        read.occupied = occupied.get(row.id, 0)
        read.warden_name = wardens.get(row.warden_staff_id) if row.warden_staff_id else None
        result.append(read)
    return result


async def list_hostels(
    db: AsyncSession,
    params: PageParams,
    year: AcademicYear,
    is_active: bool | None,
    kind: HostelKind | None,
) -> Page[HostelRead]:
    stmt = apply_sort(
        repo.list_hostels_stmt(params.search, is_active, kind),
        params.sort,
        HOSTEL_SORT,
        [Hostel.name, Hostel.id],
    )
    rows, total = await paginate(db, stmt, params)
    return Page[HostelRead](
        items=await _hostel_reads(db, rows, year), total=total, page=params.page, size=params.size
    )


async def get_hostel(db: AsyncSession, hostel_id: int, year: AcademicYear) -> HostelRead:
    return (await _hostel_reads(db, [await _hostel_or_404(db, hostel_id)], year))[0]


async def _check_warden(db: AsyncSession, staff_id: int | None) -> None:
    if staff_id is None:
        return
    staff = await db.get(Staff, staff_id)
    if staff is None or staff.deleted_at is not None:
        raise ValidationFailed("Unknown staff member", details={"warden_staff_id": staff_id})


async def create_hostel(
    db: AsyncSession, actor: CurrentUser, data: HostelCreate, year: AcademicYear
) -> HostelRead:
    if await repo.hostel_name_taken(db, data.name):
        raise Conflict("A hostel with this name already exists", code="duplicate_name")
    await _check_warden(db, data.warden_staff_id)
    obj = Hostel(**data.model_dump())
    db.add(obj)
    await db.flush()
    await audit.record(db, actor, "create", "hostel", obj.id, audit.snapshot(obj, HOSTEL_FIELDS))
    await db.commit()
    return await get_hostel(db, obj.id, year)


async def update_hostel(
    db: AsyncSession, actor: CurrentUser, hostel_id: int, data: HostelUpdate, year: AcademicYear
) -> HostelRead:
    obj = await _hostel_or_404(db, hostel_id)
    changes = data.model_dump(exclude_unset=True)
    _not_null(changes, "name", "kind", "is_active")
    if "name" in changes and await repo.hostel_name_taken(db, changes["name"], obj.id):
        raise Conflict("A hostel with this name already exists", code="duplicate_name")
    if "warden_staff_id" in changes:
        await _check_warden(db, changes["warden_staff_id"])
    before = audit.snapshot(obj, HOSTEL_FIELDS)
    for key, value in changes.items():
        setattr(obj, key, value)
    await audit.record(
        db,
        actor,
        "update",
        "hostel",
        obj.id,
        audit.diff(before, audit.snapshot(obj, HOSTEL_FIELDS)),
    )
    await db.commit()
    return await get_hostel(db, obj.id, year)


async def delete_hostel(db: AsyncSession, actor: CurrentUser, hostel_id: int) -> None:
    obj = await _hostel_or_404(db, hostel_id)
    if await repo.hostel_has_rooms(db, obj.id):
        raise Conflict("This hostel has rooms; delete them first or deactivate it", code="in_use")
    obj.soft_delete()
    await audit.record(db, actor, "delete", "hostel", obj.id, {"name": obj.name})
    await db.commit()


async def warden_options(
    db: AsyncSession, params: PageParams, include_inactive: bool
) -> Page[HostelStaffOption]:
    stmt = select(Staff).where(Staff.deleted_at.is_(None))
    if not include_inactive:
        stmt = stmt.where(Staff.is_active.is_(True))
    if params.search:
        pattern = like_pattern(params.search)
        stmt = stmt.where(
            or_(
                Staff.first_name.ilike(pattern, escape="\\"),
                Staff.last_name.ilike(pattern, escape="\\"),
                Staff.employee_id.ilike(pattern, escape="\\"),
            )
        )
    stmt = stmt.order_by(Staff.first_name, Staff.last_name, Staff.id)
    rows, total = await paginate(db, stmt, params)
    return Page[HostelStaffOption](
        items=[
            HostelStaffOption(
                id=s.id, employee_id=s.employee_id, full_name=s.full_name, is_active=s.is_active
            )
            for s in rows
        ],
        total=total,
        page=params.page,
        size=params.size,
    )


# --- Room types --------------------------------------------------------------------------------

TYPE_SORT = {"name": HostelRoomType.name, "created_at": HostelRoomType.created_at}


async def _type_or_404(db: AsyncSession, type_id: int) -> HostelRoomType:
    obj = await repo.get_type(db, type_id)
    if obj is None:
        raise NotFound("Room type not found")
    return obj


async def _type_reads(db: AsyncSession, rows: list[HostelRoomType]) -> list[HostelRoomTypeRead]:
    counts = await repo.room_counts_by_type(db, [r.id for r in rows])
    result = []
    for row in rows:
        read = HostelRoomTypeRead.model_validate(row)
        read.room_count = counts.get(row.id, 0)
        result.append(read)
    return result


async def list_types(db: AsyncSession, params: PageParams) -> Page[HostelRoomTypeRead]:
    stmt = apply_sort(
        repo.list_types_stmt(params.search),
        params.sort,
        TYPE_SORT,
        [HostelRoomType.name, HostelRoomType.id],
    )
    rows, total = await paginate(db, stmt, params)
    return Page[HostelRoomTypeRead](
        items=await _type_reads(db, rows), total=total, page=params.page, size=params.size
    )


async def get_type(db: AsyncSession, type_id: int) -> HostelRoomTypeRead:
    return (await _type_reads(db, [await _type_or_404(db, type_id)]))[0]


async def create_type(
    db: AsyncSession, actor: CurrentUser, data: HostelRoomTypeCreate
) -> HostelRoomTypeRead:
    if await repo.type_name_taken(db, data.name):
        raise Conflict("A room type with this name already exists", code="duplicate_name")
    obj = HostelRoomType(**data.model_dump())
    db.add(obj)
    await db.flush()
    await audit.record(
        db, actor, "create", "hostel_room_type", obj.id, audit.snapshot(obj, TYPE_FIELDS)
    )
    await db.commit()
    return await get_type(db, obj.id)


async def update_type(
    db: AsyncSession, actor: CurrentUser, type_id: int, data: HostelRoomTypeUpdate
) -> HostelRoomTypeRead:
    obj = await _type_or_404(db, type_id)
    changes = data.model_dump(exclude_unset=True)
    _not_null(changes, "name")
    if "name" in changes and await repo.type_name_taken(db, changes["name"], obj.id):
        raise Conflict("A room type with this name already exists", code="duplicate_name")
    before = audit.snapshot(obj, TYPE_FIELDS)
    for key, value in changes.items():
        setattr(obj, key, value)
    await audit.record(
        db,
        actor,
        "update",
        "hostel_room_type",
        obj.id,
        audit.diff(before, audit.snapshot(obj, TYPE_FIELDS)),
    )
    await db.commit()
    return await get_type(db, obj.id)


async def delete_type(db: AsyncSession, actor: CurrentUser, type_id: int) -> None:
    obj = await _type_or_404(db, type_id)
    if await repo.type_in_use(db, obj.id):
        raise Conflict("Rooms use this room type", code="in_use")
    obj.soft_delete()
    await audit.record(db, actor, "delete", "hostel_room_type", obj.id, {"name": obj.name})
    await db.commit()


# --- Rooms -------------------------------------------------------------------------------------

ROOM_SORT = {
    "room_no": HostelRoom.room_no,
    "floor": HostelRoom.floor,
    "beds": HostelRoom.beds,
    "cost_per_bed": HostelRoom.cost_per_bed,
    "hostel": Hostel.name,
    "created_at": HostelRoom.created_at,
}


def _room_read(
    room: HostelRoom, hostel: Hostel, room_type: HostelRoomType, occupied: int
) -> HostelRoomRead:
    return HostelRoomRead(
        id=room.id,
        hostel_id=hostel.id,
        hostel_name=hostel.name,
        hostel_kind=hostel.kind,
        room_type_id=room_type.id,
        room_type_name=room_type.name,
        room_no=room.room_no,
        floor=room.floor,
        beds=room.beds,
        cost_per_bed=room.cost_per_bed,
        description=room.description,
        is_active=room.is_active,
        occupied=occupied,
        available=max(room.beds - occupied, 0),
        created_at=room.created_at,
    )


async def list_rooms(
    db: AsyncSession,
    params: PageParams,
    year: AcademicYear,
    *,
    hostel_id: int | None,
    room_type_id: int | None,
    is_active: bool | None,
    available_only: bool,
) -> Page[HostelRoomRead]:
    stmt = repo.list_rooms_stmt(params.search, hostel_id, room_type_id, is_active)
    day = await reference_day(db, year)
    if available_only:
        taken = (
            select(func.count())
            .where(
                HostelAllocation.room_id == HostelRoom.id,
                HostelAllocation.academic_year_id == year.id,
                repo.overlapping_from(day),
            )
            .scalar_subquery()
        )
        stmt = stmt.where(taken < HostelRoom.beds, HostelRoom.is_active.is_(True))
    stmt = apply_sort(
        stmt, params.sort, ROOM_SORT, [Hostel.name, HostelRoom.room_no, HostelRoom.id]
    )
    rows, total = await paginate(db, stmt, params, scalars=False)
    occupied = await repo.occupied_by_room(db, year.id, day, [r[0].id for r in rows])
    return Page[HostelRoomRead](
        items=[_room_read(room, h, t, occupied.get(room.id, 0)) for room, h, t in rows],
        total=total,
        page=params.page,
        size=params.size,
    )


async def _room_or_404(db: AsyncSession, room_id: int) -> HostelRoom:
    obj = await repo.get_room(db, room_id)
    if obj is None:
        raise NotFound("Room not found")
    return obj


async def get_room(db: AsyncSession, room_id: int, year: AcademicYear) -> HostelRoomRead:
    room = await _room_or_404(db, room_id)
    hostel = await db.get(Hostel, room.hostel_id)
    room_type = await db.get(HostelRoomType, room.room_type_id)
    if hostel is None or room_type is None:  # pragma: no cover - RESTRICT FKs
        raise NotFound("Room not found")
    day = await reference_day(db, year)
    occupied = await repo.occupied_by_room(db, year.id, day, [room.id])
    return _room_read(room, hostel, room_type, occupied.get(room.id, 0))


async def _check_room_refs(db: AsyncSession, hostel_id: int, room_type_id: int) -> None:
    if await repo.get_hostel(db, hostel_id) is None:
        raise ValidationFailed("Unknown hostel", details={"hostel_id": hostel_id})
    if await repo.get_type(db, room_type_id) is None:
        raise ValidationFailed("Unknown room type", details={"room_type_id": room_type_id})


async def create_room(
    db: AsyncSession, actor: CurrentUser, data: HostelRoomCreate, year: AcademicYear
) -> HostelRoomRead:
    await _check_room_refs(db, data.hostel_id, data.room_type_id)
    if await repo.room_no_taken(db, data.hostel_id, data.room_no):
        raise Conflict("This hostel already has a room with this number", code="duplicate_room_no")
    obj = HostelRoom(**data.model_dump())
    db.add(obj)
    await db.flush()
    await audit.record(db, actor, "create", "hostel_room", obj.id, audit.snapshot(obj, ROOM_FIELDS))
    await db.commit()
    return await get_room(db, obj.id, year)


async def update_room(
    db: AsyncSession, actor: CurrentUser, room_id: int, data: HostelRoomUpdate, year: AcademicYear
) -> HostelRoomRead:
    obj = await _room_or_404(db, room_id)
    changes = data.model_dump(exclude_unset=True)
    _not_null(changes, "hostel_id", "room_type_id", "room_no", "beds", "cost_per_bed", "is_active")
    hostel_id = changes.get("hostel_id", obj.hostel_id)
    await _check_room_refs(db, hostel_id, changes.get("room_type_id", obj.room_type_id))
    if hostel_id != obj.hostel_id and await repo.room_has_allocations(db, obj.id):
        raise Conflict(
            "Students have been allocated to this room; it cannot move to another hostel",
            code="room_in_use",
        )
    room_no = changes.get("room_no", obj.room_no)
    if ("room_no" in changes or "hostel_id" in changes) and await repo.room_no_taken(
        db, hostel_id, room_no, obj.id
    ):
        raise Conflict("This hostel already has a room with this number", code="duplicate_room_no")
    if "beds" in changes and changes["beds"] < obj.beds:
        load = await repo.max_room_load(db, obj.id, await reference_day(db, year))
        if changes["beds"] < load:
            raise Conflict(
                f"{load} students are allocated to this room; it cannot have fewer beds",
                code="beds_below_allocated",
                details={"allocated": load},
            )
    before = audit.snapshot(obj, ROOM_FIELDS)
    for key, value in changes.items():
        setattr(obj, key, value)
    await audit.record(
        db,
        actor,
        "update",
        "hostel_room",
        obj.id,
        audit.diff(before, audit.snapshot(obj, ROOM_FIELDS)),
    )
    await db.commit()
    return await get_room(db, obj.id, year)


async def delete_room(db: AsyncSession, actor: CurrentUser, room_id: int) -> None:
    obj = await _room_or_404(db, room_id)
    if await repo.room_has_allocations(db, obj.id):
        raise Conflict(
            "Students have been allocated to this room (history is kept); deactivate it instead",
            code="in_use",
        )
    obj.soft_delete()
    await audit.record(db, actor, "delete", "hostel_room", obj.id, {"room_no": obj.room_no})
    await db.commit()


# --- Fee schedule ------------------------------------------------------------------------------


async def fee_schedule(db: AsyncSession, year: AcademicYear) -> HostelFeeScheduleRead:
    periods = await repo.fee_periods(db, year.id)
    billed = await repo.billed_counts_by_period(db, year.id)
    spans = {
        p.start: p.end for p in periods_from_starts([x.start_date for x in periods], year.end_date)
    }
    return HostelFeeScheduleRead(
        academic_year_id=year.id,
        academic_year_name=year.name,
        year_start=year.start_date,
        year_end=year.end_date,
        periods=[
            HostelFeePeriodRead(
                id=p.id,
                label=p.label,
                start_date=p.start_date,
                end_date=spans[p.start_date],
                due_date=p.due_date,
                fine_rule=fee_calc.parse_rule(p.fine_rule),
                billed_lines=billed.get(p.start_date, 0),
            )
            for p in periods
        ],
    )


async def replace_schedule(
    db: AsyncSession, actor: CurrentUser, data: HostelFeeScheduleUpdate, year: AcademicYear
) -> HostelFeeScheduleRead:
    """Replace the billing periods. Lines already generated are snapshots: run "Generate" to
    apply the new schedule to unpaid lines."""
    wanted: dict[date, HostelFeePeriodInput] = {}
    for item in data.periods:
        if not year.start_date <= item.start_date <= year.end_date:
            raise ValidationFailed(
                "Periods must start within the academic year",
                code="period_outside_year",
                details={"start_date": item.start_date.isoformat()},
            )
        if item.start_date in wanted:
            raise ValidationFailed(
                "Two periods start on the same day",
                code="duplicate_period",
                details={"start_date": item.start_date.isoformat()},
            )
        wanted[item.start_date] = item
    existing = {p.start_date: p for p in await repo.fee_periods(db, year.id)}
    before = [
        {"label": p.label, "start_date": d.isoformat(), "due_date": p.due_date.isoformat()}
        for d, p in sorted(existing.items())
    ]
    for start, row in existing.items():
        if start not in wanted:
            await db.delete(row)
    for start, item in sorted(wanted.items()):
        rule = fee_calc.dump_rule(item.fine_rule)
        row = existing.get(start)
        if row is None:
            db.add(
                HostelFeePeriod(
                    academic_year_id=year.id,
                    label=item.label,
                    start_date=start,
                    due_date=item.due_date,
                    fine_rule=rule,
                )
            )
        else:
            row.label = item.label
            row.due_date = item.due_date
            row.fine_rule = rule
    await db.flush()
    after = [
        {"label": i.label, "start_date": d.isoformat(), "due_date": i.due_date.isoformat()}
        for d, i in sorted(wanted.items())
    ]
    await audit.record(
        db,
        actor,
        "update_schedule",
        "hostel_fee_schedule",
        year.id,
        {"periods": {"from": before, "to": after}},
    )
    await db.commit()
    return await fee_schedule(db, year)
