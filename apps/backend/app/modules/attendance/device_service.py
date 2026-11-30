"""Biometric / RFID devices and signed punch ingestion.

Request contract (``POST /api/v1/attendance/devices/punches``)::

    X-Device-Serial: <serial_number>
    X-Timestamp:     <unix seconds>            (must be within +-300 s of server time)
    X-Signature:     hex(HMAC_SHA256(device_secret, "<X-Timestamp>." + raw_body))
    Content-Type:    application/json

    {"punches": [{"punch_id": "8841", "user_code": "ADM0042",
                  "punched_at": "2025-06-02T07:58:10+05:30", "direction": "in"}]}

``user_code`` is the student's admission number. Each punch is stored once per
``(device, punch_id)``; re-sending a batch returns the original outcome with
``duplicate: true`` and changes nothing.

Outcome per punch: the first punch of a working day creates a daily record (``present``, or
``late`` after the section's ``late_after`` time) with ``in_time``; later punches extend
``in_time``/``out_time``. An auto-absent record is replaced (the punch proves presence); a
record entered by staff or leave is never re-typed, only its empty in/out time is filled.
"""

from __future__ import annotations

import hashlib
import hmac
import secrets
import time as time_mod
from datetime import datetime
from typing import Any

from pydantic import ValidationError
from sqlalchemy import Select, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import audit
from app.core.db import utcnow
from app.core.deps import CurrentUser
from app.core.errors import Conflict, NotFound, Unauthorized, ValidationFailed
from app.core.pagination import Page, PageParams, apply_sort, like_pattern, paginate
from app.core.security import sign_value
from app.modules.attendance import repository as repo
from app.modules.attendance import service as core
from app.modules.attendance.models import (
    AttendanceDevice,
    AttendanceDevicePunch,
    AttendanceSource,
    PunchStatus,
    StudentAttendance,
)
from app.modules.attendance.schemas import (
    DeviceCreate,
    DeviceRead,
    DeviceUpdate,
    DeviceWithSecret,
    PunchBatch,
    PunchBatchResult,
    PunchIn,
    PunchLogRead,
    PunchResult,
)
from app.modules.core_students.models import EnrollmentStatus

MAX_CLOCK_SKEW_SECONDS = 300
DEVICE_FIELDS = ("name", "serial_number", "location", "is_active")


def device_secret(device: AttendanceDevice) -> str:
    return sign_value(f"attendance-device:{device.id}:{device.secret_salt}")


def compute_signature(secret: str, timestamp: str, body: bytes) -> str:
    """What a device sends in ``X-Signature`` (exported for tests and device SDKs)."""
    return hmac.new(secret.encode(), timestamp.encode() + b"." + body, hashlib.sha256).hexdigest()


# --- Device registry -----------------------------------------------------------------------

SORTABLE = {"name": AttendanceDevice.name, "serial_number": AttendanceDevice.serial_number}


async def list_devices(db: AsyncSession, params: PageParams) -> Page[DeviceRead]:
    stmt: Select[Any] = select(AttendanceDevice).where(AttendanceDevice.deleted_at.is_(None))
    if params.search:
        stmt = stmt.where(AttendanceDevice.name.ilike(like_pattern(params.search), escape="\\"))
    stmt = apply_sort(stmt, params.sort, SORTABLE, [AttendanceDevice.name])
    rows, total = await paginate(db, stmt, params)
    return Page[DeviceRead](
        items=[DeviceRead.model_validate(r) for r in rows],
        total=total,
        page=params.page,
        size=params.size,
    )


async def _device_or_404(db: AsyncSession, device_id: int) -> AttendanceDevice:
    device = await db.get(AttendanceDevice, device_id)
    if device is None or device.deleted_at is not None:
        raise NotFound("Device not found")
    return device


async def create_device(
    db: AsyncSession, actor: CurrentUser, data: DeviceCreate
) -> DeviceWithSecret:
    if await repo.device_by_serial(db, data.serial_number):
        raise Conflict("A device with this serial number exists", code="duplicate_serial")
    device = AttendanceDevice(**data.model_dump(), secret_salt=secrets.token_hex(16))
    db.add(device)
    await db.flush()
    await audit.record(
        db, actor, "create", "attendance_device", device.id, audit.snapshot(device, DEVICE_FIELDS)
    )
    await db.commit()
    return DeviceWithSecret(
        **DeviceRead.model_validate(device).model_dump(), secret=device_secret(device)
    )


async def update_device(
    db: AsyncSession, actor: CurrentUser, device_id: int, data: DeviceUpdate
) -> DeviceRead:
    device = await _device_or_404(db, device_id)
    before = audit.snapshot(device, DEVICE_FIELDS)
    for field, value in data.model_dump(exclude_unset=True).items():
        if field == "name" and value is None:
            continue
        if field == "is_active" and value is None:
            continue
        setattr(device, field, value)
    await audit.record(
        db,
        actor,
        "update",
        "attendance_device",
        device.id,
        audit.diff(before, audit.snapshot(device, DEVICE_FIELDS)),
    )
    await db.commit()
    return DeviceRead.model_validate(device)


async def rotate_secret(db: AsyncSession, actor: CurrentUser, device_id: int) -> DeviceWithSecret:
    device = await _device_or_404(db, device_id)
    device.secret_salt = secrets.token_hex(16)
    await audit.record(db, actor, "rotate_secret", "attendance_device", device.id, {})
    await db.commit()
    return DeviceWithSecret(
        **DeviceRead.model_validate(device).model_dump(), secret=device_secret(device)
    )


async def delete_device(db: AsyncSession, actor: CurrentUser, device_id: int) -> None:
    device = await _device_or_404(db, device_id)
    device.soft_delete()
    device.is_active = False
    await audit.record(
        db, actor, "delete", "attendance_device", device.id, {"serial_number": device.serial_number}
    )
    await db.commit()


# --- Punch log -----------------------------------------------------------------------------

PUNCH_SORT = {"punched_at": AttendanceDevicePunch.punched_at}


async def list_punches(
    db: AsyncSession,
    params: PageParams,
    device_id: int | None,
    status: PunchStatus | None,
    date_from: datetime | None,
    date_to: datetime | None,
) -> Page[PunchLogRead]:
    stmt: Select[Any] = select(AttendanceDevicePunch, AttendanceDevice.name).join(
        AttendanceDevice, AttendanceDevice.id == AttendanceDevicePunch.device_id
    )
    if device_id:
        stmt = stmt.where(AttendanceDevicePunch.device_id == device_id)
    if status:
        stmt = stmt.where(AttendanceDevicePunch.status == status)
    if date_from:
        stmt = stmt.where(AttendanceDevicePunch.punched_at >= date_from)
    if date_to:
        stmt = stmt.where(AttendanceDevicePunch.punched_at <= date_to)
    if params.search:
        stmt = stmt.where(
            AttendanceDevicePunch.user_code.ilike(like_pattern(params.search), escape="\\")
        )
    stmt = apply_sort(stmt, params.sort, PUNCH_SORT, [AttendanceDevicePunch.punched_at.desc()])
    rows, total = await paginate(db, stmt, params, scalars=False)
    items = [
        PunchLogRead(
            id=p.id,
            device_id=p.device_id,
            device_name=name,
            punch_id=p.punch_id,
            user_code=p.user_code,
            punched_at=p.punched_at,
            direction=p.direction,
            status=p.status,
            enrollment_id=p.enrollment_id,
            attendance_id=p.attendance_id,
            created_at=p.created_at,
        )
        for p, name in rows
    ]
    return Page[PunchLogRead](items=items, total=total, page=params.page, size=params.size)


# --- Ingestion -----------------------------------------------------------------------------


async def authenticate(
    db: AsyncSession,
    serial: str | None,
    timestamp: str | None,
    signature: str | None,
    body: bytes,
    *,
    now: float | None = None,
) -> AttendanceDevice:
    denied = Unauthorized("Invalid device signature", code="invalid_signature")
    if not serial or not timestamp or not signature:
        raise denied
    try:
        ts = int(timestamp)
    except ValueError as exc:
        raise denied from exc
    if abs((now if now is not None else time_mod.time()) - ts) > MAX_CLOCK_SKEW_SECONDS:
        raise Unauthorized("Request timestamp is too old or in the future", code="stale_request")
    device = await repo.device_by_serial(db, serial)
    if device is None or not device.is_active:
        # Burn comparable time so unknown serials are not distinguishable.
        hmac.compare_digest(compute_signature("x", timestamp, body), signature)
        raise denied
    expected = compute_signature(device_secret(device), timestamp, body)
    if not hmac.compare_digest(expected, signature.strip().lower()):
        raise denied
    return device


async def ingest(
    db: AsyncSession,
    serial: str | None,
    timestamp: str | None,
    signature: str | None,
    body: bytes,
) -> PunchBatchResult:
    device = await authenticate(db, serial, timestamp, signature, body)
    try:
        batch = PunchBatch.model_validate_json(body)
    except ValidationError as exc:
        raise ValidationFailed(
            "Invalid punch payload",
            details=[
                {"loc": list(e["loc"]), "msg": e["msg"], "type": e["type"]} for e in exc.errors()
            ],
        ) from exc
    device.last_seen_at = utcnow()
    results = [await _ingest_one(db, device, punch) for punch in batch.punches]
    await db.commit()
    return PunchBatchResult(results=results)


async def _ingest_one(db: AsyncSession, device: AttendanceDevice, punch: PunchIn) -> PunchResult:
    existing = (await repo.existing_punches(db, device.id, [punch.punch_id])).get(punch.punch_id)
    if existing is not None:
        return PunchResult(punch_id=punch.punch_id, status=existing.status, duplicate=True)

    config = await core.get_config(db)
    punched_at = punch.punched_at
    if punched_at.tzinfo is None:
        punched_at = punched_at.replace(tzinfo=config.timezone)
    local = punched_at.astimezone(config.timezone)
    day, at = local.date(), local.time().replace(microsecond=0, tzinfo=None)

    log = AttendanceDevicePunch(
        device_id=device.id,
        punch_id=punch.punch_id,
        user_code=punch.user_code,
        punched_at=punched_at,
        direction=punch.direction,
        payload=punch.model_dump(mode="json"),
        status=PunchStatus.UNKNOWN_USER,
    )
    student = (await repo.students_by_admission_no(db, [punch.user_code])).get(punch.user_code)
    if student is not None:
        log.status = await _apply(db, config, log, student.id, day, at)
    try:
        async with db.begin_nested():
            db.add(log)
            await db.flush()
    except IntegrityError:  # the same punch was stored concurrently
        return PunchResult(punch_id=punch.punch_id, status=log.status, duplicate=True)
    return PunchResult(punch_id=punch.punch_id, status=log.status, duplicate=False)


async def _apply(
    db: AsyncSession,
    config: core.Config,
    log: AttendanceDevicePunch,
    student_id: int,
    day: Any,
    at: Any,
) -> PunchStatus:
    year = await repo.year_containing(db, day)
    enrollment = await repo.student_enrollment(db, student_id, year.id) if year else None
    if enrollment is None or enrollment.status is not EnrollmentStatus.ACTIVE:
        return PunchStatus.NOT_ENROLLED
    log.enrollment_id = enrollment.id
    if config.is_weekly_off(day) or await core.holiday_map(
        db, day, day, enrollment.class_section_id
    ):
        return PunchStatus.NON_WORKING_DAY
    types = await core.ensure_default_types(db)
    setting = await repo.section_setting(db, enrollment.class_section_id)
    arrival_type = (
        types[core.LATE]
        if setting and setting.late_after and at > setting.late_after and core.LATE in types
        else types[core.PRESENT]
    )
    record = (await repo.records_for(db, [enrollment.id], day, None, for_update=True)).get(
        enrollment.id
    )
    status = PunchStatus.APPLIED
    if record is None or record.source is AttendanceSource.AUTO_ABSENT:
        if record is None:
            record = StudentAttendance(
                enrollment_id=enrollment.id,
                class_section_id=enrollment.class_section_id,
                date=day,
            )
            db.add(record)
        record.attendance_type_id = arrival_type.id
        record.source = AttendanceSource.BIOMETRIC
        record.in_time = at
        record.out_time = None
        record.leave_request_id = None
    elif record.source is AttendanceSource.BIOMETRIC:
        if record.in_time is None or at < record.in_time:
            record.out_time = record.out_time or record.in_time
            record.in_time = at
        elif at > (record.out_time or record.in_time):
            record.out_time = at
        else:
            status = PunchStatus.IGNORED
        if status is PunchStatus.APPLIED:
            status = PunchStatus.UPDATED
    else:  # manual or leave: never re-typed
        if record.in_time is None:
            record.in_time = at
            status = PunchStatus.UPDATED
        elif at > record.in_time and (record.out_time is None or at > record.out_time):
            record.out_time = at
            status = PunchStatus.UPDATED
        else:
            status = PunchStatus.IGNORED
    await db.flush()
    log.attendance_id = record.id
    return status
