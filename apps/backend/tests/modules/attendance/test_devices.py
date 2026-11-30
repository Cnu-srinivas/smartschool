from __future__ import annotations

import json
import time
from datetime import UTC, datetime
from datetime import time as dtime

import httpx
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.attendance.device_service import compute_signature
from app.modules.attendance.models import (
    AttendanceClassSectionSetting,
    AttendanceSource,
    StudentAttendance,
)
from tests.modules.attendance.conftest import Roster, type_ids, working_day

DEVICES = "/api/v1/attendance/devices"
PUNCHES = f"{DEVICES}/punches"


def signed(serial: str, secret: str, payload: dict, *, ts: int | None = None) -> dict:
    body = json.dumps(payload).encode()
    stamp = str(ts if ts is not None else int(time.time()))
    return {
        "content": body,
        "headers": {
            "X-Device-Serial": serial,
            "X-Timestamp": stamp,
            "X-Signature": compute_signature(secret, stamp, body),
            "Content-Type": "application/json",
        },
    }


def at(hour: int, minute: int = 0) -> str:
    day = working_day()
    return datetime(day.year, day.month, day.day, hour, minute, tzinfo=UTC).isoformat()


async def _device(client: httpx.AsyncClient, headers) -> dict:
    response = await client.post(
        DEVICES, headers=headers, json={"name": "Gate 1", "serial_number": "GATE-001"}
    )
    assert response.status_code == 201, response.text
    return response.json()


async def _record(db: AsyncSession, enrollment_id: int) -> StudentAttendance | None:
    stmt = select(StudentAttendance).where(StudentAttendance.enrollment_id == enrollment_id)
    return (await db.execute(stmt)).scalar_one_or_none()


async def test_signed_punches_are_idempotent(
    client: httpx.AsyncClient, superadmin_headers, roster: Roster, db: AsyncSession
):
    types = await type_ids(client, superadmin_headers)
    device = await _device(client, superadmin_headers)
    code = roster.students[0].admission_no
    payload = {"punches": [{"punch_id": "p1", "user_code": code, "punched_at": at(7, 55)}]}

    first = await client.post(PUNCHES, **signed("GATE-001", device["secret"], payload))
    assert first.status_code == 200, first.text
    assert first.json()["results"] == [{"punch_id": "p1", "status": "applied", "duplicate": False}]
    record = await _record(db, roster.enrollments[0].id)
    assert record is not None
    assert record.attendance_type_id == types["present"]
    assert record.source is AttendanceSource.BIOMETRIC
    assert record.in_time == dtime(7, 55)

    replay = await client.post(PUNCHES, **signed("GATE-001", device["secret"], payload))
    assert replay.json()["results"][0] == {"punch_id": "p1", "status": "applied", "duplicate": True}

    out = {"punches": [{"punch_id": "p2", "user_code": code, "punched_at": at(14, 30)}]}
    second = await client.post(PUNCHES, **signed("GATE-001", device["secret"], out))
    assert second.json()["results"][0]["status"] == "updated"
    await db.refresh(record)
    assert record.out_time == dtime(14, 30)

    unknown = {"punches": [{"punch_id": "p3", "user_code": "NOPE", "punched_at": at(8)}]}
    result = await client.post(PUNCHES, **signed("GATE-001", device["secret"], unknown))
    assert result.json()["results"][0]["status"] == "unknown_user"

    log = await client.get("/api/v1/attendance/biometric-log", headers=superadmin_headers)
    assert log.json()["total"] == 3


async def test_signature_checks(client: httpx.AsyncClient, superadmin_headers, roster: Roster):
    device = await _device(client, superadmin_headers)
    payload = {"punches": [{"punch_id": "p1", "user_code": "x", "punched_at": at(8)}]}
    bad = await client.post(PUNCHES, **signed("GATE-001", "wrong-secret", payload))
    assert bad.status_code == 401
    assert bad.json()["error"]["code"] == "invalid_signature"

    stale = await client.post(
        PUNCHES, **signed("GATE-001", device["secret"], payload, ts=int(time.time()) - 3600)
    )
    assert stale.json()["error"]["code"] == "stale_request"

    unknown = await client.post(PUNCHES, **signed("OTHER", device["secret"], payload))
    assert unknown.status_code == 401

    missing = await client.post(PUNCHES, json=payload)
    assert missing.status_code == 401

    rotated = await client.post(
        f"{DEVICES}/{device['id']}/rotate-secret", headers=superadmin_headers
    )
    assert rotated.json()["secret"] != device["secret"]
    old = await client.post(PUNCHES, **signed("GATE-001", device["secret"], payload))
    assert old.status_code == 401

    invalid = await client.post(
        PUNCHES, **signed("GATE-001", rotated.json()["secret"], {"punches": []})
    )
    assert invalid.status_code == 422

    await client.patch(
        f"{DEVICES}/{device['id']}", headers=superadmin_headers, json={"is_active": False}
    )
    inactive = await client.post(PUNCHES, **signed("GATE-001", rotated.json()["secret"], payload))
    assert inactive.status_code == 401


async def test_late_after_and_auto_absent_override(
    client: httpx.AsyncClient, superadmin_headers, roster: Roster, db: AsyncSession
):
    types = await type_ids(client, superadmin_headers)
    device = await _device(client, superadmin_headers)
    db.add(AttendanceClassSectionSetting(class_section_id=roster.cs.id, late_after=dtime(8, 15)))
    enrollment = roster.enrollments[1]
    db.add(
        StudentAttendance(
            enrollment_id=enrollment.id,
            class_section_id=roster.cs.id,
            date=working_day(),
            attendance_type_id=types["absent"],
            source=AttendanceSource.AUTO_ABSENT,
        )
    )
    await db.flush()
    payload = {
        "punches": [
            {"punch_id": "late1", "user_code": roster.students[1].admission_no, "punched_at": at(9)}
        ]
    }
    response = await client.post(PUNCHES, **signed("GATE-001", device["secret"], payload))
    assert response.json()["results"][0]["status"] == "applied"
    record = await _record(db, enrollment.id)
    assert record is not None
    await db.refresh(record)
    assert record.attendance_type_id == types["late"]
    assert record.source is AttendanceSource.BIOMETRIC


async def test_device_admin_permissions(client: httpx.AsyncClient, headers_for):
    viewer = await headers_for("biometric_attendance_log:view")
    assert (await client.get(DEVICES, headers=viewer)).status_code == 200
    assert (
        await client.post(DEVICES, headers=viewer, json={"name": "x", "serial_number": "S1"})
    ).status_code == 403
    assert (await client.get(DEVICES, headers=await headers_for())).status_code == 403
    editor = await headers_for("student_attendance:edit")
    created = await client.post(DEVICES, headers=editor, json={"name": "x", "serial_number": "S1"})
    assert created.status_code == 201
    dup = await client.post(DEVICES, headers=editor, json={"name": "y", "serial_number": "s1"})
    assert dup.status_code == 409
    bad = await client.post(
        DEVICES, headers=editor, json={"name": "y", "serial_number": "bad serial"}
    )
    assert bad.status_code == 422
    assert (
        await client.delete(f"{DEVICES}/{created.json()['id']}", headers=editor)
    ).status_code == 204
    assert (await client.get("/api/v1/attendance/biometric-log", headers=editor)).status_code == 403
