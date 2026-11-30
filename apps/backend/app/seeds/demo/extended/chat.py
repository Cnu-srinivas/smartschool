"""Chat: staff-staff, teacher-parent and teacher-student threads with history and unread
messages. Messages are sent through the chat service (participant checks hold); their
``created_at`` is then spread over the last days so the history reads naturally."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.chat import service as svc
from app.modules.chat.models import ChatConversation, ChatMessage
from app.modules.chat.schemas import (
    ChatDirectCreate,
    ChatGroupCreate,
    ChatMessageCreate,
    ChatReadMark,
    ChatSettingsUpdate,
)
from app.seeds.demo.context import DemoContext
from app.seeds.demo.extended._common import actor_for, admin_actor, has_user

THREADS: list[tuple[str, str, list[tuple[int, str]], int]] = [
    # (a, b, [(sender 0=a/1=b, text)], messages b has read; the rest are unread for b)
    (
        "demo.teacher",
        "demo.parent",
        [
            (1, "Good morning ma'am, how is my child doing in English this term?"),
            (0, "Good morning! Steady progress - reading is much better since August."),
            (1, "Thank you. Anything we should practise at home?"),
            (0, "Ten minutes of reading aloud every evening would help a lot."),
            (0, "Also, the project on real-life examples is due this Friday."),
            (0, "Reminder: the parent-teacher meeting is next Saturday at 10 am."),
        ],
        4,
    ),
    (
        "demo.admin",
        "demo.teacher",
        [
            (0, "Please share the Class 5-A unit test marks by Thursday."),
            (1, "Will do. Two students were absent; I'll mark them separately."),
            (0, "Thanks. Also check the revised timetable for next week."),
        ],
        2,
    ),
    (
        "demo.teacher",
        "demo.student",
        [
            (1, "Ma'am, can I submit the worksheet tomorrow? I was unwell."),
            (0, "Yes, submit it on the portal by tomorrow evening. Get well soon!"),
        ],
        1,
    ),
    (
        "demo.teacher2",
        "demo.teacher",
        [
            (0, "Can we swap the Friday 3rd period this week?"),
            (1, "Sure, I'll take your class on Friday."),
            (0, "Great, thank you!"),
        ],
        3,
    ),
]


async def seed_chat(db: AsyncSession, ctx: DemoContext) -> dict[str, int]:
    admin = await admin_actor(db, ctx)
    await svc.update_settings(
        db,
        admin,
        ChatSettingsUpdate(
            staff_student_enabled=True, staff_parent_enabled=True, portal_can_start=True
        ),
    )
    conversations = messages = unread = 0
    base = datetime.now(UTC) - timedelta(days=3)
    for a_name, b_name, script, b_read in THREADS:
        if not (has_user(ctx, a_name) and has_user(ctx, b_name)):
            continue
        a = await actor_for(db, ctx.user(a_name).user_id)
        b = await actor_for(db, ctx.user(b_name).user_id)
        conv, _ = await svc.open_direct(db, a, ChatDirectCreate(user_id=b.id))
        conversations += 1
        sent: list[int] = []
        for sender, text in script:
            msg = await svc.send_message(db, (a, b)[sender], conv.id, ChatMessageCreate(body=text))
            sent.append(msg.id)
            messages += 1
        # b has read the first ``b_read`` messages; a has read everything.
        if b_read:
            await svc.mark_read(db, b, conv.id, ChatReadMark(last_message_id=sent[b_read - 1]))
        await svc.mark_read(db, a, conv.id, ChatReadMark(last_message_id=sent[-1]))
        unread += sum(
            1 for (s, _), _m in zip(script[b_read:], sent[b_read:], strict=True) if s == 0
        )
        await _spread(db, conv.id, sent, base)

    # A staff group.
    members = [u for u in ("demo.teacher", "demo.teacher2", "demo.accountant") if has_user(ctx, u)]
    if has_user(ctx, "demo.admin") and members:
        owner = await actor_for(db, ctx.user("demo.admin").user_id)
        group = await svc.create_group(
            db,
            owner,
            ChatGroupCreate(title="Staff room", user_ids=[ctx.user(u).user_id for u in members]),
        )
        conversations += 1
        ids = [
            (await svc.send_message(db, owner, group.id, ChatMessageCreate(body=t))).id
            for t in (
                "Staff meeting moved to 3:30 pm today.",
                "Please submit attendance registers before leaving.",
            )
        ]
        messages += len(ids)
        await _spread(db, group.id, ids, base + timedelta(days=2))
    await db.commit()
    return {"conversations": conversations, "messages": messages, "unread_for_recipients": unread}


async def _spread(
    db: AsyncSession, conversation_id: int, message_ids: list[int], start: datetime
) -> None:
    rows = (
        await db.scalars(
            select(ChatMessage).where(ChatMessage.id.in_(message_ids)).order_by(ChatMessage.id)
        )
    ).all()
    step = timedelta(hours=7)
    last = None
    for i, row in enumerate(rows):
        row.created_at = start + step * i
        last = row.created_at
    conv = await db.get(ChatConversation, conversation_id)
    if conv is not None and last is not None:
        conv.last_message_at = last
    await db.flush()
