"""Staff attendance: types, the daily marking grid (upsert on (staff, date)) and the monthly
register. Fixes legacy B9 (saving now needs ``staff_attendance:add``/``edit``, not view) and
Q14 (one query per screen, not one per day)."""

from __future__ import annotations

import csv
import io
from datetime import date

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import audit
from app.core.db import utcnow
from app.core.deps import CurrentUser
from app.core.errors import Conflict, NotFound, PermissionDenied, ValidationFailed
from app.modules.core_staff.models import Staff
from app.modules.hr import repository as repo
from app.modules.hr.calc import is_working_day, iter_days, month_bounds
from app.modules.hr.common import accounts_for, csv_safe, get_hr_settings
from app.modules.hr.models import AttendanceCategory, StaffAttendance, StaffAttendanceType
from app.modules.hr.schemas import (
    AttendanceGrid,
    AttendanceGridRow,
    AttendanceReport,
    AttendanceReportRow,
    AttendanceSave,
    AttendanceSaveResult,
    AttendanceTypeCreate,
    AttendanceTypeRead,
    AttendanceTypeUpdate,
)

DEFAULT_TYPES = (
    ("Present", "P", AttendanceCategory.PRESENT),
    ("Late", "L", AttendanceCategory.LATE),
    ("Absent", "A", AttendanceCategory.ABSENT),
    ("Half Day", "F", AttendanceCategory.HALF_DAY),
    ("Holiday", "H", AttendanceCategory.HOLIDAY),
    ("On Leave", "LV", AttendanceCategory.LEAVE),
)


async def ensure_default_types(db: AsyncSession) -> None:
    """Idempotently create the legacy default types the first time the table is used."""
    if await repo.attendance_types(db):
        return
    for order, (name, code, category) in enumerate(DEFAULT_TYPES):
        db.add(StaffAttendanceType(name=name, code=code, category=category, sort_order=order))
    await db.flush()
    await db.commit()


async def list_types(db: AsyncSession, active_only: bool = False) -> list[AttendanceTypeRead]:
    await ensure_default_types(db)
    return [
        AttendanceTypeRead.model_validate(t)
        for t in await repo.attendance_types(db, active_only=active_only)
    ]


async def _check_type_unique(
    db: AsyncSession, name: str | None, code: str | None, exclude_id: int | None
) -> None:
    for t in await repo.attendance_types(db):
        if t.id == exclude_id:
            continue
        if name and t.name.lower() == name.lower():
            raise Conflict(
                "An attendance type with this name exists", details={"name": "duplicate"}
            )
        if code and t.code.upper() == code.upper():
            raise Conflict(
                "An attendance type with this code exists", details={"code": "duplicate"}
            )


async def create_type(
    db: AsyncSession, actor: CurrentUser, data: AttendanceTypeCreate
) -> AttendanceTypeRead:
    await ensure_default_types(db)
    code = data.code.upper()
    await _check_type_unique(db, data.name, code, None)
    obj = StaffAttendanceType(**{**data.model_dump(), "code": code})
    db.add(obj)
    await db.flush()
    await audit.record(db, actor, "create", "staff_attendance_type", obj.id, data.model_dump())
    await db.commit()
    return AttendanceTypeRead.model_validate(obj)


async def update_type(
    db: AsyncSession, actor: CurrentUser, type_id: int, data: AttendanceTypeUpdate
) -> AttendanceTypeRead:
    obj = await db.get(StaffAttendanceType, type_id)
    if obj is None:
        raise NotFound("Attendance type not found")
    changes = data.model_dump(exclude_unset=True, exclude_none=True)
    await _check_type_unique(db, changes.get("name"), None, obj.id)
    before = audit.snapshot(obj, changes)
    for key, value in changes.items():
        setattr(obj, key, value)
    await audit.record(
        db,
        actor,
        "update",
        "staff_attendance_type",
        obj.id,
        audit.diff(before, audit.snapshot(obj, changes)),
    )
    await db.commit()
    return AttendanceTypeRead.model_validate(obj)


async def _staff_scope(
    db: AsyncSession, department_id: int | None, role_id: int | None
) -> list[Staff]:
    stmt = repo.staff_list_stmt(
        search=None, is_active=True, department_id=department_id, role_id=role_id
    )
    stmt = stmt.order_by(Staff.first_name, Staff.last_name, Staff.id)
    return list((await db.execute(stmt)).scalars())


async def grid(
    db: AsyncSession, day: date, department_id: int | None, role_id: int | None
) -> AttendanceGrid:
    settings = await get_hr_settings(db)
    types = await list_types(db, active_only=True)
    staff = await _staff_scope(db, department_id, role_id)
    ids = [s.id for s in staff]
    records = {r.staff_id: r for r in await repo.attendance_for(db, ids, day, day)}
    leaves = {lr.staff_id for lr in await repo.approved_leave_in_range(db, ids, day, day)}
    accounts = await accounts_for(db, ids)
    rows = []
    for s in staff:
        rec = records.get(s.id)
        account = accounts.get(s.id)
        rows.append(
            AttendanceGridRow(
                staff_id=s.id,
                employee_id=s.employee_id,
                full_name=s.full_name,
                department=s.department.name if s.department else None,
                designation=s.designation.name if s.designation else None,
                role=account.role.name if account and account.role else None,
                attendance_id=rec.id if rec else None,
                attendance_type_id=rec.attendance_type_id if rec else None,
                in_time=rec.in_time if rec else None,
                out_time=rec.out_time if rec else None,
                remark=rec.remark if rec else None,
                on_leave=s.id in leaves,
            )
        )
    return AttendanceGrid(
        date=day,
        is_weekend=not is_working_day(day, settings.weekend_days),
        already_marked=bool(records),
        types=types,
        rows=rows,
    )


async def save(db: AsyncSession, actor: CurrentUser, data: AttendanceSave) -> AttendanceSaveResult:
    if data.date > utcnow().date():
        raise ValidationFailed(
            "Attendance cannot be marked for a future date", details={"date": "future"}
        )
    staff_ids = [e.staff_id for e in data.entries]
    if len(set(staff_ids)) != len(staff_ids):
        raise ValidationFailed(
            "Each staff member may appear only once", details={"entries": "duplicate staff"}
        )
    types = {t.id: t for t in await repo.attendance_types(db, active_only=True)}
    bad_types = sorted({e.attendance_type_id for e in data.entries} - set(types))
    if bad_types:
        raise ValidationFailed(
            "Unknown or inactive attendance type", details={"attendance_type_id": bad_types}
        )
    staff = {
        s.id: s
        for s in (
            await db.execute(
                select(Staff).where(Staff.id.in_(staff_ids), Staff.deleted_at.is_(None))
            )
        ).scalars()
    }
    missing = sorted(set(staff_ids) - set(staff))
    if missing:
        raise ValidationFailed("Unknown staff members", details={"staff_id": missing})
    inactive = sorted(s.id for s in staff.values() if not s.is_active)
    if inactive:
        raise ValidationFailed("Disabled staff cannot be marked", details={"staff_id": inactive})
    existing = {
        r.staff_id: r for r in await repo.attendance_for(db, staff_ids, data.date, data.date)
    }
    if existing and not actor.has("staff_attendance", "edit"):
        raise PermissionDenied(
            "Changing saved attendance needs edit permission",
            details={"required": "staff_attendance:edit"},
        )
    created = updated = 0
    for entry in data.entries:
        rec = existing.get(entry.staff_id)
        values = entry.model_dump(exclude={"staff_id"})
        if rec is None:
            db.add(
                StaffAttendance(
                    staff_id=entry.staff_id,
                    attendance_date=data.date,
                    marked_by_id=actor.id,
                    **values,
                )
            )
            created += 1
        else:
            for key, value in values.items():
                setattr(rec, key, value)
            rec.marked_by_id = actor.id
            updated += 1
    await db.flush()
    await audit.record(
        db,
        actor,
        "mark",
        "staff_attendance",
        data.date.isoformat(),
        {"date": data.date, "created": created, "updated": updated, "staff_ids": staff_ids},
    )
    await db.commit()
    return AttendanceSaveResult(created=created, updated=updated)


async def monthly_report(
    db: AsyncSession,
    year: int,
    month: int,
    department_id: int | None,
    role_id: int | None,
    staff_id: int | None = None,
) -> AttendanceReport:
    if not (1 <= month <= 12) or not (2000 <= year <= 2100):
        raise ValidationFailed("Invalid month")
    start, end = month_bounds(year, month)
    types = await list_types(db)
    by_id = {t.id: t for t in types}
    stmt = repo.staff_list_stmt(
        search=None,
        is_active=None,
        department_id=department_id,
        role_id=role_id,
        staff_ids=[staff_id] if staff_id is not None else None,
    )
    staff = list((await db.execute(stmt.order_by(Staff.first_name, Staff.id))).scalars())
    records = await repo.attendance_for(db, [s.id for s in staff], start, end)
    by_staff: dict[int, list[StaffAttendance]] = {}
    for rec in records:
        by_staff.setdefault(rec.staff_id, []).append(rec)
    rows = []
    for s in staff:
        recs = by_staff.get(s.id, [])
        if not s.is_active and not recs:
            continue
        days = {str(r.attendance_date.day): by_id[r.attendance_type_id].code for r in recs}
        counts = {t.code: 0 for t in types}
        for r in recs:
            counts[by_id[r.attendance_type_id].code] += 1
        rows.append(
            AttendanceReportRow(
                staff_id=s.id,
                employee_id=s.employee_id,
                full_name=s.full_name,
                department=s.department.name if s.department else None,
                days=days,
                counts=counts,
            )
        )
    return AttendanceReport(year=year, month=month, days_in_month=end.day, types=types, rows=rows)


def report_csv(report: AttendanceReport) -> str:
    out = io.StringIO()
    writer = csv.writer(out)
    day_numbers = [str(d.day) for d in iter_days(*month_bounds(report.year, report.month))]
    codes = [t.code for t in report.types]
    writer.writerow(["employee_id", "name", "department", *day_numbers, *codes])
    for row in report.rows:
        writer.writerow(
            [
                csv_safe(row.employee_id),
                csv_safe(row.full_name),
                csv_safe(row.department or ""),
                *(row.days.get(d, "") for d in day_numbers),
                *(row.counts.get(c, 0) for c in codes),
            ]
        )
    return out.getvalue()
