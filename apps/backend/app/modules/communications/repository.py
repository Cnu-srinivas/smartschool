"""DB queries for the communications module (no HTTP, no business rules)."""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date, datetime
from typing import Any

from sqlalchemy import Select, func, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.pagination import like_pattern
from app.modules.communications.models import (
    Channel,
    MessageLog,
    MessageStatus,
    Notice,
    NoticeRead,
    Notification,
    NotificationEventSetting,
    NotificationTemplate,
    ScheduledMessage,
    ScheduleStatus,
    TemplateChannel,
)

# --- Event settings / templates -------------------------------------------------------------


async def event_settings(db: AsyncSession) -> dict[str, NotificationEventSetting]:
    rows = (await db.execute(select(NotificationEventSetting))).scalars()
    return {r.event_key: r for r in rows}


async def event_setting(db: AsyncSession, key: str) -> NotificationEventSetting | None:
    stmt = select(NotificationEventSetting).where(NotificationEventSetting.event_key == key)
    return (await db.execute(stmt)).scalar_one_or_none()


async def event_template(
    db: AsyncSession, key: str, channel: TemplateChannel
) -> NotificationTemplate | None:
    stmt = select(NotificationTemplate).where(
        NotificationTemplate.event_key == key,
        NotificationTemplate.channel == channel,
        NotificationTemplate.deleted_at.is_(None),
    )
    return (await db.execute(stmt)).scalar_one_or_none()


async def event_templates(
    db: AsyncSession, channel: TemplateChannel
) -> dict[str, NotificationTemplate]:
    stmt = select(NotificationTemplate).where(
        NotificationTemplate.event_key.is_not(None),
        NotificationTemplate.channel == channel,
        NotificationTemplate.deleted_at.is_(None),
    )
    return {r.event_key: r for r in (await db.execute(stmt)).scalars() if r.event_key}


def custom_templates_stmt(channel: TemplateChannel, search: str | None) -> Select[Any]:
    stmt = select(NotificationTemplate).where(
        NotificationTemplate.event_key.is_(None),
        NotificationTemplate.channel == channel,
        NotificationTemplate.deleted_at.is_(None),
    )
    if search:
        stmt = stmt.where(NotificationTemplate.name.ilike(like_pattern(search), escape="\\"))
    return stmt


async def get_template(db: AsyncSession, template_id: int) -> NotificationTemplate | None:
    row = await db.get(NotificationTemplate, template_id)
    return None if row is None or row.deleted_at is not None else row


# --- Message logs ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class LogFilters:
    channel: Channel | None = None
    status: MessageStatus | None = None
    event_key: str | None = None
    batch_id: str | None = None
    scheduled_message_id: int | None = None
    date_from: datetime | None = None
    date_to: datetime | None = None


def logs_stmt(filters: LogFilters, search: str | None) -> Select[Any]:
    stmt = select(MessageLog)
    if filters.channel:
        stmt = stmt.where(MessageLog.channel == filters.channel)
    if filters.status:
        stmt = stmt.where(MessageLog.status == filters.status)
    if filters.event_key:
        stmt = stmt.where(MessageLog.event_key == filters.event_key)
    if filters.batch_id:
        stmt = stmt.where(MessageLog.batch_id == filters.batch_id)
    if filters.scheduled_message_id:
        stmt = stmt.where(MessageLog.scheduled_message_id == filters.scheduled_message_id)
    if filters.date_from:
        stmt = stmt.where(MessageLog.created_at >= filters.date_from)
    if filters.date_to:
        stmt = stmt.where(MessageLog.created_at < filters.date_to)
    if search:
        pattern = like_pattern(search)
        stmt = stmt.where(
            or_(
                MessageLog.recipient_name.ilike(pattern, escape="\\"),
                MessageLog.to_address.ilike(pattern, escape="\\"),
                MessageLog.subject.ilike(pattern, escape="\\"),
            )
        )
    return stmt


async def existing_dedupe_keys(db: AsyncSession, keys: Iterable[str]) -> set[str]:
    wanted = list(set(keys))
    if not wanted:
        return set()
    stmt = select(MessageLog.dedupe_key).where(MessageLog.dedupe_key.in_(wanted))
    return {k for k in (await db.execute(stmt)).scalars() if k}


async def lock_queued_log(db: AsyncSession, log_id: int) -> MessageLog | None:
    stmt = (
        select(MessageLog)
        .where(MessageLog.id == log_id, MessageLog.status == MessageStatus.QUEUED)
        .with_for_update(skip_locked=True)
    )
    return (await db.execute(stmt)).scalar_one_or_none()


async def stale_queued_ids(db: AsyncSession, before: datetime, max_attempts: int) -> list[int]:
    stmt = (
        select(MessageLog.id)
        .where(
            MessageLog.status == MessageStatus.QUEUED,
            MessageLog.channel != Channel.IN_APP,
            MessageLog.updated_at < before,
            MessageLog.attempts < max_attempts,
        )
        .order_by(MessageLog.id)
        .limit(500)
    )
    return list((await db.execute(stmt)).scalars())


# --- Scheduled messages ---------------------------------------------------------------------


def scheduled_stmt(status: ScheduleStatus | None, search: str | None) -> Select[Any]:
    stmt = select(ScheduledMessage)
    if status:
        stmt = stmt.where(ScheduledMessage.status == status)
    if search:
        stmt = stmt.where(ScheduledMessage.subject.ilike(like_pattern(search), escape="\\"))
    return stmt


async def lock_due_scheduled(db: AsyncSession, now: datetime, limit: int) -> list[ScheduledMessage]:
    stmt = (
        select(ScheduledMessage)
        .where(ScheduledMessage.status == ScheduleStatus.SCHEDULED, ScheduledMessage.send_at <= now)
        .order_by(ScheduledMessage.send_at, ScheduledMessage.id)
        .limit(limit)
        .with_for_update(skip_locked=True)
    )
    return list((await db.execute(stmt)).scalars())


# --- Notifications --------------------------------------------------------------------------


def notifications_stmt(user_id: int, unread_only: bool) -> Select[Any]:
    stmt = select(Notification).where(Notification.user_id == user_id)
    if unread_only:
        stmt = stmt.where(Notification.read_at.is_(None))
    return stmt


async def unread_count(db: AsyncSession, user_id: int) -> int:
    stmt = select(func.count()).where(
        Notification.user_id == user_id, Notification.read_at.is_(None)
    )
    return int((await db.execute(stmt)).scalar_one())


async def mark_all_read(db: AsyncSession, user_id: int, now: datetime) -> int:
    stmt = (
        update(Notification)
        .where(Notification.user_id == user_id, Notification.read_at.is_(None))
        .values(read_at=now)
    )
    result = await db.execute(stmt)
    return int(getattr(result, "rowcount", 0) or 0)


# --- Notices --------------------------------------------------------------------------------


def active_on(today: date) -> Any:
    return (Notice.publish_date <= today) & (
        Notice.expiry_date.is_(None) | (Notice.expiry_date >= today)
    )


def notices_stmt(search: str | None) -> Select[Any]:
    stmt = select(Notice).where(Notice.deleted_at.is_(None))
    if search:
        stmt = stmt.where(Notice.title.ilike(like_pattern(search), escape="\\"))
    return stmt


async def read_counts(db: AsyncSession, notice_ids: list[int]) -> dict[int, int]:
    if not notice_ids:
        return {}
    stmt = (
        select(NoticeRead.notice_id, func.count())
        .where(NoticeRead.notice_id.in_(notice_ids))
        .group_by(NoticeRead.notice_id)
    )
    return {nid: int(count) for nid, count in (await db.execute(stmt)).all()}


async def read_by_user(db: AsyncSession, user_id: int, notice_ids: list[int]) -> set[int]:
    if not notice_ids:
        return set()
    stmt = select(NoticeRead.notice_id).where(
        NoticeRead.user_id == user_id, NoticeRead.notice_id.in_(notice_ids)
    )
    return set((await db.execute(stmt)).scalars())


async def get_notice_read(db: AsyncSession, notice_id: int, user_id: int) -> NoticeRead | None:
    stmt = select(NoticeRead).where(
        NoticeRead.notice_id == notice_id, NoticeRead.user_id == user_id
    )
    return (await db.execute(stmt)).scalar_one_or_none()
