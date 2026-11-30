"""Notices (staff-only, students+parents, expired, scheduled), in-app notifications for the
demo users, a message sent now (it appears in the Email/SMS log; the console sender is used)
and one scheduled for the future. Notification templates stay at their defaults."""

from __future__ import annotations

from datetime import UTC, datetime, time, timedelta

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.communications import notices as notices_service
from app.modules.communications import service as comms_service
from app.modules.communications.notify import notify
from app.modules.communications.recipients import user_recipients
from app.modules.communications.schemas import Audience, ComposeRequest, NoticeCreate
from app.modules.roles.models import Role
from app.seeds.demo.context import DemoContext
from app.seeds.demo.core._common import superadmin_actor

NOTICES = [
    # (title, body, staff, roles, students, parents, publish offset, expiry offset, notify)
    ("Staff meeting on Friday",
     "<p>All teaching staff: meeting in the conference room at 3:30 pm to plan Term 2.</p>",
     True, [], False, False, -2, 5, True),
    ("Term 2 examination schedule",
     "<p>Term 2 examinations have started. Please check the schedule in the portal and "
     "reach school by 9:00 am.</p>", False, [], True, True, -4, 30, True),
    ("Diwali holidays",
     "<p>The school remains closed for the Diwali break. Classes resume the next working "
     "day.</p>", True, [], True, True, -1, 20, True),
    ("Fee payment reminder",
     "<p>Term 2 fees were due last week. Late fines apply after the grace period.</p>",
     False, [], False, True, -6, 25, False),
    ("Summer camp registrations (closed)",
     "<p>Registrations for the summer camp are closed. Thank you for the response.</p>",
     False, [], True, True, -120, -90, False),
    ("Annual Day rehearsals",
     "<p>Rehearsals for the Annual Day begin next month. Class teachers will share the "
     "list of participants.</p>", True, [], True, False, 14, 45, True),
    ("Accounts: payroll closing",
     "<p>Please submit reimbursement claims before the payroll closing date.</p>",
     False, ["Accountant", "Admin"], False, False, -3, 10, False),
]  # fmt: skip


async def seed_communications(db: AsyncSession, ctx: DemoContext) -> dict[str, int]:
    actor = await superadmin_actor(db, ctx)
    queue = ctx.refs.get("queue")
    roles = {r.name: r.id for r in (await db.execute(select(Role))).scalars()}
    for title, body, staff, role_names, students, parents, pub, exp, send in NOTICES:
        read = await notices_service.create_notice(
            db,
            queue,  # type: ignore[arg-type]
            actor,
            NoticeCreate(
                title=title,
                body_html=body,
                audience_all_staff=staff,
                audience_role_ids=[roles[r] for r in role_names],
                audience_students=students,
                audience_parents=parents,
                publish_date=ctx.today + timedelta(days=pub),
                expiry_date=ctx.today + timedelta(days=exp),
                send_notification=send,
            ),
        )
        ctx.refs[f"notice.{title}"] = read.id

    # A few direct in-app notifications for the demo logins.
    in_app = 0
    for username, title in (
        ("demo.teacher", "Submit Term 2 marks"),
        ("demo.accountant", "Bank slips to review"),
        ("demo.parent", "Parent-teacher meeting"),
        ("demo.student", "Library book due"),
    ):
        result = await notify(
            db,
            "notice_published",
            await user_recipients(db, [ctx.user(username).user_id]),
            {"notice_title": title, "publish_date": ctx.today.isoformat()},
            ["in_app"],
            queue=queue,  # type: ignore[arg-type]
            dedupe_key=f"demo:{username}:{title}",
            force=True,
        )
        in_app += result.in_app

    teachers = [roles["Teacher"]]
    sent = await comms_service.compose(
        db,
        queue,  # type: ignore[arg-type]
        actor,
        ComposeRequest(
            channels=["email", "sms"],
            subject="Term 2 marks entry window",
            email_body="<p>Dear teachers, marks entry for Term 2 closes in two weeks.</p>",
            sms_body="Term 2 marks entry closes in 2 weeks. - GVPS",
            audience=Audience(role_ids=teachers),
        ),
    )
    send_at = datetime.combine(ctx.today + timedelta(days=3), time(4, 30), tzinfo=UTC)
    if send_at <= datetime.now(UTC) + timedelta(minutes=10):
        send_at = datetime.now(UTC) + timedelta(days=3)
    scheduled = await comms_service.compose(
        db,
        queue,  # type: ignore[arg-type]
        actor,
        ComposeRequest(
            channels=["email"],
            subject="Parent-teacher meeting on Saturday",
            email_body="<p>Dear parents, the parent-teacher meeting is on Saturday at 10 am.</p>",
            audience=Audience(all_guardians=True),
            send_at=send_at,
        ),
    )
    ctx.refs["message.scheduled_id"] = scheduled.scheduled_message_id
    return {
        "notices": len(NOTICES),
        "direct_in_app": in_app,
        "messages_sent": sent.queued,
        "messages_scheduled": 1,
    }
