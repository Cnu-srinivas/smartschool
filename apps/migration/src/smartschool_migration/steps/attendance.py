"""Step ``attendance``: student attendance types + daily records, student leave requests,
staff attendance types + records.

Records have a natural key in the rewrite (``(enrollment, date, period)`` and
``(staff, date)``), so they are upserted with ``INSERT ... ON CONFLICT DO UPDATE`` instead of
the id map; legacy duplicates of the same key keep the highest legacy id (the last saved).
"""

from __future__ import annotations

import re
from datetime import time
from decimal import Decimal
from typing import Any

from sqlalchemy import select

from smartschool_migration import convert as cv
from smartschool_migration.context import Context
from smartschool_migration.steps.common import pairs, upsert_rows

STEP = "attendance"
PLAN = [
    ("attendence_type", "attendance_types", "by key: present/late/absent/half_day/holiday"),
    ("student_attendences", "student_attendances", "daily records (period_id NULL)"),
    ("student_subject_attendances", "-", "NOT migrated: period ids differ (report counts)"),
    ("student_applyleave", "student_leave_requests", "status 0/1/2 -> pending/approved/rejected"),
    ("staff_attendance_type", "staff_attendance_types", "by key; extra types created"),
    ("staff_attendance", "staff_attendance", "one per staff per day"),
]

# Legacy key (attendence_type.long_lang_name) -> rewrite code.
_STUDENT_CODES = {
    "present": "present",
    "late": "late",
    "absent": "absent",
    "holiday": "holiday",
    "half_day": "half_day",
}
_ABSENT_LIKE = {"absent", "holiday"}
_STAFF_CODES = {
    "present": "P",
    "late": "L",
    "absent": "A",
    "half_day": "F",
    "holiday": "H",
    "leave": "LV",
}


def _plain(value: Any, max_len: int) -> str | None:
    s = cv.text(re.sub(r"<[^>]+>", "", str(value or "")), max_len)
    return s


async def run(ctx: Context) -> None:
    types = await _student_types(ctx)
    await _student_records(ctx, types)
    await _student_leave(ctx)
    staff_types = await _staff_types(ctx)
    await _staff_records(ctx, staff_types)
    periods = ctx.legacy.count("student_subject_attendances")
    if periods:
        ctx.issue(
            "student_attendance",
            "student_subject_attendances",
            None,
            "not_migrated",
            f"{periods} period-wise records not migrated (timetable periods differ)",
            "warning",
        )
    await ctx.commit()


async def _student_types(ctx: Context) -> dict[int, tuple[int, str]]:
    """Legacy type id -> (new type id, new code)."""
    from app.modules.attendance.models import AttendanceType
    from app.modules.attendance.service import ensure_default_types

    by_code = await ensure_default_types(ctx.session)
    out: dict[int, tuple[int, str]] = {}
    for row in ctx.legacy.all("attendence_type"):
        key = (cv.text(row.get("long_lang_name")) or cv.text(row.get("type")) or "").lower()
        key = re.sub(r"[^a-z0-9]+", "_", key).strip("_")
        code = _STUDENT_CODES.get(key, key[:32] or f"legacy_{row['id']}")
        found = by_code.get(code)
        if found is None:
            found = AttendanceType(
                code=code,
                name=cv.text(row.get("type"), 100) or code,
                short_code=(_plain(row.get("key_value"), 4) or code[:1]).upper(),
                counts_as_present=code != "absent" and "absent" not in code,
                present_weight=Decimal("1.00"),
                is_holiday=False,
                is_system=False,
                is_active=cv.yes(row.get("is_active")),
                sort_order=100 + int(row["id"]),
            )
            ctx.session.add(found)
            await ctx.session.flush()
            by_code[code] = found
        if key not in _STUDENT_CODES:
            ctx.warn(
                "attendance_type",
                "attendence_type",
                row["id"],
                "custom_type",
                f"Legacy type mapped to non-standard type '{code}' (counts as present: "
                f"{found.counts_as_present}); review it",
            )
        out[int(row["id"])] = (int(found.id), code)
        await ctx.idmap.put("attendance_type", row["id"], int(found.id))
    return out


async def _student_records(ctx: Context, types: dict[int, tuple[int, str]]) -> None:
    from app.modules.attendance.models import StudentAttendance
    from app.modules.core_students.models import Enrollment

    cs_of = await pairs(ctx, select(Enrollment.id, Enrollment.class_section_id))
    enrollments = await ctx.idmap.load("enrollment")
    table = StudentAttendance.__table__
    total = 0
    cols = [
        "id",
        "student_session_id",
        "biometric_attendence",
        "date",
        "attendence_type_id",
        "remark",
        "in_time",
        "out_time",
    ]
    for batch in ctx.legacy.batches("student_attendences", ctx.batch_size, cols):
        rows: dict[tuple[int, Any], dict[str, Any]] = {}
        for r in batch:
            enrollment = enrollments.get(str(r.get("student_session_id")))
            day = cv.to_date(r.get("date"))
            typ = types.get(int(r.get("attendence_type_id") or 0))
            if enrollment is None or day is None or typ is None or enrollment not in cs_of:
                ctx.skip(
                    "student_attendance",
                    "student_attendences",
                    r["id"],
                    "invalid_row",
                    "Enrolment not migrated, missing date or unknown type",
                )
                continue
            key = (enrollment, day)
            if key in rows:
                ctx.warn(
                    "student_attendance",
                    "student_attendences",
                    r["id"],
                    "duplicate_day",
                    "Several records for the same day; the last one is kept",
                )
            absent_like = typ[1] in _ABSENT_LIKE
            rows[key] = {
                "enrollment_id": enrollment,
                "class_section_id": cs_of[enrollment],
                "date": day,
                "period_id": None,
                "attendance_type_id": typ[0],
                "remark": cv.text(r.get("remark"), 255),
                "in_time": None if absent_like else cv.to_time(r.get("in_time")),
                "out_time": None if absent_like else cv.to_time(r.get("out_time")),
                "source": "biometric"
                if cv.int_or_none(r.get("biometric_attendence"))
                else "manual",
            }
        await upsert_rows(
            ctx,
            table,
            list(rows.values()),
            ["enrollment_id", "date", "period_id"],
            ["attendance_type_id", "remark", "in_time", "out_time", "source", "class_section_id"],
        )
        ctx.count("student_attendance", "upserted", len(rows))
        await ctx.commit()
        total += len(batch)
        ctx.say(f"student attendance: {total}")


async def _student_leave(ctx: Context) -> None:
    from app.modules.attendance.models import StudentLeaveRequest

    items = []
    statuses = {0: "pending", 1: "approved", 2: "rejected"}
    for r in ctx.legacy.all("student_applyleave"):
        enrollment = await ctx.idmap.get("enrollment", r.get("student_session_id"))
        start, end = cv.to_date(r.get("from_date")), cv.to_date(r.get("to_date"))
        if enrollment is None or start is None or end is None:
            ctx.skip(
                "student_leave",
                "student_applyleave",
                r["id"],
                "invalid_row",
                "Enrolment not migrated or missing dates",
            )
            continue
        if start > end:
            ctx.warn(
                "student_leave",
                "student_applyleave",
                r["id"],
                "dates_swapped",
                "from_date after to_date; swapped",
            )
            start, end = end, start
        status = statuses.get(cv.int_or_none(r.get("status")) or 0, "pending")
        reviewed = cv.to_date(r.get("approve_date"))
        if cv.text(r.get("docs")):
            ctx.issue(
                "student_leave",
                "student_applyleave",
                r["id"],
                "files_not_migrated",
                "Attached document not copied",
                "info",
            )
        items.append(
            (
                r["id"],
                {
                    "enrollment_id": enrollment,
                    "from_date": start,
                    "to_date": end,
                    "reason": cv.text(r.get("reason")) or "(no reason given)",
                    "status": status,
                    "applied_by_user_id": None,
                    "reviewed_by_user_id": await ctx.idmap.get("user_staff", r.get("approve_by"))
                    if status != "pending"
                    else None,
                    "reviewed_at": cv.local_to_utc(reviewed, ctx.tz, time(0, 0))
                    if reviewed and status != "pending"
                    else None,
                    "review_note": None,
                },
            )
        )
    await ctx.upsert("student_leave", StudentLeaveRequest, items)


async def _staff_types(ctx: Context) -> dict[int, int]:
    # hr.attendance_service.ensure_default_types commits, so only its data is reused here.
    from app.modules.hr.attendance_service import DEFAULT_TYPES
    from app.modules.hr.models import StaffAttendanceType

    by_code = {
        t.code: t for t in (await ctx.session.execute(select(StaffAttendanceType))).scalars()
    }
    if not by_code:
        for order, (name, code, category) in enumerate(DEFAULT_TYPES):
            obj = StaffAttendanceType(name=name, code=code, category=category, sort_order=order)
            ctx.session.add(obj)
            by_code[code] = obj
        await ctx.session.flush()
    names = {t.name.lower() for t in by_code.values()}
    out: dict[int, int] = {}
    for row in ctx.legacy.all("staff_attendance_type"):
        key = re.sub(r"[^a-z0-9]+", "_", (cv.text(row.get("long_lang_name")) or "").lower())
        code = _STAFF_CODES.get(key.strip("_"))
        found = by_code.get(code) if code else None
        if found is None and (mapped := await ctx.idmap.get("staff_attendance_type", row["id"])):
            found = next((t for t in by_code.values() if t.id == mapped), None)
        if found is None:
            name = cv.text(row.get("type"), 50) or f"Type {row['id']}"
            short = (_plain(row.get("key_value"), 10) or name[:2]).upper()
            while short in by_code:
                short = (short[:8] + str(len(by_code)))[:10]
            category = "half_day" if "half" in key else "present"
            if name.lower() in names:
                name = f"{name} ({row['id']})"[:50]
            found = StaffAttendanceType(
                name=name, code=short, category=category, sort_order=100 + int(row["id"])
            )
            ctx.session.add(found)
            await ctx.session.flush()
            by_code[short] = found
            names.add(name.lower())
        if code is None:
            ctx.warn(
                "staff_attendance_type",
                "staff_attendance_type",
                row["id"],
                "custom_type",
                f"Legacy type mapped to non-standard type '{found.code}'"
                f" ({found.category}); review it",
            )
        await ctx.idmap.put("staff_attendance_type", row["id"], int(found.id))
        out[int(row["id"])] = int(found.id)
    return out


async def _staff_records(ctx: Context, types: dict[int, int]) -> None:
    from app.modules.hr.models import StaffAttendance

    staff = await ctx.idmap.load("staff")
    table = StaffAttendance.__table__
    cols = ["id", "date", "staff_id", "staff_attendance_type_id", "remark", "in_time", "out_time"]
    for batch in ctx.legacy.batches("staff_attendance", ctx.batch_size, cols):
        rows: dict[tuple[int, Any], dict[str, Any]] = {}
        for r in batch:
            sid = staff.get(str(r.get("staff_id")))
            day = cv.to_date(r.get("date"))
            typ = types.get(int(r.get("staff_attendance_type_id") or 0))
            if sid is None or day is None or typ is None:
                ctx.skip(
                    "staff_attendance",
                    "staff_attendance",
                    r["id"],
                    "invalid_row",
                    "Staff not migrated, missing date or unknown type",
                )
                continue
            rows[(sid, day)] = {
                "staff_id": sid,
                "attendance_date": day,
                "attendance_type_id": typ,
                "in_time": cv.to_time(r.get("in_time")),
                "out_time": cv.to_time(r.get("out_time")),
                "remark": cv.text(r.get("remark"), 255),
            }
        await upsert_rows(
            ctx,
            table,
            list(rows.values()),
            ["staff_id", "attendance_date"],
            ["attendance_type_id", "in_time", "out_time", "remark"],
        )
        ctx.count("staff_attendance", "upserted", len(rows))
        await ctx.commit()
