"""Builders shared by the hostel tests."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from typing import Any

import httpx

from app.modules.academic_years.models import AcademicYear
from app.modules.core_academics.models import ClassSection
from app.modules.core_staff.models import Gender
from app.modules.core_students.models import Student
from tests.factories import Factory
from tests.modules.transport.helpers import err, future_year, ok, year_headers

API = "/api/v1"
H = f"{API}/hostel"
__all__ = ["API", "H", "HostelWorld", "allocate", "build", "detail", "err", "ok", "pay"]


@dataclass
class HostelWorld:
    headers: dict[str, str]
    year: AcademicYear
    cs: ClassSection
    hostel: dict[str, Any]
    room_type: dict[str, Any]
    rooms: list[dict[str, Any]]
    students: list[Student] = field(default_factory=list)

    @property
    def h(self) -> dict[str, str]:
        return year_headers(self.headers, self.year)


async def build(
    client: httpx.AsyncClient,
    factory: Factory,
    headers: dict[str, str],
    *,
    kind: str = "boys",
    beds: tuple[int, ...] = (2, 3),
    costs: tuple[str, ...] = ("1000.00", "800.00"),
    students: int = 2,
    gender: Gender = Gender.MALE,
    periods: list[dict[str, Any]] | None = None,
    year: AcademicYear | None = None,
) -> HostelWorld:
    """A hostel with two rooms, enrolled students and (by default) a two-term fee schedule."""
    year = year or await future_year(factory)
    h = year_headers(headers, year)
    hostel = ok(
        await client.post(
            f"{H}/hostels",
            json={"name": f"Hostel {year.id}", "kind": kind, "address": "Campus"},
            headers=h,
        ),
        201,
    )
    room_type = ok(
        await client.post(f"{H}/room-types", json={"name": f"Dorm {year.id}"}, headers=h), 201
    )
    rooms = []
    for index, (count, cost) in enumerate(zip(beds, costs, strict=False)):
        rooms.append(
            ok(
                await client.post(
                    f"{H}/rooms",
                    json={
                        "hostel_id": hostel["id"],
                        "room_type_id": room_type["id"],
                        "room_no": f"{101 + index}",
                        "floor": "1",
                        "beds": count,
                        "cost_per_bed": cost,
                    },
                    headers=h,
                ),
                201,
            )
        )
    start = year.start_date
    schedule = (
        periods
        if periods is not None
        else [
            {
                "label": "Term 1",
                "start_date": start.isoformat(),
                "due_date": start.replace(day=15).isoformat(),
            },
            {
                "label": "Term 2",
                "start_date": date(start.year, 10, 1).isoformat(),
                "due_date": date(start.year, 10, 15).isoformat(),
            },
        ]
    )
    ok(await client.put(f"{H}/fee-schedule", json={"periods": schedule}, headers=h))
    cs = await factory.class_section()
    world = HostelWorld(
        headers=headers, year=year, cs=cs, hostel=hostel, room_type=room_type, rooms=rooms
    )
    for _ in range(students):
        student = await factory.student(gender=gender)
        await factory.enrollment(student, year=year, class_section=cs)
        world.students.append(student)
    return world


async def allocate(
    client: httpx.AsyncClient,
    world: HostelWorld,
    student: Student,
    *,
    room: int = 0,
    start: date | None = None,
    expect: int = 201,
) -> dict[str, Any]:
    response = await client.post(
        f"{H}/allocations",
        json={
            "student_id": student.id,
            "room_id": world.rooms[room]["id"],
            "start_date": (start or world.year.start_date).isoformat(),
        },
        headers=world.h,
    )
    assert response.status_code == expect, response.text
    return dict(response.json())


async def detail(client: httpx.AsyncClient, world: HostelWorld, student: Student) -> dict[str, Any]:
    return dict(ok(await client.get(f"{H}/students/{student.id}", headers=world.h)))


async def pay(
    client: httpx.AsyncClient, headers: dict[str, str], student: Student, line_id: int, amount: str
) -> None:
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
