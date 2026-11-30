"""Attendance business rules: settings, types, holidays, the marking sheet, auto-absent.

Leave requests live in ``leave_service``, biometric devices in ``device_service`` and the
reports in ``reports``; they all share the helpers defined here.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from decimal import ROUND_HALF_UP, Decimal
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import structlog
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import audit
from app.core.db import delete_or_conflict, utcnow
from app.core.deps import CurrentUser
from app.core.errors import Conflict, NotFound, PermissionDenied, ValidationFailed
from app.core.pagination import Page, PageParams, apply_sort, paginate
from app.modules.academic_years.models import AcademicYear
from app.modules.attendance import notifications
from app.modules.attendance import repository as repo
from app.modules.attendance.models import (
    AttendanceClassSectionSetting,
    AttendanceHoliday,
    AttendanceSource,
    AttendanceType,
)
from app.modules.attendance.schemas import (
    AttendanceSettingsRead,
    AttendanceSettingsUpdate,
    AttendanceTypeCreate,
    AttendanceTypeRead,
    AttendanceTypeUpdate,
    ClassSectionOption,
    ClassSectionSettingRead,
    ClassSectionSettingUpdate,
    HolidayCreate,
    HolidayRead,
    SheetRead,
    SheetRow,
    SheetSave,
    SheetSaveResult,
    TypeBrief,
)
from app.modules.core_academics.models import ClassSection, Subject
from app.modules.settings import repository as settings_repo
from app.modules.settings.models import AttendanceMode, SchoolSettings
from app.modules.students import service as students_service
from app.workers.queue import JobQueue

logger = structlog.get_logger(__name__)

SETTINGS_KEY = "student_attendance"
DEFAULT_EDIT_WINDOW_DAYS = 7
DEFAULT_WEEKLY_OFF = [6]  # Sunday
HUNDRED = Decimal(100)
TWO_PLACES = Decimal("0.01")

# Types the system relies on (codes are immutable; the rows are created on first use).
PRESENT, ABSENT, LATE, HALF_DAY, LEAVE, HOLIDAY = (
    "present",
    "absent",
    "late",
    "half_day",
    "leave",
    "holiday",
)
SYSTEM_CODES = frozenset({PRESENT, ABSENT, LEAVE, HOLIDAY})
DEFAULT_TYPES: tuple[dict[str, Any], ...] = (
    {"code": PRESENT, "name": "Present", "short_code": "P", "counts_as_present": True},
    {"code": LATE, "name": "Late", "short_code": "L", "counts_as_present": True},
    {"code": ABSENT, "name": "Absent", "short_code": "A", "counts_as_present": False},
    {
        "code": HALF_DAY,
        "name": "Half Day",
        "short_code": "F",
        "counts_as_present": True,
        "present_weight": Decimal("0.50"),
    },
    {"code": LEAVE, "name": "Leave", "short_code": "LV", "counts_as_present": False},
    {
        "code": HOLIDAY,
        "name": "Holiday",
        "short_code": "H",
        "counts_as_present": False,
        "is_holiday": True,
    },
)


# --- Settings ------------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Config:
    attendance_mode: AttendanceMode
    edit_window_days: int | None
    weekly_off_days: tuple[int, ...]
    auto_absent_enabled: bool
    timezone: ZoneInfo
    current_academic_year_id: int | None

    def is_weekly_off(self, day: date) -> bool:
        return day.weekday() in self.weekly_off_days


def _tz(name: str | None) -> ZoneInfo:
    try:
        return ZoneInfo(name or "UTC")
    except (ZoneInfoNotFoundError, ValueError):
        return ZoneInfo("UTC")


def config_from_row(row: SchoolSettings | None) -> Config:
    raw: dict[str, Any] = dict((row.extra or {}).get(SETTINGS_KEY, {})) if row else {}
    window = raw.get("edit_window_days", DEFAULT_EDIT_WINDOW_DAYS)
    return Config(
        attendance_mode=row.attendance_mode if row else AttendanceMode.DAILY,
        edit_window_days=None if window is None else int(window),
        weekly_off_days=tuple(raw.get("weekly_off_days", DEFAULT_WEEKLY_OFF)),
        auto_absent_enabled=bool(raw.get("auto_absent_enabled", True)),
        timezone=_tz(row.timezone if row else None),
        current_academic_year_id=row.current_academic_year_id if row else None,
    )


async def get_config(db: AsyncSession) -> Config:
    return config_from_row(await settings_repo.get(db))


def local_now(config: Config, now: datetime | None = None) -> datetime:
    return (now or utcnow()).astimezone(config.timezone)


def _settings_read(config: Config) -> AttendanceSettingsRead:
    return AttendanceSettingsRead(
        attendance_mode=config.attendance_mode,
        edit_window_days=config.edit_window_days,
        weekly_off_days=list(config.weekly_off_days),
        auto_absent_enabled=config.auto_absent_enabled,
    )


async def read_settings(db: AsyncSession) -> AttendanceSettingsRead:
    return _settings_read(await get_config(db))


async def update_settings(
    db: AsyncSession, actor: CurrentUser, data: AttendanceSettingsUpdate
) -> AttendanceSettingsRead:
    row = await settings_repo.get_or_create(db)
    extra = dict(row.extra or {})
    current: dict[str, Any] = dict(extra.get(SETTINGS_KEY, {}))
    before = dict(current)
    for field in data.model_fields_set:
        current[field] = getattr(data, field)
    extra[SETTINGS_KEY] = current
    row.extra = extra
    await audit.record(
        db, actor, "update_settings", "attendance_settings", row.id, audit.diff(before, current)
    )
    await db.commit()
    return _settings_read(config_from_row(row))


# --- Class sections ------------------------------------------------------------------------


async def class_section_or_404(db: AsyncSession, class_section_id: int) -> ClassSection:
    cs = await repo.get_class_section(db, class_section_id)
    if cs is None:
        raise NotFound("Class section not found", details={"class_section_id": class_section_id})
    return cs


async def list_class_sections(db: AsyncSession) -> list[ClassSectionOption]:
    return [
        ClassSectionOption(id=cs.id, label=cs.label) for cs in await repo.list_class_sections(db)
    ]


async def roster_options(
    db: AsyncSession, year: AcademicYear, class_section_id: int
) -> list[ClassSectionOption]:
    cs = await class_section_or_404(db, class_section_id)
    return [
        ClassSectionOption(
            id=e.id,
            label=f"{s.full_name} ({s.admission_no})" + (f" #{e.roll_no}" if e.roll_no else ""),
        )
        for e, s in await repo.roster(db, year.id, cs.id)
    ]


async def list_subjects(db: AsyncSession) -> list[ClassSectionOption]:
    stmt = (
        select(Subject)
        .where(Subject.deleted_at.is_(None), Subject.is_active.is_(True))
        .order_by(Subject.name)
    )
    return [ClassSectionOption(id=s.id, label=s.name) for s in (await db.execute(stmt)).scalars()]


async def list_section_settings(db: AsyncSession) -> list[ClassSectionSettingRead]:
    settings = {s.class_section_id: s for s in await repo.all_section_settings(db)}
    out = []
    for cs in await repo.list_class_sections(db):
        s = settings.get(cs.id)
        out.append(
            ClassSectionSettingRead(
                class_section_id=cs.id,
                class_section_label=cs.label,
                cutoff_time=s.cutoff_time if s else None,
                late_after=s.late_after if s else None,
            )
        )
    return out


async def update_section_setting(
    db: AsyncSession, actor: CurrentUser, class_section_id: int, data: ClassSectionSettingUpdate
) -> ClassSectionSettingRead:
    cs = await class_section_or_404(db, class_section_id)
    row = await repo.section_setting(db, cs.id)
    if row is None:
        row = AttendanceClassSectionSetting(class_section_id=cs.id)
        db.add(row)

    def times() -> dict[str, str | None]:  # audit cannot serialise datetime.time
        return {
            k: (v.isoformat() if (v := getattr(row, k, None)) else None)
            for k in ("cutoff_time", "late_after")
        }

    before = times()
    row.cutoff_time = data.cutoff_time
    row.late_after = data.late_after
    await db.flush()
    await audit.record(
        db,
        actor,
        "update",
        "attendance_class_section_setting",
        cs.id,
        audit.diff(before, times()),
    )
    await db.commit()
    return ClassSectionSettingRead(
        class_section_id=cs.id,
        class_section_label=cs.label,
        cutoff_time=row.cutoff_time,
        late_after=row.late_after,
    )


# --- Attendance types ----------------------------------------------------------------------


async def ensure_default_types(db: AsyncSession) -> dict[str, AttendanceType]:
    """Create the default types that are missing (idempotent). Returns code -> type."""
    existing = {t.code: t for t in await repo.list_types(db)}
    added = False
    for order, spec in enumerate(DEFAULT_TYPES):
        if spec["code"] in existing:
            continue
        row = AttendanceType(
            sort_order=order * 10,
            is_system=spec["code"] in SYSTEM_CODES,
            is_active=True,
            **{"present_weight": Decimal("1.00"), "is_holiday": False, **spec},
        )
        db.add(row)
        existing[row.code] = row
        added = True
    if added:
        await db.flush()
    return existing


async def types_by_id(db: AsyncSession) -> dict[int, AttendanceType]:
    await ensure_default_types(db)
    return {t.id: t for t in await repo.list_types(db)}


def type_briefs(types: Iterable[AttendanceType]) -> list[TypeBrief]:
    return [TypeBrief.model_validate(t) for t in types]


async def list_types(db: AsyncSession, *, active_only: bool = False) -> list[AttendanceTypeRead]:
    await ensure_default_types(db)
    return [
        AttendanceTypeRead.model_validate(t)
        for t in await repo.list_types(db, active_only=active_only)
    ]


async def _type_or_404(db: AsyncSession, type_id: int) -> AttendanceType:
    row = await db.get(AttendanceType, type_id)
    if row is None:
        raise NotFound("Attendance type not found")
    return row


TYPE_FIELDS = (
    "code",
    "name",
    "short_code",
    "counts_as_present",
    "present_weight",
    "is_holiday",
    "is_active",
    "sort_order",
)


async def create_type(
    db: AsyncSession, actor: CurrentUser, data: AttendanceTypeCreate
) -> AttendanceTypeRead:
    existing = await ensure_default_types(db)
    if data.code in existing:
        raise Conflict("An attendance type with this code already exists", code="duplicate_code")
    row = AttendanceType(**data.model_dump(), is_system=False)
    db.add(row)
    await db.flush()
    await audit.record(
        db, actor, "create", "attendance_type", row.id, audit.snapshot(row, TYPE_FIELDS)
    )
    await db.commit()
    return AttendanceTypeRead.model_validate(row)


async def update_type(
    db: AsyncSession, actor: CurrentUser, type_id: int, data: AttendanceTypeUpdate
) -> AttendanceTypeRead:
    row = await _type_or_404(db, type_id)
    changes = data.model_dump(exclude_unset=True)
    if row.is_system:
        locked = {"is_holiday", "is_active"} & changes.keys()
        if row.code == HOLIDAY and changes.get("counts_as_present"):
            locked.add("counts_as_present")
        if locked and any(changes[k] != getattr(row, k) for k in locked):
            raise Conflict(
                "System attendance types cannot be deactivated or change their holiday flag",
                code="system_type",
                details={"fields": sorted(locked)},
            )
    is_holiday = changes.get("is_holiday", row.is_holiday)
    counts = changes.get("counts_as_present", row.counts_as_present)
    if is_holiday and counts:
        raise ValidationFailed("A holiday type cannot count as present")
    before = audit.snapshot(row, TYPE_FIELDS)
    for field, value in changes.items():
        if value is not None:
            setattr(row, field, value)
    await audit.record(
        db,
        actor,
        "update",
        "attendance_type",
        row.id,
        audit.diff(before, audit.snapshot(row, TYPE_FIELDS)),
    )
    await db.commit()
    return AttendanceTypeRead.model_validate(row)


async def delete_type(db: AsyncSession, actor: CurrentUser, type_id: int) -> None:
    row = await _type_or_404(db, type_id)
    if row.is_system:
        raise Conflict("System attendance types cannot be deleted", code="system_type")
    code = row.code
    await delete_or_conflict(db, row, "This attendance type is used by attendance records")
    await audit.record(db, actor, "delete", "attendance_type", type_id, {"code": code})
    await db.commit()


# --- Holidays ------------------------------------------------------------------------------

HOLIDAY_SORT = {"date": AttendanceHoliday.date, "name": AttendanceHoliday.name}


async def _holiday_read(db: AsyncSession, row: AttendanceHoliday) -> HolidayRead:
    read = HolidayRead.model_validate(row)
    if row.class_section_id:
        cs = await repo.get_class_section(db, row.class_section_id)
        read.class_section_label = cs.label if cs else None
    return read


async def list_holidays(
    db: AsyncSession,
    params: PageParams,
    date_from: date | None,
    date_to: date | None,
    class_section_id: int | None,
) -> Page[HolidayRead]:
    stmt = apply_sort(
        repo.holidays_list_stmt(date_from, date_to, class_section_id),
        params.sort,
        HOLIDAY_SORT,
        [AttendanceHoliday.date],
    )
    rows, total = await paginate(db, stmt, params)
    return Page[HolidayRead](
        items=[await _holiday_read(db, r) for r in rows],
        total=total,
        page=params.page,
        size=params.size,
    )


async def create_holiday(db: AsyncSession, actor: CurrentUser, data: HolidayCreate) -> HolidayRead:
    if data.class_section_id is not None:
        await class_section_or_404(db, data.class_section_id)
    clash = await repo.holidays_between(db, data.date, data.date, data.class_section_id)
    if any(h.class_section_id == data.class_section_id for h in clash):
        raise Conflict("A holiday already exists on this date", code="duplicate_holiday")
    row = AttendanceHoliday(**data.model_dump())
    db.add(row)
    await db.flush()
    await audit.record(db, actor, "create", "attendance_holiday", row.id, data.model_dump())
    await db.commit()
    return await _holiday_read(db, row)


async def delete_holiday(db: AsyncSession, actor: CurrentUser, holiday_id: int) -> None:
    row = await db.get(AttendanceHoliday, holiday_id)
    if row is None:
        raise NotFound("Holiday not found")
    snapshot = audit.snapshot(row, ["date", "name", "class_section_id"])
    await db.delete(row)
    await audit.record(db, actor, "delete", "attendance_holiday", holiday_id, snapshot)
    await db.commit()


async def holiday_map(
    db: AsyncSession, start: date, end: date, class_section_id: int | None
) -> dict[date, str]:
    return {h.date: h.name for h in await repo.holidays_between(db, start, end, class_section_id)}


# --- Maths ---------------------------------------------------------------------------------


def percent(numerator: Decimal, denominator: Decimal | int) -> Decimal | None:
    if not denominator:
        return None
    return (Decimal(numerator) * HUNDRED / Decimal(denominator)).quantize(
        TWO_PLACES, rounding=ROUND_HALF_UP
    )


@dataclass(slots=True)
class Tally:
    """Counts per type code, working days (non-holiday records) and weighted present days."""

    counts: dict[str, int]
    working: int = 0
    present: Decimal = Decimal("0.00")

    @classmethod
    def empty(cls, types: Iterable[AttendanceType]) -> Tally:
        return cls(counts={t.code: 0 for t in types})

    def add(self, t: AttendanceType) -> None:
        self.counts[t.code] = self.counts.get(t.code, 0) + 1
        if t.is_holiday:
            return
        self.working += 1
        if t.counts_as_present:
            self.present += Decimal(t.present_weight)

    @property
    def percentage(self) -> Decimal | None:
        return percent(self.present, self.working)


# --- Marking sheet -------------------------------------------------------------------------


@dataclass(slots=True)
class DayState:
    is_holiday: bool
    holiday_name: str | None
    is_weekly_off: bool
    lock_reason: str | None


async def day_state(
    db: AsyncSession,
    config: Config,
    actor: CurrentUser | None,
    year: AcademicYear,
    class_section_id: int,
    day: date,
) -> DayState:
    holidays = await holiday_map(db, day, day, class_section_id)
    is_holiday = day in holidays
    weekly_off = config.is_weekly_off(day)
    today = local_now(config).date()
    reason: str | None = None
    if day > today:
        reason = "future_date"
    elif not (year.start_date <= day <= year.end_date):
        reason = "outside_academic_year"
    elif is_holiday:
        reason = "holiday"
    elif weekly_off:
        reason = "weekly_off"
    elif (
        config.edit_window_days is not None
        and (today - day).days > config.edit_window_days
        and not (actor and actor.is_superadmin)
    ):
        reason = "edit_window_closed"
    return DayState(is_holiday, holidays.get(day), weekly_off, reason)


def _check_mode(config: Config, period_id: int | None) -> None:
    if config.attendance_mode is AttendanceMode.PERIOD and period_id is None:
        raise ValidationFailed(
            "The school takes period-wise attendance: period_id is required",
            code="period_required",
            details={"field": "period_id"},
        )
    if config.attendance_mode is AttendanceMode.DAILY and period_id is not None:
        raise ValidationFailed(
            "The school takes daily attendance: period_id must be omitted",
            code="period_not_allowed",
            details={"field": "period_id"},
        )


async def read_sheet(
    db: AsyncSession,
    actor: CurrentUser,
    year: AcademicYear,
    class_section_id: int,
    day: date,
    period_id: int | None,
    *,
    enforce_mode: bool = True,
) -> SheetRead:
    config = await get_config(db)
    if enforce_mode:
        _check_mode(config, period_id)
    cs = await class_section_or_404(db, class_section_id)
    await ensure_default_types(db)
    state = await day_state(db, config, actor, year, cs.id, day)
    # Includes multi-class students (their primary enrollment); see students.service.
    roster = await students_service.list_class_section_members(db, cs.id, year.id, on=day)
    ids = [e.id for e, _ in roster]
    records = await repo.records_for(db, ids, day, period_id)
    leave = await repo.approved_leave_on(db, ids, day)
    subject_id = next((r.subject_id for r in records.values() if r.subject_id), None)
    period_label = next((r.period_label for r in records.values() if r.period_label), None)
    rows = []
    for enrollment, student in roster:
        rec = records.get(enrollment.id)
        rows.append(
            SheetRow(
                enrollment_id=enrollment.id,
                student_id=student.id,
                admission_no=student.admission_no,
                full_name=student.full_name,
                roll_no=enrollment.roll_no,
                attendance_id=rec.id if rec else None,
                attendance_type_id=rec.attendance_type_id if rec else None,
                remark=rec.remark if rec else None,
                in_time=rec.in_time if rec else None,
                out_time=rec.out_time if rec else None,
                source=rec.source if rec else None,
                on_leave=enrollment.id in leave,
                leave_request_id=leave.get(enrollment.id),
            )
        )
    return SheetRead(
        class_section_id=cs.id,
        class_section_label=cs.label,
        date=day,
        period_id=period_id,
        subject_id=subject_id,
        period_label=period_label,
        attendance_mode=config.attendance_mode,
        is_holiday=state.is_holiday,
        holiday_name=state.holiday_name,
        is_weekly_off=state.is_weekly_off,
        can_mark=state.lock_reason is None,
        lock_reason=state.lock_reason,
        rows=rows,
    )


_LOCK_MESSAGES = {
    "future_date": "Attendance cannot be marked for a future date",
    "outside_academic_year": "The date is outside the selected academic year",
    "holiday": "The date is a holiday",
    "weekly_off": "The date is a weekly off day",
    "edit_window_closed": "The edit window for this date has closed",
}


async def save_sheet(
    db: AsyncSession,
    actor: CurrentUser,
    year: AcademicYear,
    data: SheetSave,
    queue: JobQueue | None = None,
) -> SheetSaveResult:
    """Idempotent upsert of a class-section's attendance for one date (and period)."""
    config = await get_config(db)
    _check_mode(config, data.period_id)
    cs = await class_section_or_404(db, data.class_section_id)
    types = await types_by_id(db)
    state = await day_state(db, config, actor, year, cs.id, data.date)
    if state.lock_reason:
        raise Conflict(_LOCK_MESSAGES[state.lock_reason], code=state.lock_reason)
    if data.subject_id is not None:
        subject = await db.get(Subject, data.subject_id)
        if subject is None or subject.deleted_at is not None:
            raise ValidationFailed("Subject not found", details={"field": "subject_id"})

    roster = {
        e.id: e
        for e, _ in await students_service.list_class_section_members(
            db, cs.id, year.id, on=data.date
        )
    }
    wanted: dict[int, dict[str, Any]] = {}
    for index, rec in enumerate(data.records):
        if rec.enrollment_id not in roster:
            raise ValidationFailed(
                "Student is not enrolled in this class section",
                code="not_enrolled",
                details={"index": index, "enrollment_id": rec.enrollment_id},
            )
        wanted[rec.enrollment_id] = rec.model_dump(exclude={"enrollment_id"})
    if data.mark_all_type_id is not None:
        for enrollment_id in roster:
            wanted.setdefault(
                enrollment_id,
                {
                    "attendance_type_id": data.mark_all_type_id,
                    "remark": None,
                    "in_time": None,
                    "out_time": None,
                },
            )
    for enrollment_id, values in wanted.items():
        t = types.get(values["attendance_type_id"])
        if t is None or not t.is_active:
            raise ValidationFailed(
                "Unknown or inactive attendance type",
                code="invalid_type",
                details={"enrollment_id": enrollment_id, "field": "attendance_type_id"},
            )
        if t.is_holiday:
            raise ValidationFailed(
                "Holiday types cannot be marked per student; add a holiday instead",
                code="invalid_type",
                details={"enrollment_id": enrollment_id, "field": "attendance_type_id"},
            )
        if not t.counts_as_present:
            values["in_time"] = values["out_time"] = None

    existing = await repo.records_for(db, wanted, data.date, data.period_id, for_update=True)
    to_write: list[dict[str, Any]] = []
    created = updated = unchanged = 0
    changes: list[dict[str, Any]] = []
    now = utcnow()
    for enrollment_id, values in wanted.items():
        current = existing.get(enrollment_id)
        if (
            current is not None
            and all(getattr(current, k) == v for k, v in values.items())
            and current.source is AttendanceSource.MANUAL
        ):
            unchanged += 1
            continue
        # Auto-absent rows count as "not yet marked" (add permission is enough to fix them).
        if current is None or current.source is AttendanceSource.AUTO_ABSENT:
            created += 1
        else:
            updated += 1
            changes.append(
                {
                    "enrollment_id": enrollment_id,
                    "from": current.attendance_type_id,
                    "to": values["attendance_type_id"],
                }
            )
        to_write.append(
            {
                "enrollment_id": enrollment_id,
                "class_section_id": cs.id,
                "date": data.date,
                "period_id": data.period_id,
                "subject_id": data.subject_id,
                "period_label": data.period_label,
                "source": AttendanceSource.MANUAL.value,
                "leave_request_id": None,
                "marked_by_user_id": actor.id,
                "created_at": now,
                "updated_at": now,
                **values,
            }
        )
    if created and not actor.has("student_attendance", "add"):
        raise PermissionDenied(
            "Adding attendance requires student_attendance:add",
            details={"required": "student_attendance:add"},
        )
    if updated and not actor.has("student_attendance", "edit"):
        raise PermissionDenied(
            "Changing saved attendance requires student_attendance:edit",
            details={"required": "student_attendance:edit"},
        )
    await repo.upsert_records(db, to_write)
    notify_ids: list[int] = []
    if to_write:
        await audit.record(
            db,
            actor,
            "save_sheet",
            "attendance_sheet",
            f"{cs.id}:{data.date.isoformat()}:{data.period_id or 'day'}",
            {"created": created, "updated": updated, "changes": changes[:200]},
        )
        absent_ids = [
            e for e, v in wanted.items() if not types[v["attendance_type_id"]].counts_as_present
        ]
        # Only new or changed rows are notified, so re-saving the same sheet does not
        # re-notify (and notify() dedupes per student and day anyway).
        written = {w["enrollment_id"] for w in to_write}
        notify_ids = [
            e
            for e in absent_ids
            if e in written and is_absence(types[wanted[e]["attendance_type_id"]])
        ]
    await db.commit()
    for record in existing.values():  # rows were changed by the bulk upsert
        db.expire(record)
    sheet = await read_sheet(db, actor, year, cs.id, data.date, data.period_id)
    result = SheetSaveResult(created=created, updated=updated, unchanged=unchanged, sheet=sheet)
    if notify_ids and data.date == local_now(config).date():
        # Absence notifications only for today's attendance (back-filled days are not sent).
        await notifications.notify_absences(
            db,
            notify_ids,
            data.date,
            period=data.period_label or (f"#{data.period_id}" if data.period_id else None),
            queue=queue,
            actor_id=actor.id,
        )
    return result


def is_absence(t: AttendanceType) -> bool:
    """Types that trigger an ``absent_student`` notification (not leave or holidays)."""
    return not t.counts_as_present and not t.is_holiday and t.code != LEAVE


def emit(event: str, **payload: Any) -> None:
    """Structured log line for in-module events (kept for observability)."""
    logger.info("domain_event", event_name=event, **payload)


# --- Auto-absent ---------------------------------------------------------------------------


async def run_auto_absent(
    db: AsyncSession, now: datetime | None = None, queue: JobQueue | None = None
) -> int:
    """Mark unmarked students absent in every class-section whose cut-off has passed.

    Idempotent (ON CONFLICT DO NOTHING). Skips: period mode, the global switch, weekly off
    days, holidays (school-wide or per section), days outside the current academic year,
    sections without a cut-off and sections whose cut-off is still in the future.
    The students it marks get the ``absent_student`` notification (once per day).
    Returns the number of records created.
    """
    config = await get_config(db)
    if config.attendance_mode is not AttendanceMode.DAILY or not config.auto_absent_enabled:
        return 0
    local = local_now(config, now)
    today = local.date()
    if config.is_weekly_off(today) or config.current_academic_year_id is None:
        return 0
    year = await db.get(AcademicYear, config.current_academic_year_id)
    if year is None or not (year.start_date <= today <= year.end_date):
        return 0
    types = await ensure_default_types(db)
    absent = types[ABSENT]
    created_ids: list[int] = []
    for setting in await repo.all_section_settings(db):
        if setting.cutoff_time is None or local.time().replace(tzinfo=None) < setting.cutoff_time:
            continue
        if await holiday_map(db, today, today, setting.class_section_id):
            continue
        roster = await repo.roster(db, year.id, setting.class_section_id, today)
        values = [
            {
                "enrollment_id": e.id,
                "class_section_id": setting.class_section_id,
                "date": today,
                "period_id": None,
                "attendance_type_id": absent.id,
                "source": AttendanceSource.AUTO_ABSENT.value,
                "remark": None,
                "created_at": utcnow(),
                "updated_at": utcnow(),
            }
            for e, _ in roster
        ]
        created = await repo.insert_missing_records(db, values)
        if created:
            emit(
                "attendance.auto_absent",
                class_section_id=setting.class_section_id,
                date=today.isoformat(),
                created=len(created),
            )
        created_ids.extend(created)
    await db.commit()
    await notifications.notify_absences(db, created_ids, today, queue=queue)
    return len(created_ids)


async def school_holiday_dates(db: AsyncSession, start: date, end: date) -> set[date]:
    """School-wide holidays (``attendance_holidays`` rows without a class-section) in
    ``[start, end]``. Public helper for other modules (HR leave and payroll working days)."""
    return {h.date for h in await repo.holidays_between(db, start, end, None)}


# --- Shared helpers for leave / reports ----------------------------------------------------


def daterange(start: date, end: date) -> list[date]:
    return [start + timedelta(days=i) for i in range((end - start).days + 1)]


# --- Public helper for the annual calendar ----------------------------------------------------

HolidayKey = tuple[date, int | None]


async def sync_owned_holidays(
    db: AsyncSession,
    actor: CurrentUser | None,
    *,
    owned_ids: Iterable[int],
    wanted: Iterable[HolidayKey],
    name: str,
) -> dict[HolidayKey, int]:
    """Make the holidays a caller (the annual calendar) owns match ``wanted``.

    ``owned_ids`` are the ``attendance_holidays`` ids the caller created earlier and
    ``wanted`` the ``(date, class_section_id)`` pairs it wants now (``None`` = school-wide):

    - owned rows that are no longer wanted are deleted, wanted ones are renamed to ``name``;
    - a wanted pair with no row yet is created and becomes owned;
    - a wanted pair already covered by a row the caller does not own (added by hand, or by
      another calendar entry), or a section pair on a date that already has a school-wide
      row, is left alone and is **not** owned.

    Returns ``{(date, class_section_id): holiday_id}`` for the rows the caller owns now.
    Every change is audited; the caller commits.
    """
    want = set(wanted)
    ids = set(owned_ids)
    rows = (
        list(
            (await db.execute(select(AttendanceHoliday).where(AttendanceHoliday.id.in_(ids))))
            .scalars()
            .all()
        )
        if ids
        else []
    )
    owned: dict[HolidayKey, int] = {}
    for row in rows:
        key = (row.date, row.class_section_id)
        if key not in want or key in owned:
            snapshot = audit.snapshot(row, ["date", "name", "class_section_id"])
            await db.delete(row)
            await audit.record(db, actor, "delete", "attendance_holiday", row.id, snapshot)
            continue
        if row.name != name:
            await audit.record(
                db,
                actor,
                "update",
                "attendance_holiday",
                row.id,
                {"name": {"from": row.name, "to": name}},
            )
            row.name = name
        owned[key] = row.id
    await db.flush()
    missing = sorted(want - owned.keys(), key=lambda k: (k[0], k[1] or 0))
    if missing:
        stmt = select(AttendanceHoliday).where(
            AttendanceHoliday.date >= missing[0][0],
            AttendanceHoliday.date <= max(k[0] for k in missing),
        )
        existing = {(h.date, h.class_section_id) for h in (await db.execute(stmt)).scalars()}
        school_wide = {d for d, cs in existing if cs is None}
        for day, class_section_id in missing:
            if (day, class_section_id) in existing:
                continue
            if class_section_id is not None and day in school_wide:
                continue
            row = AttendanceHoliday(date=day, name=name, class_section_id=class_section_id)
            db.add(row)
            await db.flush()
            await audit.record(
                db,
                actor,
                "create",
                "attendance_holiday",
                row.id,
                {"date": day, "name": name, "class_section_id": class_section_id},
            )
            owned[(day, class_section_id)] = row.id
    return owned
