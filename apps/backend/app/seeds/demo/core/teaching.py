"""Class teachers and clash-free weekly timetables (through the academics service, which
rejects any teacher/room double booking)."""

from __future__ import annotations

from datetime import time

from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.academics import service as academics_service
from app.modules.academics.schemas import ClassTeacherCreate, TimetableEntryInput, TimetableSave
from app.seeds.demo.context import DemoContext
from app.seeds.demo.core import plan
from app.seeds.demo.core._common import current_year, superadmin_actor


def _t(value: str) -> time:
    hour, minute = value.split(":")
    return time(int(hour), int(minute))


def build_timetables(
    ctx: DemoContext, staff_keys: dict[str, int]
) -> dict[tuple[str, str], list[TimetableEntryInput]]:
    """Greedy, deterministic: for every slot, each class-section takes the subject with the
    most remaining weekly periods whose teacher (and room) is free in that slot."""
    remaining = {cs: plan.weekly_periods(cs[0]) for cs in plan.TIMETABLED}
    out: dict[tuple[str, str], list[TimetableEntryInput]] = {cs: [] for cs in plan.TIMETABLED}
    for day in plan.DAYS:
        used_today: dict[tuple[str, str], dict[str, int]] = {cs: {} for cs in plan.TIMETABLED}
        for period, (start, end) in enumerate(plan.PERIODS):
            busy_teachers: set[str] = set()
            busy_rooms: set[str] = set()
            order = (
                plan.TIMETABLED[period % len(plan.TIMETABLED) :]
                + plan.TIMETABLED[: period % len(plan.TIMETABLED)]
            )  # rotate who chooses first
            for cs in order:
                candidates = sorted(
                    (s for s, left in remaining[cs].items() if left > 0),
                    key=lambda s, cs=cs: (  # type: ignore[misc]
                        used_today[cs].get(s, 0),
                        -remaining[cs][s],
                        (sum(map(ord, s)) + day + period) % 7,
                        s,
                    ),
                )
                for subject in candidates:
                    teacher = plan.teacher_for(cs[0], cs[1], subject)
                    room = (
                        "Computer Lab"
                        if subject == "Computer Science"
                        else (f"Room {plan.class_number(cs[0])}{cs[1]}")
                    )
                    if teacher in busy_teachers or room in busy_rooms:
                        continue
                    if teacher is not None:
                        busy_teachers.add(teacher)
                    busy_rooms.add(room)
                    remaining[cs][subject] -= 1
                    used_today[cs][subject] = used_today[cs].get(subject, 0) + 1
                    out[cs].append(
                        TimetableEntryInput(
                            day_of_week=day,
                            start_time=_t(start),
                            end_time=_t(end),
                            subject_id=ctx.subject_ids[subject],
                            staff_id=staff_keys.get(teacher) if teacher else None,
                            room=room,
                        )
                    )
                    break
    return out


async def seed_teaching(db: AsyncSession, ctx: DemoContext) -> dict[str, int]:
    actor = await superadmin_actor(db, ctx)
    year = await current_year(db, ctx)
    staff_keys: dict[str, int] = ctx.refs["staff_keys"]
    for cs, key in plan.CLASS_TEACHERS.items():
        await academics_service.create_class_teacher(
            db,
            actor,
            year,
            ClassTeacherCreate(
                class_section_id=ctx.class_section_ids[cs], staff_id=staff_keys[key]
            ),
        )
    periods = 0
    for cs, entries in build_timetables(ctx, staff_keys).items():
        await academics_service.save_class_timetable(
            db, actor, year, ctx.class_section_ids[cs], TimetableSave(entries=entries)
        )
        periods += len(entries)
    return {
        "class_teachers": len(plan.CLASS_TEACHERS),
        "timetables": len(plan.TIMETABLED),
        "periods": periods,
    }
