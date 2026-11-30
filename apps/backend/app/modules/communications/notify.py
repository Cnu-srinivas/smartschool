"""Public messaging API for every module: ``notify()`` plus the delivery engine.

Usage from another module's service (after its own changes are ready to commit)::

    from app.modules.communications.notify import notify
    from app.modules.communications.recipients import student_recipients

    recipients = await student_recipients(db, [student.id])        # student + guardians
    await notify(
        db,
        "fee_payment_received",
        recipients,
        {"student_name": ..., "amount": "500.00", "currency": "USD", "receipt_no": ...},
        queue=queue,                     # optional: the request's JobQueue (Depends(get_queue))
        dedupe_key=f"fee_payment:{payment.id}",   # optional: makes the call idempotent
        link="/portal/fees",             # optional: target of the in-app notification
    )

``notify`` **commits the session** (the worker must see the queued rows), then enqueues the
``deliver_messages`` job. It never raises for delivery problems: a recipient without an
address is logged as ``skipped`` and a template error as ``failed``.
"""

from __future__ import annotations

import functools
import uuid
from collections.abc import Awaitable, Callable, Iterable, Sequence
from dataclasses import dataclass, field
from functools import lru_cache
from typing import Any

import structlog
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.db import utcnow
from app.integrations.email import EmailMessage, get_email_sender
from app.integrations.sms import SmsMessage, get_sms_sender
from app.modules.communications import repository as repo
from app.modules.communications.events import EventDef, get_event
from app.modules.communications.models import (
    Channel,
    MessageLog,
    MessageStatus,
    Notification,
    RecipientType,
    TemplateChannel,
)
from app.modules.communications.recipients import Recipient
from app.modules.communications.rendering import RenderError, render_email, render_sms
from app.modules.settings import repository as settings_repo
from app.workers.queue import InlineQueue, JobQueue, create_queue

logger = structlog.get_logger(__name__)

DELIVERY_JOB = "deliver_messages"
DELIVERY_CHUNK = 50
MAX_ATTEMPTS = 5


# --- Effective settings / templates -----------------------------------------------------------


@dataclass(frozen=True, slots=True)
class EventSettings:
    email_enabled: bool
    sms_enabled: bool
    in_app_enabled: bool
    send_to_student: bool
    send_to_guardian: bool
    send_to_staff: bool

    def channel_enabled(self, channel: Channel) -> bool:
        return bool(getattr(self, f"{channel.value}_enabled"))

    def accepts(self, recipient_type: RecipientType) -> bool:
        match recipient_type:
            case RecipientType.STUDENT:
                return self.send_to_student
            case RecipientType.GUARDIAN:
                return self.send_to_guardian
            case RecipientType.STAFF:
                return self.send_to_staff
            case _:
                return True


def default_settings(event: EventDef) -> EventSettings:
    return EventSettings(
        email_enabled="email" in event.default_channels,
        sms_enabled="sms" in event.default_channels,
        in_app_enabled="in_app" in event.default_channels,
        send_to_student="student" in event.audiences,
        send_to_guardian="guardian" in event.audiences,
        send_to_staff="staff" in event.audiences,
    )


async def effective_settings(db: AsyncSession, event: EventDef) -> EventSettings:
    row = await repo.event_setting(db, event.key)
    if row is None:
        return default_settings(event)
    return EventSettings(
        email_enabled=row.email_enabled,
        sms_enabled=row.sms_enabled,
        in_app_enabled=row.in_app_enabled,
        send_to_student=row.send_to_student,
        send_to_guardian=row.send_to_guardian,
        send_to_staff=row.send_to_staff,
    )


@dataclass(frozen=True, slots=True)
class TemplateText:
    subject: str | None
    body: str


def default_template(event: EventDef, channel: TemplateChannel) -> TemplateText:
    if channel is TemplateChannel.EMAIL:
        return TemplateText(subject=event.default_subject, body=event.default_email_body)
    return TemplateText(subject=None, body=event.default_sms_body)


async def effective_template(
    db: AsyncSession, event: EventDef, channel: TemplateChannel
) -> TemplateText:
    row = await repo.event_template(db, event.key, channel)
    if row is None:
        return default_template(event, channel)
    return TemplateText(subject=row.subject, body=row.body)


async def school_name(db: AsyncSession) -> str:
    row = await settings_repo.get(db)
    return row.name if row else get_settings().default_school_name


# --- Fan-out ------------------------------------------------------------------------------------


@dataclass(slots=True)
class FanOutResult:
    batch_id: str
    queued_ids: list[int] = field(default_factory=list)
    skipped: int = 0
    failed: int = 0
    in_app: int = 0
    duplicates: int = 0

    @property
    def queued(self) -> int:
        return len(self.queued_ids)

    @property
    def total(self) -> int:
        return self.queued + self.skipped + self.failed + self.in_app


@dataclass(frozen=True, slots=True)
class Content:
    """What to send: raw template sources, rendered per recipient."""

    email: TemplateText | None = None
    sms: TemplateText | None = None
    # in-app: title from the email subject (or ``in_app_title``) and text from the SMS body
    in_app_title: str | None = None
    link: str | None = None


def _address(recipient: Recipient, channel: Channel) -> str | None:
    if channel is Channel.EMAIL:
        return recipient.email
    if channel is Channel.SMS:
        return recipient.phone
    return None


async def fan_out(
    db: AsyncSession,
    recipients: Sequence[Recipient],
    channels: Iterable[Channel],
    content: Content,
    context: dict[str, Any],
    *,
    event_key: str | None = None,
    batch_id: str | None = None,
    scheduled_message_id: int | None = None,
    dedupe_key: str | None = None,
    created_by_id: int | None = None,
) -> FanOutResult:
    """Render and write one ``message_logs`` row per recipient x channel (no commit).

    In-app notifications are written directly and logged as ``sent``.
    """
    result = FanOutResult(batch_id=batch_id or str(uuid.uuid4()))
    channel_list = list(dict.fromkeys(channels))
    base = {"school_name": await school_name(db), **context}

    keys: dict[tuple[int, Channel], str] = {}
    if dedupe_key:
        for i, r in enumerate(recipients):
            who = r.ref_id if r.ref_id is not None else (r.email or r.phone or i)
            for channel in channel_list:
                keys[(i, channel)] = f"{dedupe_key}:{channel.value}:{r.type.value}:{who}"[:200]
    existing = await repo.existing_dedupe_keys(db, keys.values())

    logs: list[MessageLog] = []
    for i, recipient in enumerate(recipients):
        ctx = {**base, "recipient_name": recipient.name or "", **recipient.context}
        for channel in channel_list:
            key = keys.get((i, channel))
            if key is not None and key in existing:
                result.duplicates += 1
                continue
            if key is not None:
                existing.add(key)
            log = MessageLog(
                channel=channel,
                event_key=event_key,
                batch_id=result.batch_id,
                scheduled_message_id=scheduled_message_id,
                recipient_type=recipient.type,
                recipient_ref_id=recipient.ref_id,
                recipient_user_id=recipient.user_id,
                recipient_name=(recipient.name or "")[:200] or None,
                to_address=_address(recipient, channel),
                body="",
                status=MessageStatus.QUEUED,
                attempts=0,
                dedupe_key=key,
                created_by_id=created_by_id,
            )
            try:
                _render_into(log, channel, content, ctx)
            except RenderError as exc:
                log.status = MessageStatus.FAILED
                log.error = f"Template error: {exc}"[:2000]
            if log.status is MessageStatus.QUEUED:
                if channel is Channel.IN_APP:
                    if recipient.user_id is None:
                        _skip(log, "No login account for in-app notification")
                    else:
                        db.add(
                            Notification(
                                user_id=recipient.user_id,
                                title=log.subject or "",
                                body=log.body or None,
                                link=content.link,
                                event_key=event_key,
                            )
                        )
                        log.status = MessageStatus.SENT
                        log.sent_at = utcnow()
                elif not log.to_address:
                    _skip(log, f"No {'email address' if channel is Channel.EMAIL else 'phone'}")
            logs.append(log)
    db.add_all(logs)
    await db.flush()
    for log in logs:
        if log.status is MessageStatus.QUEUED:
            result.queued_ids.append(log.id)
        elif log.status is MessageStatus.SKIPPED:
            result.skipped += 1
        elif log.status is MessageStatus.FAILED:
            result.failed += 1
        else:
            result.in_app += 1
    return result


def _skip(log: MessageLog, reason: str) -> None:
    log.status = MessageStatus.SKIPPED
    log.error = reason


def _render_into(log: MessageLog, channel: Channel, content: Content, ctx: dict[str, Any]) -> None:
    if channel is Channel.EMAIL:
        if content.email is None:
            raise RenderError("No email template")
        email = render_email(content.email.subject or "", content.email.body, ctx)
        log.subject, log.html_body, log.body = email.subject, email.html_body, email.text_body
    elif channel is Channel.SMS:
        if content.sms is None:
            raise RenderError("No SMS template")
        log.body = render_sms(content.sms.body, ctx)
    else:
        title_source = content.in_app_title or (content.email.subject if content.email else "")
        log.subject = render_sms(title_source or "", ctx)[:255]
        log.body = render_sms(content.sms.body, ctx) if content.sms else ""


# --- Dispatch / delivery ----------------------------------------------------------------------


@lru_cache
def _default_queue() -> JobQueue:
    return create_queue(get_settings())


async def dispatch(db: AsyncSession, log_ids: Sequence[int], queue: JobQueue | None) -> None:
    """Hand queued logs to the worker. With the inline queue (tests, tiny setups) they are
    delivered right away in the caller's session."""
    if not log_ids:
        return
    queue = queue or _default_queue()
    if isinstance(queue, InlineQueue):
        await deliver_logs(db, log_ids)
        return
    for start in range(0, len(log_ids), DELIVERY_CHUNK):
        chunk = list(log_ids[start : start + DELIVERY_CHUNK])
        try:
            await queue.enqueue(DELIVERY_JOB, log_ids=chunk)
        except Exception:  # Redis down: the dispatcher cron re-enqueues stale rows
            logger.exception("message_enqueue_failed", count=len(chunk))


async def deliver_logs(db: AsyncSession, log_ids: Sequence[int]) -> None:
    """Send each queued log once (row lock + status check make retries idempotent)."""
    for log_id in log_ids:
        log = await repo.lock_queued_log(db, log_id)
        if log is None:  # already sent/failed, or being sent by another worker
            continue
        log.attempts += 1
        try:
            if log.channel is Channel.EMAIL:
                await get_email_sender().send(
                    EmailMessage(
                        to=[log.to_address or ""],
                        subject=log.subject or "",
                        text_body=log.body,
                        html_body=log.html_body,
                    )
                )
            elif log.channel is Channel.SMS:
                provider_id = await get_sms_sender().send(
                    SmsMessage(to=log.to_address or "", body=log.body)
                )
                log.provider_message_id = provider_id
            log.status = MessageStatus.SENT
            log.sent_at = utcnow()
            log.error = None
        except Exception as exc:
            logger.warning("message_delivery_failed", log_id=log.id, error=str(exc)[:300])
            log.status = MessageStatus.FAILED
            log.error = str(exc)[:2000] or type(exc).__name__
        await db.commit()


# --- notify() -----------------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class NotifyResult:
    batch_id: str
    queued: int
    skipped: int
    failed: int
    in_app: int
    duplicates: int
    channels: tuple[str, ...]


async def _prepare(
    db: AsyncSession,
    event_key: str,
    recipients: Sequence[Recipient],
    context: dict[str, Any],
    channels: Iterable[str | Channel] | None,
    *,
    dedupe_key: str | None,
    link: str | None,
    actor_id: int | None,
    force: bool,
) -> tuple[FanOutResult | None, tuple[str, ...]]:
    """Resolve settings/templates and write the logs (no commit, no dispatch)."""
    event = get_event(event_key)
    if event is None:
        raise LookupError(f"Unknown notification event '{event_key}'")
    requested = [Channel(c) for c in channels] if channels is not None else list(Channel)
    settings = await effective_settings(db, event)
    active = [c for c in requested if force or settings.channel_enabled(c)]
    targets = [r for r in recipients if force or settings.accepts(r.type)]
    names = tuple(c.value for c in active)
    if not active or not targets:
        return None, names
    content = Content(
        email=await effective_template(db, event, TemplateChannel.EMAIL),
        sms=await effective_template(db, event, TemplateChannel.SMS),
        link=link,
    )
    result = await fan_out(
        db,
        targets,
        active,
        content,
        context,
        event_key=event.key,
        dedupe_key=dedupe_key,
        created_by_id=actor_id,
    )
    return result, names


def _result(result: FanOutResult | None, names: tuple[str, ...]) -> NotifyResult:
    if result is None:
        return NotifyResult("", 0, 0, 0, 0, 0, names)
    return NotifyResult(
        batch_id=result.batch_id,
        queued=result.queued,
        skipped=result.skipped,
        failed=result.failed,
        in_app=result.in_app,
        duplicates=result.duplicates,
        channels=names,
    )


async def notify(
    db: AsyncSession,
    event_key: str,
    recipients: Sequence[Recipient],
    context: dict[str, Any],
    channels: Iterable[str | Channel] | None = None,
    *,
    queue: JobQueue | None = None,
    dedupe_key: str | None = None,
    link: str | None = None,
    actor_id: int | None = None,
    force: bool = False,
) -> NotifyResult:
    """Send the event's templates to ``recipients`` over the enabled channels.

    - ``channels``: subset of ``email``/``sms``/``in_app`` (default: every channel). Only
      channels enabled in Notification Settings are used unless ``force=True`` (explicit
      admin actions such as "send login credentials").
    - Recipients whose type is switched off for the event (student/guardian/staff flags)
      are dropped unless ``force=True``.
    - ``dedupe_key`` makes the call idempotent per recipient x channel.
    - Commits the session, then dispatches delivery.
    """
    result, names = await _prepare(
        db,
        event_key,
        recipients,
        context,
        channels,
        dedupe_key=dedupe_key,
        link=link,
        actor_id=actor_id,
        force=force,
    )
    if result is None:
        return _result(None, names)
    await db.commit()
    await dispatch(db, result.queued_ids, queue)
    return _result(result, names)


RecipientSource = Sequence[Recipient] | Callable[[], Awaitable[Sequence[Recipient]]]


async def notify_safely(
    db: AsyncSession,
    event_key: str,
    recipients: RecipientSource,
    context: dict[str, Any],
    channels: Iterable[str | Channel] | None = None,
    *,
    queue: JobQueue | None = None,
    dedupe_key: str | None = None,
    link: str | None = None,
    actor_id: int | None = None,
    force: bool = False,
) -> NotifyResult | None:
    """``notify()`` for business hooks: call it **after** your own ``commit()``.

    Never raises. Recipient resolution, rendering and the message-log writes run inside a
    SAVEPOINT, so a failure (a bad template, a dedupe race, a missing row...) only rolls back
    the notification rows and leaves the caller's (already committed) objects loaded and
    usable. Returns ``None`` on failure (logged as ``notify_failed``).
    """
    try:
        async with db.begin_nested():
            resolved = await recipients() if callable(recipients) else recipients
            result, names = await _prepare(
                db,
                event_key,
                resolved,
                context,
                channels,
                dedupe_key=dedupe_key,
                link=link,
                actor_id=actor_id,
                force=force,
            )
        await db.commit()
    except Exception:
        logger.exception("notify_failed", event_key=event_key, dedupe_key=dedupe_key)
        await _recover(db, event_key)
        return None
    if result is None:
        return _result(None, names)
    try:
        await dispatch(db, result.queued_ids, queue)
    except Exception:  # delivery is retried by the dispatcher cron / resend
        logger.exception("notify_dispatch_failed", event_key=event_key)
    return _result(result, names)


async def _recover(db: AsyncSession, label: str) -> None:
    """Roll back only when the session is unusable (a failed flush/commit). A failure inside
    a SAVEPOINT has already been rolled back to it, and a full rollback would expire every
    object the caller still holds."""
    try:
        if not db.is_active:
            await db.rollback()
    except Exception:  # pragma: no cover - connection already gone
        logger.exception("notify_rollback_failed", label=label)


def notification_hook[**P](
    label: str,
) -> Callable[[Callable[P, Awaitable[None]]], Callable[P, Awaitable[None]]]:
    """Decorator for a module's post-commit notification hook (``async def ...(db, ...)``,
    the session first): any exception is logged and swallowed.

    Rules for hook bodies: run your reads inside ``async with db.begin_nested():`` (a failed
    query then only rolls back to that SAVEPOINT and the caller's loaded objects stay
    usable), and send through ``notify_safely`` (which commits). Call hooks after your own
    commit, ideally after building the response."""

    def decorator(fn: Callable[P, Awaitable[None]]) -> Callable[P, Awaitable[None]]:
        @functools.wraps(fn)
        async def wrapper(*args: P.args, **kwargs: P.kwargs) -> None:
            try:
                await fn(*args, **kwargs)
            except Exception:
                logger.exception("notification_hook_failed", hook=label)
                db = args[0] if args else kwargs.get("db")
                if isinstance(db, AsyncSession):
                    await _recover(db, label)

        return wrapper

    return decorator
