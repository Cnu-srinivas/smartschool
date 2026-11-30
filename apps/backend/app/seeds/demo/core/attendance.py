"""Holidays, ~30 school days of daily attendance for every class-section, and student leave
(pending / approved / rejected, some through the portal path)."""

from __future__ import annotations

from collections.abc import Sequence
from datetime import date, timedelta
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.attendance import leave_service
from app.modules.attendance import service as attendance_service
from app.modules.attendance.schemas import (
    HolidayCreate,
    LeaveCreate,
    LeaveReview,
    PortalLeaveCreate,
    SheetRecordIn,
    SheetSave,
)
from app.modules.students import service as students_service
from app.seeds.demo.context import DemoContext
from app.seeds.demo.core._common import (
    current_year,
    demo_actor,
    school_days,
    superadmin_actor,
    weekday_on_or_after,
    weekday_on_or_before,
)

ATTENDANCE_DAYS = 30
# (present, late, absent, half day) weights.
NORMAL = (90, 4, 4, 2)
WEAK = (52, 6, 36, 6)


def _pick(rng: Any, weights: Sequence[int], codes: Sequence[str]) -> str:
    return str(rng.choices(list(codes), weights=list(weights))[0])


async def seed_attendance(db: AsyncSession, ctx: DemoContext) -> dict[str, int]:
    root = await superadmin_actor(db, ctx)
    teacher = await demo_actor(db, ctx, "demo.teacher")
    year = await current_year(db, ctx)
    rng = ctx.rng
    queue = ctx.refs.get("queue")
    types = await attendance_service.ensure_default_types(db)
    await db.commit()
    codes = ["present", "late", "absent", "half_day"]
    type_ids = {c: types[c].id for c in [*codes, "leave"]}

    # Holidays: one inside the attendance window, one earlier this term, one upcoming.
    holidays = {
        weekday_on_or_before(ctx.today - timedelta(days=9)): "Founders' Day",
        weekday_on_or_after(ctx.today + timedelta(days=12)): "Diwali Break",
    }
    independence = date(year.start_date.year, 8, 15)
    if year.start_date <= independence < ctx.today - timedelta(days=45):
        holidays[independence] = "Independence Day"
    for day, name in sorted(holidays.items()):
        await attendance_service.create_holiday(db, root, HolidayCreate(date=day, name=name))
    ctx.refs["holidays"] = {d.isoformat(): n for d, n in holidays.items()}

    days = [
        d
        for d in school_days(ctx.today, ATTENDANCE_DAYS, skip=set(holidays))
        if d >= year.start_date
    ]
    ctx.refs["attendance_days"] = [d.isoformat() for d in days]
    weak_sid = ctx.refs["student.weak"]
    approved_leave_sid: int | None = None
    five_a = ctx.class_section_ids[("Class 5", "A")]
    candidates = [
        s
        for s, _ in ctx.students_by_class_section[five_a]
        if s not in (weak_sid, ctx.refs["student"])
    ]
    approved_leave_sid = candidates[2]
    approved_leave_days = set(days[-12:-10])
    sheets = records = 0
    for day in days:
        recent = (ctx.today - day).days <= 7
        for cs_id, members in sorted(ctx.students_by_class_section.items()):
            roster = {
                e.id
                for e, _ in await students_service.list_class_section_members(
                    db, cs_id, year.id, include_multi_class=False, on=day
                )
            }
            rows = []
            for student_id, enrollment_id in members:
                if enrollment_id not in roster:
                    continue  # joined after this day
                weights = WEAK if student_id == weak_sid else NORMAL
                code = _pick(rng, weights, codes)
                if student_id == approved_leave_sid and day in approved_leave_days:
                    code = "absent"
                rows.append(
                    SheetRecordIn(
                        enrollment_id=enrollment_id,
                        attendance_type_id=type_ids[code],
                        remark="Came late (bus delay)"
                        if code == "late" and rng.random() < 0.3
                        else None,
                    )
                )
            if not rows:
                continue
            actor = teacher if cs_id == five_a and recent else root
            await attendance_service.save_sheet(
                db,
                actor,
                year,
                SheetSave(class_section_id=cs_id, date=day, records=rows),
                queue,  # type: ignore[arg-type]
            )
            sheets += 1
            records += len(rows)

    # Student leave.
    enrollment = {sid: eid for m in ctx.students_by_class_section.values() for sid, eid in m}
    leaves = {"pending": 0, "approved": 0, "rejected": 0}
    approved = await leave_service.create_leave(
        db,
        teacher,
        LeaveCreate(
            enrollment_id=enrollment[approved_leave_sid],
            from_date=min(approved_leave_days),
            to_date=max(approved_leave_days),
            reason="Fever; doctor's advice to rest for two days",
        ),
    )
    await leave_service.approve_leave(
        db,
        teacher,
        approved.id,
        LeaveReview(note="Get well soon"),
        queue,  # type: ignore[arg-type]
    )
    leaves["approved"] += 1
    parent = await demo_actor(db, ctx, "demo.parent")
    student = await demo_actor(db, ctx, "demo.student")
    upcoming = weekday_on_or_after(ctx.today + timedelta(days=3))
    await leave_service.portal_create(
        db,
        parent,
        ctx.refs["student"],
        year,
        PortalLeaveCreate(
            from_date=upcoming,
            to_date=weekday_on_or_after(upcoming + timedelta(days=1)),
            reason="Family function out of town",
        ),
    )
    leaves["pending"] += 1
    sibling_sid = ctx.refs["sibling.of.demo.student"]
    await leave_service.portal_create(
        db,
        parent,
        sibling_sid,
        year,
        PortalLeaveCreate(
            from_date=weekday_on_or_after(ctx.today + timedelta(days=6)),
            to_date=weekday_on_or_after(ctx.today + timedelta(days=6)),
            reason="Dental appointment",
        ),
    )
    leaves["pending"] += 1
    rejected = await leave_service.portal_create(
        db,
        student,
        ctx.refs["student"],
        year,
        PortalLeaveCreate(
            from_date=weekday_on_or_after(ctx.today + timedelta(days=15)),
            to_date=weekday_on_or_after(ctx.today + timedelta(days=19)),
            reason="Want to attend a cricket camp",
        ),
    )
    await leave_service.reject_leave(
        db,
        teacher,
        rejected.id,
        LeaveReview(note="Not during the unit tests; please apply for the holidays instead"),
        queue,  # type: ignore[arg-type]
    )
    leaves["rejected"] += 1
    weak_leave = await leave_service.create_leave(
        db,
        root,
        LeaveCreate(
            enrollment_id=enrollment[weak_sid],
            from_date=weekday_on_or_after(ctx.today + timedelta(days=1)),
            to_date=weekday_on_or_after(ctx.today + timedelta(days=1)),
            reason="Medical check-up",
        ),
    )
    leaves["pending"] += 1
    ctx.refs["leave.approved_student"] = approved_leave_sid
    ctx.refs["leave.pending_id"] = weak_leave.id
    return {
        "holidays": len(holidays),
        "school_days": len(days),
        "sheets": sheets,
        "records": records,
        **{f"leave_{k}": v for k, v in leaves.items()},
    }
