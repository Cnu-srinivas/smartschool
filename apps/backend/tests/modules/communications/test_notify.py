from __future__ import annotations

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.integrations.sms import SmsMessage
from app.modules.communications import jobs
from app.modules.communications.models import (
    Channel,
    MessageLog,
    MessageStatus,
    Notification,
    NotificationEventSetting,
    NotificationTemplate,
    RecipientType,
    TemplateChannel,
)
from app.modules.communications.notify import notify
from app.modules.communications.recipients import (
    Recipient,
    staff_recipients,
    student_recipients,
    user_recipients,
)
from app.workers.queue import InlineQueue
from tests.factories import Factory


async def _logs(db: AsyncSession, **where: object) -> list[MessageLog]:
    stmt = select(MessageLog).order_by(MessageLog.id)
    for name, value in where.items():
        stmt = stmt.where(getattr(MessageLog, name) == value)
    return list((await db.execute(stmt)).scalars())


async def test_student_recipients_include_guardians(db, make_family):
    family = await make_family(first_name="Ann", last_name="Lee")
    recipients = await student_recipients(db, [family.student.id])
    assert [r.type for r in recipients] == [RecipientType.STUDENT, RecipientType.GUARDIAN]
    student, guardian = recipients
    assert student.email == "kid@example.com"
    assert student.user_id == family.student_user.id
    assert guardian.phone == "+15550002"
    assert guardian.user_id == family.parent_user.id
    assert guardian.context["student_name"] == "Ann Lee"
    only_guardians = await student_recipients(db, [family.student.id], students=False)
    assert [r.type for r in only_guardians] == [RecipientType.GUARDIAN]


async def test_notify_fans_out_renders_logs_and_sends(db, make_family, email_outbox, sms_outbox):
    family = await make_family(first_name="Ann", last_name="Lee")
    recipients = await student_recipients(db, [family.student.id])
    result = await notify(
        db,
        "fee_payment_received",
        recipients,
        {"amount": "500.00", "currency": "USD", "receipt_no": "R-1", "paid_on": "2025-06-01"},
        channels=["email", "sms", "in_app"],
        queue=InlineQueue(),
    )
    # defaults for this event: email + in_app on, sms off
    assert set(result.channels) == {"email", "in_app"}
    assert result.queued == 2
    assert result.in_app == 2
    assert result.skipped == 0
    logs = await _logs(db, batch_id=result.batch_id)
    assert {(log.channel, log.status) for log in logs} == {
        (Channel.EMAIL, MessageStatus.SENT),
        (Channel.IN_APP, MessageStatus.SENT),
    }
    assert sms_outbox == []
    assert sorted(m.to[0] for m in email_outbox) == ["kid@example.com", "parent@example.com"]
    parent_mail = next(m for m in email_outbox if m.to == ["parent@example.com"])
    assert parent_mail.subject == "Payment received: R-1"
    assert "Ann Lee" in parent_mail.text_body
    assert "500.00 USD" in parent_mail.text_body
    assert parent_mail.html_body
    assert "<p>" in parent_mail.html_body
    inbox = list(
        (
            await db.execute(
                select(Notification).where(Notification.user_id == family.parent_user.id)
            )
        ).scalars()
    )
    assert [n.title for n in inbox] == ["Payment received: R-1"]


async def test_notify_respects_settings_and_recipient_flags(db, make_family, sms_outbox):
    family = await make_family()
    db.add(
        NotificationEventSetting(
            event_key="absent_student",
            email_enabled=False,
            sms_enabled=True,
            in_app_enabled=False,
            send_to_student=False,
            send_to_guardian=True,
            send_to_staff=False,
        )
    )
    db.add(
        NotificationTemplate(
            channel=TemplateChannel.SMS,
            event_key="absent_student",
            name="Absent",
            body="ABSENT {{ student_name }} on {{ date }}",
        )
    )
    await db.flush()
    result = await notify(
        db,
        "absent_student",
        await student_recipients(db, [family.student.id]),
        {"date": "2025-06-12"},
        queue=InlineQueue(),
    )
    assert result.channels == ("sms",)
    assert result.queued == 1
    assert sms_outbox == [
        SmsMessage(to="+15550002", body=f"ABSENT {family.student.full_name} on 2025-06-12")
    ]


async def test_missing_addresses_are_skipped_and_logged(db, make_family, email_outbox):
    family = await make_family(student_email=None, guardian_email=None)
    result = await notify(
        db,
        "exam_result_published",
        await student_recipients(db, [family.student.id]),
        {"exam_name": "Mid-term"},
        channels=["email"],
        queue=InlineQueue(),
    )
    assert (result.queued, result.skipped) == (0, 2)
    logs = await _logs(db, batch_id=result.batch_id)
    assert all(
        log.status is MessageStatus.SKIPPED and log.error == "No email address" for log in logs
    )
    assert email_outbox == []


async def test_dedupe_key_makes_notify_idempotent(db, factory: Factory, email_outbox):
    staff = await factory.staff(email="t@example.com", first_name="Tia")
    recipients = await staff_recipients(db, [staff.id])
    kwargs = {"channels": ["email"], "queue": InlineQueue(), "dedupe_key": "leave:42"}
    first = await notify(db, "leave_status", recipients, {"status": "approved"}, **kwargs)
    second = await notify(db, "leave_status", recipients, {"status": "approved"}, **kwargs)
    assert (first.queued, second.queued, second.duplicates) == (1, 0, 1)
    assert len(email_outbox) == 1


async def test_disabled_event_sends_nothing_unless_forced(db, factory: Factory, email_outbox):
    staff = await factory.staff(email="b@example.com")
    recipients = await staff_recipients(db, [staff.id])
    # birthday is off by default
    result = await notify(db, "birthday", recipients, {}, queue=InlineQueue())
    assert result.channels == ()
    assert result.queued == 0
    forced = await notify(
        db, "birthday", recipients, {}, channels=["email"], queue=InlineQueue(), force=True
    )
    assert forced.queued == 1
    assert email_outbox[0].subject == f"Happy birthday, {staff.first_name}!"


async def test_template_error_is_logged_as_failed(db, factory: Factory, email_outbox):
    db.add(
        NotificationTemplate(
            channel=TemplateChannel.EMAIL,
            event_key="leave_status",
            name="Leave",
            subject="S",
            body="{{ ''.__class__.__mro__ }}",
        )
    )
    await db.flush()
    staff = await factory.staff(email="c@example.com")
    result = await notify(
        db,
        "leave_status",
        await staff_recipients(db, [staff.id]),
        {},
        channels=["email"],
        queue=InlineQueue(),
    )
    assert result.failed == 1
    assert email_outbox == []
    (log,) = await _logs(db, batch_id=result.batch_id)
    assert log.status is MessageStatus.FAILED
    assert log.error.startswith("Template error")


async def test_unknown_event_raises(db):
    with pytest.raises(LookupError):
        await notify(db, "nope", [], {})


async def test_raw_address_and_user_recipients(db, factory: Factory, email_outbox):
    user = await factory.user(email="acct@example.com")
    by_user = await user_recipients(db, [user.id])
    assert by_user[0].type is RecipientType.STAFF
    assert by_user[0].user_id == user.id
    raw = [Recipient(type=RecipientType.ADDRESS, email="x@example.com", name="X")]
    result = await notify(
        db, "password_reset", raw, {"reset_url": "https://r"}, queue=InlineQueue()
    )
    assert result.queued == 1
    assert email_outbox[0].to == ["x@example.com"]


class _FailingSender:
    async def send(self, message: object) -> None:
        raise RuntimeError("SMTP down")


class _RecordingQueue:
    def __init__(self) -> None:
        self.jobs: list[tuple[str, dict]] = []

    async def enqueue(self, job: str, /, **kwargs: object) -> None:
        self.jobs.append((job, kwargs))

    async def close(self) -> None:
        return None


async def test_arq_path_enqueues_then_job_delivers(
    db, factory: Factory, job_session, email_outbox, monkeypatch
):
    staff = await factory.staff(email="q@example.com")
    queue = _RecordingQueue()
    result = await notify(
        db,
        "leave_status",
        await staff_recipients(db, [staff.id]),
        {"status": "rejected"},
        channels=["email"],
        queue=queue,
    )
    assert queue.jobs == [("deliver_messages", {"log_ids": [*await _ids(db, result)]})]
    (log,) = await _logs(db, batch_id=result.batch_id)
    assert log.status is MessageStatus.QUEUED
    assert email_outbox == []

    await jobs.deliver_messages({}, log_ids=[log.id])
    await db.refresh(log)
    assert log.status is MessageStatus.SENT
    assert log.attempts == 1
    assert log.sent_at is not None
    # a retried job is a no-op
    await jobs.deliver_messages({}, log_ids=[log.id])
    await db.refresh(log)
    assert log.attempts == 1
    assert len(email_outbox) == 1


async def test_delivery_failure_is_recorded(db, factory: Factory, job_session, monkeypatch):
    from app.modules.communications import notify as notify_module

    monkeypatch.setattr(notify_module, "get_email_sender", lambda: _FailingSender())
    staff = await factory.staff(email="f@example.com")
    result = await notify(
        db,
        "leave_status",
        await staff_recipients(db, [staff.id]),
        {},
        channels=["email"],
        queue=InlineQueue(),
    )
    (log,) = await _logs(db, batch_id=result.batch_id)
    assert log.status is MessageStatus.FAILED
    assert log.error == "SMTP down"


async def _ids(db: AsyncSession, result) -> list[int]:
    return [log.id for log in await _logs(db, batch_id=result.batch_id)]
