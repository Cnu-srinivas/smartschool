"""Hostel: boys' and girls' hostels, room types, rooms, ~15 allocations, fee terms + lines."""

from __future__ import annotations

from datetime import date, timedelta
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.fees.schemas import FixedFine, NoFine
from app.modules.hostel import allocations as alloc_svc
from app.modules.hostel import service as svc
from app.modules.hostel.models import HostelFeeLine, HostelKind
from app.modules.hostel.schemas import (
    HostelAllocationCreate,
    HostelAllocationVacate,
    HostelCreate,
    HostelFeePeriodInput,
    HostelFeeScheduleUpdate,
    HostelGenerateRequest,
    HostelRoomCreate,
    HostelRoomTypeCreate,
)
from app.seeds.demo.context import DemoContext
from app.seeds.demo.extended._common import admin_actor, current_year
from app.seeds.demo.extended._people import Pupil, all_staff, pupil_of, pupils

ROOM_TYPES = [
    ("Single (attached bath)", "One bed, study table, attached bathroom"),
    ("Twin sharing", "Two beds, shared wardrobe"),
    ("Dormitory", "Four to six beds, common bathroom"),
]

# hostel kind -> [(room_no, floor, type index, beds, cost per bed per term)]
ROOMS = {
    HostelKind.BOYS: [
        ("B-101", "Ground", 1, 2, "18000"),  # filled to capacity below
        ("B-102", "Ground", 2, 6, "12000"),
        ("B-201", "First", 0, 1, "26000"),
        ("B-202", "First", 2, 4, "12000"),
    ],
    HostelKind.GIRLS: [
        ("G-101", "Ground", 1, 2, "18000"),
        ("G-102", "Ground", 2, 6, "12000"),
        ("G-201", "First", 0, 1, "26000"),
    ],
}


async def seed_hostel(db: AsyncSession, ctx: DemoContext) -> dict[str, int]:
    actor = await admin_actor(db, ctx)
    year = await current_year(db, ctx)
    staff = await all_staff(db, ctx)
    wardens = {
        HostelKind.BOYS: next((s for s in staff if s.gender and s.gender.value == "male"), None),
        HostelKind.GIRLS: next((s for s in staff if s.gender and s.gender.value == "female"), None),
    }
    hostels = {}
    for kind, name in (
        (HostelKind.BOYS, "Tagore House (Boys)"),
        (HostelKind.GIRLS, "Sarojini House (Girls)"),
    ):
        warden = wardens[kind]
        hostels[kind] = await svc.create_hostel(
            db,
            actor,
            HostelCreate(
                name=name,
                kind=kind,
                address="School campus, north wing"
                if kind is HostelKind.BOYS
                else "School campus, south wing",
                intake=40 if kind is HostelKind.BOYS else 30,
                warden_staff_id=warden.id if warden else None,
                phone="+91 11 4050 6070" if kind is HostelKind.BOYS else "+91 11 4050 6080",
                description="Weekly boarding; mess included.",
            ),
            year,
        )
    types = [
        await svc.create_type(db, actor, HostelRoomTypeCreate(name=n, description=d))
        for n, d in ROOM_TYPES
    ]
    rooms: dict[HostelKind, list[tuple[int, int]]] = {}  # kind -> [(room id, beds)]
    room_count = 0
    for kind, specs in ROOMS.items():
        for room_no, floor, type_idx, beds, cost in specs:
            room = await svc.create_room(
                db,
                actor,
                HostelRoomCreate(
                    hostel_id=hostels[kind].id,
                    room_type_id=types[type_idx].id,
                    room_no=room_no,
                    floor=floor,
                    beds=beds,
                    cost_per_bed=Decimal(cost),
                ),
                year,
            )
            rooms.setdefault(kind, []).append((room.id, beds))
            room_count += 1

    # Fee schedule: three terms, due two weeks after the start, Rs 500 late fine on term 2/3.
    terms = _terms(year.start_date, year.end_date)
    await svc.replace_schedule(
        db,
        actor,
        HostelFeeScheduleUpdate(
            periods=[
                HostelFeePeriodInput(
                    label=label,
                    start_date=start,
                    due_date=start + timedelta(days=14),
                    fine_rule=FixedFine(kind="fixed", amount=Decimal("500")) if i else NoFine(),
                )
                for i, (label, start) in enumerate(terms)
            ]
        ),
        year,
    )

    # Allocations: the transport student first, then boarders by gender.
    rows = await pupils(db, ctx)
    special = pupil_of(rows, ctx.refs.get("student.transport") or 0)
    boys = [
        p
        for p in rows
        if p.gender == "male" and (special is None or p.student_id != special.student_id)
    ]
    girls = [
        p
        for p in rows
        if p.gender == "female" and (special is None or p.student_id != special.student_id)
    ]
    ctx.rng.shuffle(boys)
    ctx.rng.shuffle(girls)
    start = max(year.start_date, min(ctx.today, year.end_date) - timedelta(days=150))
    plan: list[tuple[Pupil, int, str]] = []
    if special is not None:
        kind = HostelKind.GIRLS if special.gender == "female" else HostelKind.BOYS
        plan.append((special, rooms[kind][1][0], "Bed 1"))
    # B-101 (2 beds) completely full; others partly.
    boy_rooms = (
        [rooms[HostelKind.BOYS][0]] * 2
        + [rooms[HostelKind.BOYS][1]] * 3
        + [rooms[HostelKind.BOYS][2]]
        + [rooms[HostelKind.BOYS][3]] * 2
    )
    girl_rooms = [rooms[HostelKind.GIRLS][0]] + [rooms[HostelKind.GIRLS][1]] * 5
    bed_no: dict[int, int] = {}
    if special is not None:
        bed_no[plan[0][1]] = 1
    for pupil, (room_id, _beds) in zip(boys, boy_rooms, strict=False):
        bed_no[room_id] = bed_no.get(room_id, 0) + 1
        plan.append((pupil, room_id, f"Bed {bed_no[room_id]}"))
    for pupil, (room_id, _beds) in zip(girls, girl_rooms, strict=False):
        bed_no[room_id] = bed_no.get(room_id, 0) + 1
        plan.append((pupil, room_id, f"Bed {bed_no[room_id]}"))

    created = []
    for pupil, room_id, bed in plan[:15]:
        result = await alloc_svc.create_allocation(
            db,
            actor,
            HostelAllocationCreate(
                student_id=pupil.student_id, room_id=room_id, bed_label=bed, start_date=start
            ),
            year,
        )
        created.append(result.allocation)

    # One allocation vacated three weeks ago (history; the bed is free again).
    vacated = 0
    vacate_candidate = next(
        (a for a in reversed(created) if a.room_id == rooms[HostelKind.BOYS][3][0]), None
    )
    if vacate_candidate is not None:
        last_day = max(start, ctx.today - timedelta(days=21))
        await alloc_svc.vacate_allocation(
            db,
            actor,
            vacate_candidate.id,
            HostelAllocationVacate(vacate_date=last_day, note="Became a day scholar"),
        )
        vacated = 1

    sync = await alloc_svc.generate_fees(db, actor, HostelGenerateRequest(), year)
    lines = int(await db.scalar(select(func.count()).select_from(HostelFeeLine)) or 0)
    ctx.refs["hostel.full_room_id"] = rooms[HostelKind.BOYS][0][0]
    await db.commit()
    return {
        "hostels": len(hostels),
        "room_types": len(types),
        "rooms": room_count,
        "allocations": len(created),
        "vacated": vacated,
        "fee_periods": len(terms),
        "fee_lines": lines,
        "generate_created": sync.created,
    }


def _terms(start: date, end: date) -> list[tuple[str, date]]:
    span = (end - start).days
    return [
        ("Term 1", start),
        ("Term 2", start + timedelta(days=span // 3)),
        ("Term 3", start + timedelta(days=2 * span // 3)),
    ]
