"""Builders shared by the transport tests (all through the API, except core rows)."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from typing import Any

import httpx

from app.modules.academic_years.models import AcademicYear
from app.modules.core_academics.models import ClassSection
from app.modules.core_students.models import Enrollment, Student
from app.modules.transport.common import year_months
from tests.factories import Factory

API = "/api/v1"
T = f"{API}/transport"
YEAR_START = date(2030, 4, 1)
YEAR_END = date(2031, 3, 31)


def ok(response: httpx.Response, code: int = 200) -> Any:
    assert response.status_code == code, response.text
    return response.json() if response.content else None


def err(response: httpx.Response, code: int) -> str:
    assert response.status_code == code, response.text
    return str(response.json()["error"]["code"])


async def future_year(factory: Factory) -> AcademicYear:
    """A year that starts after today: "today" counts are clamped to its first day."""
    return await factory.academic_year(start_date=YEAR_START, end_date=YEAR_END)


def year_headers(headers: dict[str, str], year: AcademicYear) -> dict[str, str]:
    return {**headers, "X-Academic-Year": str(year.id)}


@dataclass
class World:
    headers: dict[str, str]
    year: AcademicYear
    cs: ClassSection
    route: dict[str, Any]
    points: list[dict[str, Any]]
    vehicle: dict[str, Any]
    students: list[Student] = field(default_factory=list)
    enrollments: list[Enrollment] = field(default_factory=list)

    @property
    def h(self) -> dict[str, str]:
        return year_headers(self.headers, self.year)


async def build(
    client: httpx.AsyncClient,
    factory: Factory,
    headers: dict[str, str],
    *,
    students: int = 2,
    capacity: int = 30,
    fees: tuple[str, ...] = ("500.00", "700.00"),
    months: int = 4,
    fine_rule: dict[str, Any] | None = None,
    year: AcademicYear | None = None,
) -> World:
    """A route with two stops (fees per stop), one vehicle on it, a schedule of the year's
    first ``months`` months (due on the 10th) and enrolled students (not yet assigned)."""
    year = year or await future_year(factory)
    h = year_headers(headers, year)
    route = ok(await client.post(f"{T}/routes", json={"title": f"Route {year.id}"}, headers=h), 201)
    points = []
    for index, name in enumerate(("North Gate", "Lake View")):
        point = ok(
            await client.post(
                f"{T}/pickup-points",
                json={"name": f"{name} {year.id}", "address": f"{index + 1} Main St"},
                headers=h,
            ),
            201,
        )
        ok(
            await client.post(
                f"{T}/routes/{route['id']}/stops",
                json={
                    "pickup_point_id": point["id"],
                    "pickup_time": f"07:{10 + index * 10}:00",
                    "drop_time": f"15:{10 + index * 10}:00",
                    "distance_km": f"{3 + index}.50",
                },
                headers=h,
            ),
            201,
        )
        points.append(point)
    vehicle = ok(
        await client.post(
            f"{T}/vehicles",
            json={
                "vehicle_no": f"BUS-{year.id}",
                "capacity": capacity,
                "driver_name": "Sam Driver",
                "driver_phone": "+15550001",
            },
            headers=h,
        ),
        201,
    )
    ok(
        await client.post(
            f"{T}/route-vehicles",
            json={"route_id": route["id"], "vehicle_id": vehicle["id"]},
            headers=h,
        ),
        201,
    )
    ok(
        await client.put(
            f"{T}/fee-master/pickup-point-fees",
            json={
                "fees": [
                    {"pickup_point_id": p["id"], "amount": amount}
                    for p, amount in zip(points, fees, strict=False)
                ]
            },
            headers=h,
        )
    )
    schedule = [
        {
            "month": m.isoformat(),
            "due_date": m.replace(day=10).isoformat(),
            "fine_rule": fine_rule or {"kind": "none"},
        }
        for m in year_months(year.start_date, year.end_date)[:months]
    ]
    ok(await client.put(f"{T}/fee-master/schedule", json={"months": schedule}, headers=h))
    cs = await factory.class_section()
    world = World(headers=headers, year=year, cs=cs, route=route, points=points, vehicle=vehicle)
    for _ in range(students):
        student = await factory.student()
        world.students.append(student)
        world.enrollments.append(await factory.enrollment(student, year=year, class_section=cs))
    return world


async def assign(
    client: httpx.AsyncClient,
    world: World,
    student: Student,
    *,
    point: int = 0,
    start: date = YEAR_START,
    vehicle: bool = True,
    expect: int = 201,
) -> dict[str, Any]:
    response = await client.post(
        f"{T}/assignments",
        json={
            "student_id": student.id,
            "route_id": world.route["id"],
            "pickup_point_id": world.points[point]["id"],
            "vehicle_id": world.vehicle["id"] if vehicle else None,
            "start_date": start.isoformat(),
        },
        headers=world.h,
    )
    assert response.status_code == expect, response.text
    return dict(response.json())


async def detail(client: httpx.AsyncClient, world: World, student: Student) -> dict[str, Any]:
    return dict(ok(await client.get(f"{T}/students/{student.id}", headers=world.h)))


async def pay(
    client: httpx.AsyncClient, headers: dict[str, str], student: Student, line_id: int, amount: str
) -> dict[str, Any]:
    return dict(
        ok(
            await client.post(
                f"{API}/fee-payments",
                json={
                    "student_id": student.id,
                    "method": "cash",
                    "allocations": [{"line_id": line_id, "amount": amount}],
                },
                headers=headers,
            ),
            201,
        )
    )
