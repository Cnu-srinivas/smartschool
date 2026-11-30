"""Transport: vehicles, routes with ordered stops, fee master, ~25 assignments, fee lines."""

from __future__ import annotations

from datetime import date, time, timedelta
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.fees.schemas import NoFine, PerDayFine
from app.modules.transport import assignments as assign_svc
from app.modules.transport import service as svc
from app.modules.transport.common import month_start
from app.modules.transport.models import TransportFeeLine
from app.modules.transport.schemas import (
    TransportAssignmentChange,
    TransportAssignmentCreate,
    TransportFeeMonthInput,
    TransportFeeScheduleUpdate,
    TransportGenerateRequest,
    TransportPickupPointCreate,
    TransportPointFeeInput,
    TransportPointFeesUpdate,
    TransportRouteCreate,
    TransportRouteStopCreate,
    TransportRouteVehicleCreate,
    TransportVehicleCreate,
)
from app.seeds.demo.context import DemoContext
from app.seeds.demo.extended._common import admin_actor, current_year, pdf_bytes, storage, upload
from app.seeds.demo.extended._people import pupil_of, pupils

VEHICLES = [
    # vehicle_no, model, year, capacity, driver, phone
    ("DL-01-PA-1101", "Tata Starbus 41", 2021, 40, "Ramesh Kumar", "+91 98100 11001"),
    ("DL-01-PA-1102", "Ashok Leyland Sunshine", 2018, 35, "Suresh Yadav", "+91 98100 11002"),
    ("DL-01-PA-1103", "Eicher Skyline 30", 2022, 30, "Mahesh Singh", "+91 98100 11003"),
    ("DL-01-VN-2201", "Force Traveller (van)", 2020, 5, "Anil Verma", "+91 98100 11004"),
]

# route -> [(point name, address, lat, lng, pickup, drop, km, monthly fee)]
ROUTES: dict[str, list[tuple[str, str, str, str, time, time, str, str]]] = {
    "Route 1 - North Loop": [
        (
            "Model Town Gate 2",
            "Model Town, Block A",
            "28.7158",
            "77.1910",
            time(7, 0),
            time(14, 50),
            "9.5",
            "1400",
        ),
        (
            "Azadpur Metro",
            "Azadpur, near metro exit 3",
            "28.7076",
            "77.1806",
            time(7, 12),
            time(14, 38),
            "7.2",
            "1300",
        ),
        (
            "Shalimar Bagh Market",
            "Shalimar Bagh, BJ Block",
            "28.7167",
            "77.1631",
            time(7, 25),
            time(14, 25),
            "5.0",
            "1200",
        ),
        (
            "Ashok Vihar Ph-1",
            "Ashok Vihar Phase 1",
            "28.6923",
            "77.1760",
            time(7, 40),
            time(14, 10),
            "2.1",
            "900",
        ),
    ],
    "Route 2 - East Express": [
        (
            "Laxmi Nagar Chowk",
            "Vikas Marg, Laxmi Nagar",
            "28.6304",
            "77.2772",
            time(6, 50),
            time(15, 0),
            "12.0",
            "1600",
        ),
        (
            "Preet Vihar",
            "Preet Vihar main road",
            "28.6413",
            "77.2950",
            time(7, 5),
            time(14, 45),
            "9.0",
            "1450",
        ),
        (
            "ITO Crossing",
            "ITO, near Vikas Minar",
            "28.6289",
            "77.2410",
            time(7, 25),
            time(14, 25),
            "4.5",
            "1100",
        ),
    ],
    "Route 3 - West Link": [
        (
            "Rajouri Garden",
            "Rajouri Garden, J Block",
            "28.6415",
            "77.1209",
            time(7, 5),
            time(14, 45),
            "8.0",
            "1350",
        ),
        (
            "Tilak Nagar",
            "Tilak Nagar Market",
            "28.6366",
            "77.0965",
            time(7, 18),
            time(14, 32),
            "6.0",
            "1250",
        ),
        (
            "Punjabi Bagh Club",
            "Punjabi Bagh West",
            "28.6683",
            "77.1255",
            time(7, 35),
            time(14, 15),
            "3.0",
            "1000",
        ),
    ],
}


async def seed_transport(db: AsyncSession, ctx: DemoContext) -> dict[str, int]:
    actor = await admin_actor(db, ctx)
    year = await current_year(db, ctx)
    counts = dict.fromkeys(("vehicles", "routes", "pickup_points", "stops", "assignments"), 0)

    vehicles = []
    for i, (no, model, built, cap, driver, phone) in enumerate(VEHICLES):
        note = None
        if i == 1:
            note = "Insurance expired - renewal pending with the accounts office."
        if cap == 5:
            note = "Small van for the West Link; always full - waiting list kept by the office."
        vehicles.append(
            await svc.create_vehicle(
                db,
                actor,
                TransportVehicleCreate(
                    vehicle_no=no,
                    model=model,
                    manufacture_year=built,
                    registration_no=no.replace("-", ""),
                    chassis_no=f"MAT{448_000 + i * 731}",
                    capacity=cap,
                    driver_name=driver,
                    driver_licence=f"DL-0420{110_000 + i * 17}",
                    driver_phone=phone,
                    note=note,
                ),
                year,
            )
        )
    counts["vehicles"] = len(vehicles)

    # Documents: a valid fitness certificate on bus 1, an EXPIRED insurance on bus 2.
    store = storage(ctx)
    expired_on = ctx.today - timedelta(days=50)
    docs = [
        (
            0,
            "Fitness certificate (valid till "
            + (ctx.today + timedelta(days=300)).isoformat()
            + ")",
        ),
        (1, f"Insurance policy - EXPIRED {expired_on.isoformat()}"),
        (1, "Pollution under control certificate"),
    ]
    for idx, title in docs:
        await svc.add_document(
            db,
            store,
            actor,
            vehicles[idx].id,
            title,
            upload(
                f"{vehicles[idx].vehicle_no.lower()}-doc.pdf",
                pdf_bytes(title, [f"Vehicle {vehicles[idx].vehicle_no}", "Demo document"]),
                "application/pdf",
            ),
        )
    counts["vehicle_documents"] = len(docs)

    # Routes, pickup points and ordered stops.
    routes: dict[str, int] = {}
    points: dict[str, int] = {}
    fees: dict[int, Decimal] = {}
    for title, stops in ROUTES.items():
        route = await svc.create_route(
            db, actor, TransportRouteCreate(title=title, description=f"{len(stops)} stops"), year
        )
        routes[title] = route.id
        for name, address, lat, lng, pick, drop, km, fee in stops:
            point = await svc.create_point(
                db,
                actor,
                TransportPickupPointCreate(
                    name=name, address=address, latitude=Decimal(lat), longitude=Decimal(lng)
                ),
            )
            points[name] = point.id
            fees[point.id] = Decimal(fee)
            await svc.add_stop(
                db,
                actor,
                route.id,
                TransportRouteStopCreate(
                    pickup_point_id=point.id,
                    pickup_time=pick,
                    drop_time=drop,
                    distance_km=Decimal(km),
                ),
                year,
            )
            counts["stops"] += 1
    counts["routes"] = len(routes)
    counts["pickup_points"] = len(points)

    r1, r2, r3 = routes.values()
    links = [(r1, vehicles[0].id), (r2, vehicles[1].id), (r3, vehicles[2].id), (r3, vehicles[3].id)]
    for route_id, vehicle_id in links:
        await svc.add_route_vehicle(
            db, actor, TransportRouteVehicleCreate(route_id=route_id, vehicle_id=vehicle_id), year
        )
    counts["route_vehicles"] = len(links)

    # Fee master: every month of the year, due on the 10th, Rs 10/day late fine capped at 200.
    master = await svc.fee_master(db, year)
    months = [
        TransportFeeMonthInput(
            month=m,
            due_date=m.replace(day=10),
            fine_rule=PerDayFine(kind="per_day", amount=Decimal("10"), cap=Decimal("200"))
            if i % 3 == 0
            else NoFine(),
        )
        for i, m in enumerate(master.available_months)
    ]
    await svc.replace_schedule(db, actor, TransportFeeScheduleUpdate(months=months), year)
    await svc.replace_point_fees(
        db,
        actor,
        TransportPointFeesUpdate(
            fees=[TransportPointFeeInput(pickup_point_id=p, amount=a) for p, a in fees.items()]
        ),
        year,
    )
    counts["fee_months"] = len(months)

    # Assignments: ~25 students. The transport student from core goes on Route 1, Model Town.
    rows = await pupils(db, ctx)
    transport_sid = ctx.refs.get("student.transport")
    chosen = []
    special = pupil_of(rows, transport_sid) if transport_sid else None
    if special is not None:
        chosen.append(special)
    pool = [p for p in rows if special is None or p.student_id != special.student_id]
    chosen += ctx.rng.sample(pool, min(24, len(pool)))

    start = max(year.start_date, min(ctx.today, year.end_date) - timedelta(days=150))
    start = max(year.start_date, month_start(start))
    plan: list[tuple[int, str, int]] = []  # (route, point name, vehicle)
    r1_points = [s[0] for s in ROUTES["Route 1 - North Loop"]]
    r2_points = [s[0] for s in ROUTES["Route 2 - East Express"]]
    r3_points = [s[0] for s in ROUTES["Route 3 - West Link"]]
    for i in range(10):
        plan.append((r1, r1_points[i % len(r1_points)], vehicles[0].id))
    for i in range(8):
        plan.append((r2, r2_points[i % len(r2_points)], vehicles[1].id))
    for i in range(2):
        plan.append((r3, r3_points[i % len(r3_points)], vehicles[2].id))
    for i in range(5):  # the van: exactly at capacity
        plan.append((r3, r3_points[i % len(r3_points)], vehicles[3].id))

    created = []
    for pupil, (route_id, point_name, vehicle_id) in zip(chosen, plan, strict=False):
        result = await assign_svc.create_assignment(
            db,
            actor,
            TransportAssignmentCreate(
                student_id=pupil.student_id,
                route_id=route_id,
                pickup_point_id=points[point_name],
                vehicle_id=vehicle_id,
                start_date=start,
            ),
            year,
        )
        created.append((pupil, result.assignment))
    counts["assignments"] = len(created)

    # Mid-year pickup-point change (history): the second Route-1 student moves stops.
    if len(created) > 1:
        pupil, row = created[1]
        effective = _mid(ctx, start, year.end_date)
        new_point = r1_points[-1] if row.pickup_point_name != r1_points[-1] else r1_points[0]
        await assign_svc.change_assignment(
            db,
            actor,
            row.id,
            TransportAssignmentChange(
                route_id=r1,
                pickup_point_id=points[new_point],
                vehicle_id=vehicles[0].id,
                effective_date=effective,
                note="Family moved house - new pickup point",
            ),
        )
        ctx.refs["transport.changed_student"] = pupil.student_id
        counts["assignment_changes"] = 1

    sync = await assign_svc.generate_fees(db, actor, TransportGenerateRequest(), year)
    counts["fee_lines"] = int(
        await db.scalar(select(func.count()).select_from(TransportFeeLine)) or 0
    )
    counts["generate_created"] = sync.created
    ctx.refs["transport.full_vehicle_id"] = vehicles[3].id
    ctx.refs["transport.expired_doc_vehicle_id"] = vehicles[1].id
    ctx.refs["transport.route_ids"] = list(routes.values())
    await db.commit()
    return counts


def _mid(ctx: DemoContext, start: date, end: date) -> date:
    """A first-of-month change date after the start and not after today."""
    target = month_start(min(ctx.today, end))
    if target <= start:
        target = start + timedelta(days=15)
    return target
