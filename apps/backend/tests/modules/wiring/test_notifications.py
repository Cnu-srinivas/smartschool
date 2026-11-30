"""notify() wiring: every business event reaches the communications module, once, after the
business commit, and a broken notification never breaks the business transaction."""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta
from typing import Any

import httpx
import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.attendance import service as attendance_service
from app.modules.attendance.models import AttendanceClassSectionSetting
from app.modules.communications import notify as notify_module
from app.modules.communications.models import MessageStatus
from app.modules.exams.models import Exam
from app.modules.fees.models import FeePayment
from app.modules.hr.models import LeaveStatus
from app.modules.settings.models import SchoolSettings
from tests.factories import Factory, auth_headers
from tests.modules.exams.conftest import build as build_exam
from tests.modules.exams.conftest import ok
from tests.modules.fees.helpers import build as build_fees
from tests.modules.fees.helpers import collect, line_ids
from tests.modules.hr.conftest import HrFactory
from tests.modules.wiring.conftest import logs_for

API = "/api/v1"


def today() -> date:
    return datetime.now(UTC).date()


async def _class_with_family(factory: Factory, n: int = 2) -> tuple[Any, Any, list[Any], list[Any]]:
    year = await factory.current_academic_year()
    cs = await factory.class_section("Wiring", f"W{n}")
    students, enrollments = [], []
    for i in range(n):
        student = await factory.student(first_name=f"Kid{i}")
        enrollment = await factory.enrollment(student, year=year, class_section=cs, roll_no=str(i))
        enrollment.enrolled_on = year.start_date
        await factory.guardian(
            children=[student], guardian_email=f"parent{i}@example.com", guardian_phone=f"+1555{i}"
        )
        students.append(student)
        enrollments.append(enrollment)
    await factory.db.flush()
    return year, cs, students, enrollments


async def _type_ids(client: httpx.AsyncClient, headers: dict[str, str]) -> dict[str, int]:
    response = await client.get(f"{API}/attendance/types", headers=headers)
    return {t["code"]: t["id"] for t in response.json()}


async def _not_weekly_off(db: AsyncSession) -> None:
    """Make today a working day whatever the weekday (weekly off days = none)."""
    row = (await db.execute(select(SchoolSettings))).scalar_one()
    row.extra = {**(row.extra or {}), "student_attendance": {"weekly_off_days": []}}
    row.timezone = "UTC"
    await db.flush()


# --- Attendance --------------------------------------------------------------------------------


async def test_absent_notification_once_per_student_and_day(
    client: httpx.AsyncClient, factory: Factory, superadmin_headers, db: AsyncSession, sms_outbox
) -> None:
    await _not_weekly_off(db)
    _, cs, students, enrollments = await _class_with_family(factory)
    types = await _type_ids(client, superadmin_headers)
    body = {
        "class_section_id": cs.id,
        "date": today().isoformat(),
        "records": [
            {"enrollment_id": enrollments[0].id, "attendance_type_id": types["absent"]},
            {"enrollment_id": enrollments[1].id, "attendance_type_id": types["present"]},
        ],
    }
    r = await client.put(f"{API}/attendance/sheet", json=body, headers=superadmin_headers)
    assert r.status_code == 200, r.text
    logs = await logs_for(db, "absent_student")
    # default channel: SMS, to the student (no phone -> skipped) and the guardian
    sent = [log for log in logs if log.status is MessageStatus.SENT]
    assert [log.to_address for log in sent] == ["+15550"]
    assert any(students[0].first_name in m.body for m in sms_outbox)

    # present -> absent -> present -> absent again the same day: still one message
    for code in ("present", "absent"):
        body["records"][0]["attendance_type_id"] = types[code]
        r = await client.put(f"{API}/attendance/sheet", json=body, headers=superadmin_headers)
        assert r.status_code == 200, r.text
    assert len(await logs_for(db, "absent_student")) == len(logs)


async def test_backfilled_absence_is_not_notified(
    client: httpx.AsyncClient, factory: Factory, superadmin_headers, db: AsyncSession
) -> None:
    await _not_weekly_off(db)
    year, cs, _, enrollments = await _class_with_family(factory, 1)
    types = await _type_ids(client, superadmin_headers)
    day = max(today() - timedelta(days=2), year.start_date)
    if day == today():
        pytest.skip("academic year starts today")
    r = await client.put(
        f"{API}/attendance/sheet",
        json={
            "class_section_id": cs.id,
            "date": day.isoformat(),
            "records": [
                {"enrollment_id": enrollments[0].id, "attendance_type_id": types["absent"]}
            ],
        },
        headers=superadmin_headers,
    )
    assert r.status_code == 200, r.text
    assert await logs_for(db, "absent_student") == []


async def test_auto_absent_notifies_and_is_idempotent(
    factory: Factory, db: AsyncSession, sms_outbox
) -> None:
    await _not_weekly_off(db)
    _, cs, _, _ = await _class_with_family(factory)
    db.add(AttendanceClassSectionSetting(class_section_id=cs.id, cutoff_time=datetime.min.time()))
    await db.flush()
    now = datetime.combine(today(), datetime.min.time(), tzinfo=UTC) + timedelta(hours=23)
    assert await attendance_service.run_auto_absent(db, now=now) >= 2
    first = await logs_for(db, "absent_student")
    assert len([log for log in first if log.status is MessageStatus.SENT]) == 2
    assert await attendance_service.run_auto_absent(db, now=now) == 0
    assert len(await logs_for(db, "absent_student")) == len(first)


async def test_student_leave_decision_notifies_guardian(
    client: httpx.AsyncClient, factory: Factory, superadmin_headers, db: AsyncSession, email_outbox
) -> None:
    _, _, _, enrollments = await _class_with_family(factory, 1)
    start = today() + timedelta(days=1)
    r = await client.post(
        f"{API}/attendance/leave-requests",
        json={
            "enrollment_id": enrollments[0].id,
            "from_date": start.isoformat(),
            "to_date": start.isoformat(),
            "reason": "Fever",
        },
        headers=superadmin_headers,
    )
    assert r.status_code == 201, r.text
    leave_id = r.json()["id"]
    r = await client.post(
        f"{API}/attendance/leave-requests/{leave_id}/approve",
        json={"note": "Get well"},
        headers=superadmin_headers,
    )
    assert r.status_code == 200, r.text
    assert r.json()["status"] == "approved"
    logs = await logs_for(db, "leave_status")
    assert {log.to_address for log in logs if log.status is MessageStatus.SENT} == {
        "parent0@example.com"
    }
    assert any("approved" in m.subject for m in email_outbox)


# --- Exams -------------------------------------------------------------------------------------


async def test_publish_notifies_each_student_once(
    client: httpx.AsyncClient, factory: Factory, superadmin_headers, db: AsyncSession
) -> None:
    sc = await build_exam(client, factory, superadmin_headers)
    for student in sc.students:
        await factory.guardian(children=[student], guardian_email=f"{student.id}@example.com")
    await ok(await client.post(sc.url("/publish"), headers=superadmin_headers))
    logs = await logs_for(db, "exam_result_published")
    emails = {log.to_address for log in logs if log.to_address}
    assert emails == {f"{s.id}@example.com" for s in sc.students}
    # unpublish + publish again: nobody is notified twice (dedupe per exam and student)
    await ok(await client.post(sc.url("/unpublish"), headers=superadmin_headers))
    await ok(await client.post(sc.url("/publish"), headers=superadmin_headers))
    assert len(await logs_for(db, "exam_result_published")) == len(logs)
    assert (await db.get(Exam, sc.exam["id"])).is_published is True  # type: ignore[union-attr]


# --- Fees --------------------------------------------------------------------------------------


async def test_payment_notification_and_failure_isolation(
    client: httpx.AsyncClient,
    factory: Factory,
    db: AsyncSession,
    email_outbox,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    s = await build_fees(client, factory)
    await factory.guardian(children=[s.student], guardian_email="mum@example.com")
    lines = line_ids(s.invoice)
    r = await collect(client, s.headers, s.student.id, [{"line_id": lines[0], "amount": "100.00"}])
    assert r.status_code == 201, r.text
    receipt = r.json()["receipt_no"]
    logs = await logs_for(db, "fee_payment_received")
    assert {log.to_address for log in logs if log.channel.value == "email"} == {
        "asha@example.com",
        "mum@example.com",
    }
    assert any(receipt in m.subject for m in email_outbox)

    # A failing notification must not break (or roll back) the payment.
    async def boom(*args: Any, **kwargs: Any) -> Any:
        raise RuntimeError("template store down")

    monkeypatch.setattr(notify_module, "_prepare", boom)
    r = await collect(client, s.headers, s.student.id, [{"line_id": lines[1], "amount": "50.00"}])
    assert r.status_code == 201, r.text
    payment = await db.get(FeePayment, r.json()["id"])
    assert payment is not None
    assert str(payment.amount) == "50.00"
    assert len(await logs_for(db, "fee_payment_received")) == len(logs)


# --- HR ----------------------------------------------------------------------------------------


async def test_staff_leave_decision_uses_leave_status_event(
    client: httpx.AsyncClient, superadmin_headers, db: AsyncSession, hr: HrFactory
) -> None:
    staff = await hr.staff(email="teacher@example.com")
    leave_type = await hr.leave_type(is_paid=False)
    start = today() + timedelta(days=3)
    request = await hr.leave(staff, leave_type, start, start, 1, status=LeaveStatus.PENDING)
    r = await client.post(
        f"{API}/leave-requests/{request.id}/reject",
        json={"note": "Exams week"},
        headers=superadmin_headers,
    )
    assert r.status_code == 200, r.text
    logs = await logs_for(db, "leave_status")
    assert [log.to_address for log in logs if log.channel.value == "email"] == [
        "teacher@example.com"
    ]
    assert "rejected" in (logs[0].subject or "")


# --- Students ----------------------------------------------------------------------------------


async def test_reset_password_emails_a_link_not_the_password(
    client: httpx.AsyncClient, factory: Factory, superadmin_headers, email_outbox
) -> None:
    kid = await factory.student(first_name="Lia", email="lia@example.com")
    year = await factory.current_academic_year()
    await factory.enrollment(kid, year=year, class_section=await factory.class_section())
    created = await client.post(
        f"{API}/students/{kid.id}/logins",
        json={"student": True, "parent": False},
        headers=superadmin_headers,
    )
    assert created.status_code == 200, created.text
    r = await client.post(
        f"{API}/students/{kid.id}/logins/reset-password",
        json={"target": "student", "send_email": True},
        headers=superadmin_headers,
    )
    assert r.status_code == 200, r.text
    credential = r.json()
    assert credential["emailed_to"] == "lia@example.com"
    mails = [m for m in email_outbox if "lia@example.com" in m.to]
    assert mails
    assert "reset-password?token=" in mails[-1].text_body
    assert credential["password"] not in mails[-1].text_body


async def test_me_exposes_staff_id(client: httpx.AsyncClient, factory: Factory) -> None:
    user = await factory.user(permissions=["student:view"])
    me = (await client.get(f"{API}/auth/me", headers=auth_headers(user))).json()
    assert me["staff_id"] == user.staff_id
    assert me["staff_id"] is not None
