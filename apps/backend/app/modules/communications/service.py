"""Business rules: events/templates, composing and scheduling messages, logs, credentials."""

from __future__ import annotations

import math
import uuid
from collections.abc import Sequence
from datetime import datetime, timedelta
from typing import Any

import structlog
from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import audit
from app.core.config import get_settings
from app.core.db import utcnow
from app.core.deps import CurrentUser, get_school_settings_row
from app.core.errors import Conflict, NotFound, PermissionDenied, ValidationFailed
from app.core.pagination import Page, PageParams, apply_sort, like_pattern, paginate
from app.core.security import generate_opaque_token, hash_token
from app.modules.auth import repository as auth_repo
from app.modules.auth.models import PasswordResetToken
from app.modules.communications import repository as repo
from app.modules.communications.events import (
    EVENTS,
    GLOBAL_VARIABLES,
    EventDef,
    allowed_variables,
    get_event,
    sample_context,
)
from app.modules.communications.models import (
    Channel,
    MessageLog,
    MessageStatus,
    NotificationEventSetting,
    NotificationTemplate,
    RecipientType,
    ScheduledMessage,
    ScheduleStatus,
    TemplateChannel,
)
from app.modules.communications.notify import (
    MAX_ATTEMPTS,
    Content,
    NotifyResult,
    TemplateText,
    default_settings,
    default_template,
    dispatch,
    effective_settings,
    fan_out,
    notify,
    notify_safely,
)
from app.modules.communications.recipients import (
    Recipient,
    class_section_labels,
    dedupe,
    enrolled_student_ids,
    guardian_recipients,
    role_recipients,
    staff_recipients,
    student_recipients,
    user_recipients,
)
from app.modules.communications.rendering import (
    RenderError,
    render_email,
    render_sms,
    validate_template,
)
from app.modules.communications.sanitizer import sanitize_html
from app.modules.communications.schemas import (
    Audience,
    AudiencePreview,
    AudienceSearchResult,
    ClassSectionOption,
    ComposeRequest,
    ComposeResult,
    CredentialUserRead,
    EventRead,
    EventSettingsRead,
    EventSettingsUpdate,
    EventTemplateUpdate,
    LoginCredentialsRequest,
    LoginCredentialsResult,
    MessageLogRead,
    RecipientPreview,
    ResendResult,
    RoleOption,
    ScheduledMessageRead,
    ScheduledMessageUpdate,
    TemplateCreate,
    TemplatePreview,
    TemplatePreviewRequest,
    TemplateRead,
    TemplateUpdate,
)
from app.modules.core_staff.models import Staff
from app.modules.core_students.models import Guardian, Student
from app.modules.roles.models import Role
from app.modules.users import repository as users_repo
from app.modules.users.models import User, UserType
from app.workers.queue import JobQueue

logger = structlog.get_logger(__name__)

CREDENTIAL_LINK_HOURS = 72
SCHEDULE_MIN_LEAD = timedelta(minutes=1)
SMS_SEGMENT = 160
SMS_SEGMENT_MULTIPART = 153

# --- Events & notification settings ---------------------------------------------------------


def _event_or_404(key: str) -> EventDef:
    event = get_event(key)
    if event is None:
        raise NotFound("Notification event not found", details={"event_key": key})
    return event


def _variables(event: EventDef | None) -> list[str]:
    return sorted(allowed_variables(event))


async def list_events(db: AsyncSession) -> list[EventRead]:
    return [await _event_read(db, event) for event in EVENTS]


async def _event_read(db: AsyncSession, event: EventDef) -> EventRead:
    settings = await effective_settings(db, event)
    return EventRead(
        key=event.key,
        label=event.label,
        description=event.description,
        variables=_variables(event),
        sample=sample_context(event),
        audiences=list(event.audiences),
        settings=EventSettingsRead(
            email_enabled=settings.email_enabled,
            sms_enabled=settings.sms_enabled,
            in_app_enabled=settings.in_app_enabled,
            send_to_student=settings.send_to_student,
            send_to_guardian=settings.send_to_guardian,
            send_to_staff=settings.send_to_staff,
        ),
    )


SETTING_FIELDS = (
    "email_enabled",
    "sms_enabled",
    "in_app_enabled",
    "send_to_student",
    "send_to_guardian",
    "send_to_staff",
)


async def update_event_settings(
    db: AsyncSession, actor: CurrentUser, key: str, data: EventSettingsUpdate
) -> EventRead:
    event = _event_or_404(key)
    row = await repo.event_setting(db, key)
    if row is None:
        defaults = default_settings(event)
        row = NotificationEventSetting(
            event_key=key, **{f: getattr(defaults, f) for f in SETTING_FIELDS}
        )
        db.add(row)
        await db.flush()
    changes = data.model_dump(exclude_unset=True, exclude_none=True)
    before = audit.snapshot(row, SETTING_FIELDS)
    for name, value in changes.items():
        setattr(row, name, value)
    await audit.record(
        db,
        actor,
        "update",
        "notification_setting",
        key,
        audit.diff(before, audit.snapshot(row, SETTING_FIELDS)),
    )
    await db.commit()
    return await _event_read(db, event)


# --- Templates ------------------------------------------------------------------------------


def _template_read(
    event: EventDef | None, row: NotificationTemplate | None, channel: TemplateChannel
) -> TemplateRead:
    if row is None:
        assert event is not None  # noqa: S101 - defaults exist only for events
        text = default_template(event, channel)
        return TemplateRead(
            id=None,
            channel=channel,
            event_key=event.key,
            event_label=event.label,
            name=event.label,
            subject=text.subject,
            body=text.body,
            provider_template_id=None,
            is_default=True,
            variables=_variables(event),
            updated_at=None,
        )
    return TemplateRead(
        id=row.id,
        channel=row.channel,
        event_key=row.event_key,
        event_label=event.label if event else None,
        name=event.label if event else row.name,
        subject=row.subject,
        body=row.body,
        provider_template_id=row.provider_template_id,
        is_default=False,
        variables=_variables(event),
        updated_at=row.updated_at,
    )


def check_template_permission(actor: CurrentUser, channel: TemplateChannel, action: str) -> None:
    resource = "email_template" if channel is TemplateChannel.EMAIL else "sms_template"
    if not actor.has(resource, action):
        raise PermissionDenied(details={"required": f"{resource}:{action}"})


async def list_event_templates(db: AsyncSession, channel: TemplateChannel) -> list[TemplateRead]:
    rows = await repo.event_templates(db, channel)
    return [_template_read(e, rows.get(e.key), channel) for e in EVENTS]


async def get_event_template(db: AsyncSession, key: str, channel: TemplateChannel) -> TemplateRead:
    event = _event_or_404(key)
    return _template_read(event, await repo.event_template(db, key, channel), channel)


def _validate_content(
    channel: TemplateChannel, subject: str | None, body: str, event: EventDef | None
) -> None:
    allowed = allowed_variables(event)
    if channel is TemplateChannel.EMAIL:
        if not (subject or "").strip():
            raise ValidationFailed("Subject is required", details={"field": "subject"})
        validate_template(subject or "", allowed, field="subject")
    validate_template(body, allowed, field="body")


async def update_event_template(
    db: AsyncSession,
    actor: CurrentUser,
    key: str,
    channel: TemplateChannel,
    data: EventTemplateUpdate,
) -> TemplateRead:
    event = _event_or_404(key)
    subject = data.subject if channel is TemplateChannel.EMAIL else None
    _validate_content(channel, subject, data.body, event)
    row = await repo.event_template(db, key, channel)
    fields = ("subject", "body", "provider_template_id")
    if row is None:
        row = NotificationTemplate(channel=channel, event_key=key, name=event.label, body="")
        db.add(row)
        before: dict[str, Any] = {}
    else:
        before = audit.snapshot(row, fields)
    row.subject = subject
    row.body = data.body
    row.provider_template_id = data.provider_template_id
    await db.flush()
    await audit.record(
        db,
        actor,
        "update",
        f"{channel.value}_template",
        f"{key}",
        audit.diff(before, audit.snapshot(row, fields)),
    )
    await db.commit()
    return _template_read(event, row, channel)


async def reset_event_template(
    db: AsyncSession, actor: CurrentUser, key: str, channel: TemplateChannel
) -> TemplateRead:
    event = _event_or_404(key)
    row = await repo.event_template(db, key, channel)
    if row is not None:
        row.soft_delete()
        await audit.record(db, actor, "reset", f"{channel.value}_template", key)
        await db.commit()
    return _template_read(event, None, channel)


TEMPLATE_SORT = {"name": NotificationTemplate.name, "updated_at": NotificationTemplate.updated_at}


async def list_custom_templates(
    db: AsyncSession, channel: TemplateChannel, params: PageParams
) -> Page[TemplateRead]:
    stmt = apply_sort(
        repo.custom_templates_stmt(channel, params.search),
        params.sort,
        TEMPLATE_SORT,
        [NotificationTemplate.name, NotificationTemplate.id],
    )
    rows, total = await paginate(db, stmt, params)
    return Page[TemplateRead](
        items=[_template_read(None, r, channel) for r in rows],
        total=total,
        page=params.page,
        size=params.size,
    )


async def _custom_or_404(db: AsyncSession, template_id: int) -> NotificationTemplate:
    row = await repo.get_template(db, template_id)
    if row is None or row.event_key is not None:
        raise NotFound("Template not found")
    return row


async def get_custom_template(
    db: AsyncSession, actor: CurrentUser, template_id: int
) -> TemplateRead:
    row = await _custom_or_404(db, template_id)
    check_template_permission(actor, row.channel, "view")
    return _template_read(None, row, row.channel)


async def create_custom_template(
    db: AsyncSession, actor: CurrentUser, data: TemplateCreate
) -> TemplateRead:
    check_template_permission(actor, data.channel, "add")
    subject = data.subject if data.channel is TemplateChannel.EMAIL else None
    _validate_content(data.channel, subject, data.body, None)
    row = NotificationTemplate(
        channel=data.channel,
        event_key=None,
        name=data.name,
        subject=subject,
        body=data.body,
        provider_template_id=data.provider_template_id,
    )
    db.add(row)
    await db.flush()
    await audit.record(
        db,
        actor,
        "create",
        f"{data.channel.value}_template",
        row.id,
        {"name": data.name, "subject": subject},
    )
    await db.commit()
    return _template_read(None, row, row.channel)


async def update_custom_template(
    db: AsyncSession, actor: CurrentUser, template_id: int, data: TemplateUpdate
) -> TemplateRead:
    row = await _custom_or_404(db, template_id)
    check_template_permission(actor, row.channel, "edit")
    changes = data.model_dump(exclude_unset=True)
    if row.channel is TemplateChannel.SMS:
        changes.pop("subject", None)
    fields = ("name", "subject", "body", "provider_template_id")
    before = audit.snapshot(row, fields)
    for name, value in changes.items():
        if name in ("name", "body") and value is None:
            raise ValidationFailed(f"{name} cannot be empty", details={"field": name})
        setattr(row, name, value)
    _validate_content(row.channel, row.subject, row.body, None)
    await audit.record(
        db,
        actor,
        "update",
        f"{row.channel.value}_template",
        row.id,
        audit.diff(before, audit.snapshot(row, fields)),
    )
    await db.commit()
    return _template_read(None, row, row.channel)


async def delete_custom_template(db: AsyncSession, actor: CurrentUser, template_id: int) -> None:
    row = await _custom_or_404(db, template_id)
    check_template_permission(actor, row.channel, "delete")
    row.soft_delete()
    await audit.record(db, actor, "delete", f"{row.channel.value}_template", row.id)
    await db.commit()


def sms_segments(text: str) -> int:
    if not text:
        return 0
    if len(text) <= SMS_SEGMENT:
        return 1
    return math.ceil(len(text) / SMS_SEGMENT_MULTIPART)


def preview_template(data: TemplatePreviewRequest) -> TemplatePreview:
    event: EventDef | None = None
    if data.event_key:
        event = _event_or_404(data.event_key)
    if data.channel is TemplateChannel.EMAIL:
        validate_template(data.subject or "", allowed_variables(event), field="subject")
    validate_template(data.body, allowed_variables(event), field="body")
    context = {**sample_context(event), **(data.context or {})}
    try:
        if data.channel is TemplateChannel.EMAIL:
            email = render_email(data.subject or "", data.body, context)
            return TemplatePreview(
                subject=email.subject,
                html=email.html_body,
                text=email.text_body,
                characters=len(email.text_body),
                sms_segments=None,
            )
        text = render_sms(data.body, context)
    except RenderError as exc:
        raise ValidationFailed(
            f"Template error: {exc}", code="template_render_error", details={"field": "body"}
        ) from exc
    return TemplatePreview(
        subject=None, html=None, text=text, characters=len(text), sms_segments=sms_segments(text)
    )


# --- Audience ---------------------------------------------------------------------------------


async def _current_year_id(db: AsyncSession) -> int | None:
    row = await get_school_settings_row(db)
    return row.current_academic_year_id if row else None


async def resolve_audience(db: AsyncSession, audience: Audience) -> list[Recipient]:
    """Resolve an audience spec to people *now* (used at send time for scheduled messages)."""
    recipients: list[Recipient] = []
    if audience.role_ids:
        recipients += await role_recipients(db, audience.role_ids)
    year_id = await _current_year_id(db)
    if year_id is not None and (audience.all_students or audience.all_guardians):
        ids = await enrolled_student_ids(db, year_id)
        recipients += await student_recipients(
            db, ids, students=audience.all_students, guardians=audience.all_guardians
        )
    if year_id is not None and audience.class_section_ids and audience.class_targets:
        ids = await enrolled_student_ids(db, year_id, audience.class_section_ids)
        recipients += await student_recipients(
            db,
            ids,
            students="students" in audience.class_targets,
            guardians="guardians" in audience.class_targets,
        )
    by_type: dict[str, list[int]] = {}
    for ref in audience.individuals:
        by_type.setdefault(ref.type, []).append(ref.id)
    recipients += await student_recipients(db, by_type.get("student", []), guardians=False)
    recipients += await guardian_recipients(db, by_type.get("guardian", []))
    recipients += await staff_recipients(db, by_type.get("staff", []))
    recipients += await user_recipients(db, by_type.get("user", []))
    return _dedupe_people(recipients)


def _dedupe_people(recipients: list[Recipient]) -> list[Recipient]:
    """One entry per person: guardians of several children, staff reached twice, ..."""
    unique = dedupe(recipients)
    # A composed message goes to the person, not per child: drop the per-child context.
    return [
        Recipient(
            type=r.type,
            ref_id=r.ref_id,
            name=r.name,
            email=r.email,
            phone=r.phone,
            user_id=r.user_id,
        )
        for r in unique
    ]


async def preview_audience(db: AsyncSession, audience: Audience) -> AudiencePreview:
    recipients = await resolve_audience(db, audience)
    return AudiencePreview(
        total=len(recipients),
        with_email=sum(1 for r in recipients if r.email),
        with_phone=sum(1 for r in recipients if r.phone),
        sample=[
            RecipientPreview(
                type=r.type, ref_id=r.ref_id, name=r.name, email=r.email, phone=r.phone
            )
            for r in recipients[:25]
        ],
    )


async def class_section_options(db: AsyncSession) -> list[ClassSectionOption]:
    rows = await class_section_labels(db)
    return [
        ClassSectionOption(
            id=cs.id,
            label=cs.label,
            class_id=cs.class_id,
            class_name=cs.school_class.name,
            section_name=cs.section.name,
        )
        for cs in rows
        if cs.school_class.deleted_at is None and cs.section.deleted_at is None
    ]


async def role_options(db: AsyncSession) -> list[RoleOption]:
    stmt = select(Role).where(Role.is_active.is_(True)).order_by(Role.name)
    return [RoleOption(id=r.id, name=r.name) for r in (await db.execute(stmt)).scalars()]


async def search_people(db: AsyncSession, q: str, limit: int = 20) -> list[AudienceSearchResult]:
    term = q.strip()
    if len(term) < 2:
        return []
    pattern = like_pattern(term)
    results: list[AudienceSearchResult] = []
    students = (
        await db.execute(
            select(Student)
            .where(
                Student.deleted_at.is_(None),
                or_(
                    Student.first_name.ilike(pattern, escape="\\"),
                    Student.last_name.ilike(pattern, escape="\\"),
                    Student.admission_no.ilike(pattern, escape="\\"),
                ),
            )
            .order_by(Student.first_name, Student.id)
            .limit(limit)
        )
    ).scalars()
    results += [
        AudienceSearchResult(
            type="student",
            id=s.id,
            name=s.full_name,
            description=s.admission_no,
            email=s.email,
            phone=s.mobile_no,
        )
        for s in students
    ]
    guardians = (
        await db.execute(
            select(Guardian)
            .where(
                Guardian.deleted_at.is_(None),
                or_(
                    Guardian.guardian_name.ilike(pattern, escape="\\"),
                    Guardian.father_name.ilike(pattern, escape="\\"),
                    Guardian.mother_name.ilike(pattern, escape="\\"),
                    Guardian.guardian_phone.ilike(pattern, escape="\\"),
                    Guardian.guardian_email.ilike(pattern, escape="\\"),
                ),
            )
            .order_by(Guardian.id)
            .limit(limit)
        )
    ).scalars()
    results += [
        AudienceSearchResult(
            type="guardian",
            id=g.id,
            name=g.display_name,
            description=g.guardian_relation,
            email=g.guardian_email,
            phone=g.guardian_phone or g.father_phone or g.mother_phone,
        )
        for g in guardians
    ]
    staff = (
        await db.execute(
            select(Staff)
            .where(
                Staff.deleted_at.is_(None),
                or_(
                    Staff.first_name.ilike(pattern, escape="\\"),
                    Staff.last_name.ilike(pattern, escape="\\"),
                    Staff.employee_id.ilike(pattern, escape="\\"),
                    Staff.email.ilike(pattern, escape="\\"),
                ),
            )
            .order_by(Staff.first_name, Staff.id)
            .limit(limit)
        )
    ).scalars()
    results += [
        AudienceSearchResult(
            type="staff",
            id=s.id,
            name=s.full_name,
            description=s.employee_id,
            email=s.email,
            phone=s.phone,
        )
        for s in staff
    ]
    return results


# --- Compose / send ---------------------------------------------------------------------------


def _check_channel_permissions(actor: CurrentUser, channels: list[str], action: str) -> None:
    for channel in channels:
        if not actor.has(channel, action):
            raise PermissionDenied(details={"required": f"{channel}:{action}"})


def _validate_compose(subject: str | None, email_body: str | None, sms_body: str | None) -> None:
    allowed = set(GLOBAL_VARIABLES)
    if subject:
        validate_template(subject, allowed, field="subject")
    if email_body:
        validate_template(email_body, allowed, field="email_body")
    if sms_body:
        validate_template(sms_body, allowed, field="sms_body")


def _compose_content(subject: str | None, email_body: str | None, sms_body: str | None) -> Content:
    return Content(
        email=TemplateText(subject=subject, body=email_body) if email_body else None,
        sms=TemplateText(subject=None, body=sms_body) if sms_body else None,
    )


async def compose(
    db: AsyncSession, queue: JobQueue | None, actor: CurrentUser, data: ComposeRequest
) -> ComposeResult:
    _check_channel_permissions(actor, list(data.channels), "add")
    email_body = sanitize_html(data.email_body) if data.email_body else None
    _validate_compose(data.subject, email_body, data.sms_body)
    audience = data.audience.model_dump()
    now = utcnow()
    if data.send_at is not None and data.send_at > now + SCHEDULE_MIN_LEAD:
        scheduled = ScheduledMessage(
            channels=list(data.channels),
            subject=data.subject,
            email_body=email_body if "email" in data.channels else None,
            sms_body=data.sms_body if "sms" in data.channels else None,
            audience=audience,
            send_at=data.send_at,
            status=ScheduleStatus.SCHEDULED,
            batch_id=str(uuid.uuid4()),
            recipient_count=0,
            created_by_id=actor.id,
        )
        db.add(scheduled)
        await db.flush()
        await audit.record(
            db,
            actor,
            "schedule",
            "message",
            scheduled.id,
            {"channels": data.channels, "subject": data.subject, "send_at": data.send_at},
        )
        await db.commit()
        return ComposeResult(
            batch_id=scheduled.batch_id,
            scheduled_message_id=scheduled.id,
            recipient_count=0,
            queued=0,
            skipped=0,
            failed=0,
        )
    if data.send_at is not None and data.send_at < now - timedelta(minutes=5):
        raise ValidationFailed("send_at is in the past", details={"field": "send_at"})
    recipients = await resolve_audience(db, data.audience)
    if not recipients:
        raise ValidationFailed("No recipients match this audience", code="no_recipients")
    result = await fan_out(
        db,
        recipients,
        [Channel(c) for c in data.channels],
        _compose_content(data.subject, email_body, data.sms_body),
        {},
        created_by_id=actor.id,
    )
    await audit.record(
        db,
        actor,
        "send",
        "message",
        result.batch_id,
        {
            "channels": data.channels,
            "subject": data.subject,
            "recipients": len(recipients),
            "audience": audience,
        },
    )
    await db.commit()
    await dispatch(db, result.queued_ids, queue)
    return ComposeResult(
        batch_id=result.batch_id,
        scheduled_message_id=None,
        recipient_count=len(recipients),
        queued=result.queued,
        skipped=result.skipped,
        failed=result.failed,
    )


# --- Scheduled messages -----------------------------------------------------------------------

SCHEDULE_SORT = {"send_at": ScheduledMessage.send_at, "created_at": ScheduledMessage.created_at}


async def list_scheduled(
    db: AsyncSession, params: PageParams, status: ScheduleStatus | None
) -> Page[ScheduledMessageRead]:
    stmt = apply_sort(
        repo.scheduled_stmt(status, params.search),
        params.sort,
        SCHEDULE_SORT,
        [ScheduledMessage.send_at.desc(), ScheduledMessage.id.desc()],
    )
    rows, total = await paginate(db, stmt, params)
    return Page[ScheduledMessageRead](
        items=[ScheduledMessageRead.model_validate(r) for r in rows],
        total=total,
        page=params.page,
        size=params.size,
    )


async def _scheduled_or_404(db: AsyncSession, message_id: int) -> ScheduledMessage:
    row = await db.get(ScheduledMessage, message_id, with_for_update=True)
    if row is None:
        raise NotFound("Scheduled message not found")
    return row


async def get_scheduled(db: AsyncSession, message_id: int) -> ScheduledMessageRead:
    row = await db.get(ScheduledMessage, message_id)
    if row is None:
        raise NotFound("Scheduled message not found")
    return ScheduledMessageRead.model_validate(row)


async def update_scheduled(
    db: AsyncSession, actor: CurrentUser, message_id: int, data: ScheduledMessageUpdate
) -> ScheduledMessageRead:
    row = await _scheduled_or_404(db, message_id)
    if row.status is not ScheduleStatus.SCHEDULED:
        raise Conflict("Only scheduled messages can be edited", code="not_editable")
    _check_channel_permissions(actor, row.channels, "add")
    changes = data.model_dump(exclude_unset=True)
    fields = ("subject", "email_body", "sms_body", "send_at", "audience")
    before = audit.snapshot(row, fields)
    if "send_at" in changes:
        send_at = changes["send_at"]
        if send_at is None or send_at.tzinfo is None or send_at <= utcnow():
            raise ValidationFailed(
                "send_at must be a future time with a timezone", details={"field": "send_at"}
            )
        row.send_at = send_at
    if data.audience is not None:
        if data.audience.is_empty():
            raise ValidationFailed("Audience cannot be empty", details={"field": "audience"})
        row.audience = data.audience.model_dump()
    if "subject" in changes:
        row.subject = changes["subject"]
    if "email_body" in changes and "email" in row.channels:
        row.email_body = sanitize_html(changes["email_body"] or "")
    if "sms_body" in changes and "sms" in row.channels:
        row.sms_body = changes["sms_body"]
    if "email" in row.channels and not (row.subject and row.email_body):
        raise ValidationFailed("Email subject and body are required", details={"field": "subject"})
    if "sms" in row.channels and not row.sms_body:
        raise ValidationFailed("SMS text is required", details={"field": "sms_body"})
    _validate_compose(row.subject, row.email_body, row.sms_body)
    await audit.record(
        db,
        actor,
        "update",
        "scheduled_message",
        row.id,
        audit.diff(before, audit.snapshot(row, fields)),
    )
    await db.commit()
    return ScheduledMessageRead.model_validate(row)


async def cancel_scheduled(
    db: AsyncSession, actor: CurrentUser, message_id: int
) -> ScheduledMessageRead:
    row = await _scheduled_or_404(db, message_id)
    if row.status is not ScheduleStatus.SCHEDULED:
        raise Conflict("Only scheduled messages can be cancelled", code="not_cancellable")
    row.status = ScheduleStatus.CANCELLED
    await audit.record(db, actor, "cancel", "scheduled_message", row.id)
    await db.commit()
    return ScheduledMessageRead.model_validate(row)


async def dispatch_due_messages(
    db: AsyncSession, queue: JobQueue | None, now: datetime | None = None, limit: int = 20
) -> int:
    """Send scheduled messages that are due. Safe to run concurrently and repeatedly: rows
    are locked with SKIP LOCKED and flipped to ``sent`` in the same transaction as their
    message logs, so a message is fanned out exactly once."""
    now = now or utcnow()
    processed = 0
    due = await repo.lock_due_scheduled(db, now, limit)
    for message in due:
        try:
            recipients = await resolve_audience(db, Audience.model_validate(message.audience))
            result = await fan_out(
                db,
                recipients,
                [Channel(c) for c in message.channels],
                _compose_content(message.subject, message.email_body, message.sms_body),
                {},
                batch_id=message.batch_id,
                scheduled_message_id=message.id,
                dedupe_key=f"scheduled:{message.id}",
                created_by_id=message.created_by_id,
            )
            message.recipient_count = len(recipients)
            message.status = ScheduleStatus.SENT
            queued_ids = result.queued_ids
        except Exception as exc:  # keep going with the other messages
            message.status = ScheduleStatus.FAILED
            message.error = str(exc)[:2000]
            queued_ids = []
        message.processed_at = utcnow()
        await audit.record(
            db,
            None,
            "dispatch",
            "scheduled_message",
            message.id,
            {"status": message.status, "recipients": message.recipient_count},
        )
        processed += 1
        # Commit before dispatching so the worker sees the rows.
        await db.commit()
        await dispatch(db, queued_ids, queue)
    if not due:
        await db.commit()
    return processed


async def requeue_stale(db: AsyncSession, queue: JobQueue | None, older_than: timedelta) -> int:
    """Re-dispatch logs stuck in ``queued`` (e.g. Redis was down when they were enqueued)."""
    ids = await repo.stale_queued_ids(db, utcnow() - older_than, MAX_ATTEMPTS)
    await db.commit()
    await dispatch(db, ids, queue)
    return len(ids)


# --- Logs -------------------------------------------------------------------------------------

LOG_SORT = {"created_at": MessageLog.created_at, "sent_at": MessageLog.sent_at}


async def list_logs(
    db: AsyncSession, params: PageParams, filters: repo.LogFilters
) -> Page[MessageLogRead]:
    stmt = apply_sort(
        repo.logs_stmt(filters, params.search),
        params.sort,
        LOG_SORT,
        [MessageLog.created_at.desc(), MessageLog.id.desc()],
    )
    rows, total = await paginate(db, stmt, params)
    return Page[MessageLogRead](
        items=[MessageLogRead.model_validate(r) for r in rows],
        total=total,
        page=params.page,
        size=params.size,
    )


async def get_log(db: AsyncSession, log_id: int) -> MessageLogRead:
    row = await db.get(MessageLog, log_id)
    if row is None:
        raise NotFound("Message log not found")
    return MessageLogRead.model_validate(row)


async def resend(
    db: AsyncSession, queue: JobQueue | None, actor: CurrentUser, log_ids: list[int]
) -> ResendResult:
    rows = list(
        (await db.execute(select(MessageLog).where(MessageLog.id.in_(set(log_ids))))).scalars()
    )
    if len(rows) != len(set(log_ids)):
        raise NotFound("Message log not found")
    requeue: list[MessageLog] = []
    ignored = 0
    for row in rows:
        if row.channel is Channel.IN_APP or row.status is not MessageStatus.FAILED:
            ignored += 1
            continue
        _check_channel_permissions(actor, [row.channel.value], "add")
        if not row.to_address or (row.error and row.error.startswith("Template error")):
            ignored += 1
            continue
        requeue.append(row)
    for row in requeue:
        row.status = MessageStatus.QUEUED
        row.error = None
    if requeue:
        await audit.record(
            db, actor, "resend", "message_log", None, {"log_ids": [r.id for r in requeue]}
        )
    await db.commit()
    await dispatch(db, [r.id for r in requeue], queue)
    return ResendResult(requeued=len(requeue), ignored=ignored)


# --- Login credentials ------------------------------------------------------------------------


async def list_credential_users(
    db: AsyncSession, params: PageParams, user_type: UserType | None
) -> Page[CredentialUserRead]:
    stmt = select(User).where(User.deleted_at.is_(None), User.is_active.is_(True))
    if user_type is not None:
        stmt = stmt.where(User.user_type == user_type)
    if params.search:
        pattern = like_pattern(params.search)
        stmt = stmt.where(
            or_(User.username.ilike(pattern, escape="\\"), User.email.ilike(pattern, escape="\\"))
        )
    stmt = apply_sort(
        stmt, params.sort, {"username": User.username, "last_login_at": User.last_login_at},
        [User.username, User.id],
    )  # fmt: skip
    rows, total = await paginate(db, stmt, params)
    names = await users_repo.full_names(db, rows)
    contacts = {r.user_id: r for r in await user_recipients(db, [u.id for u in rows])}
    items = []
    for user in rows:
        contact = contacts.get(user.id)
        items.append(
            CredentialUserRead(
                user_id=user.id,
                username=user.username,
                full_name=names.get(user.id, user.username),
                user_type=user.user_type.value,
                email=contact.email if contact else user.email,
                phone=contact.phone if contact else None,
                last_login_at=user.last_login_at,
            )
        )
    return Page[CredentialUserRead](items=items, total=total, page=params.page, size=params.size)


async def send_login_credentials(
    db: AsyncSession, queue: JobQueue | None, actor: CurrentUser, data: LoginCredentialsRequest
) -> LoginCredentialsResult:
    """Email/SMS each user their username and a single-use link to set a password.

    Legacy mailed plain-text passwords; here a password-reset token (72 h) is issued
    instead, so no password ever leaves the server.
    """
    ids = list(dict.fromkeys(data.user_ids))
    users = list(
        (
            await db.execute(
                select(User).where(
                    User.id.in_(ids), User.deleted_at.is_(None), User.is_active.is_(True)
                )
            )
        ).scalars()
    )
    if len(users) != len(ids):
        raise NotFound("One or more users were not found or are inactive")
    if any(u.is_superadmin for u in users) and not actor.is_superadmin:
        raise PermissionDenied("Only a super admin can send credentials to a super admin")
    recipients = {r.user_id: r for r in await user_recipients(db, ids)}
    totals = LoginCredentialsResult(users=len(users), queued=0, skipped=0, failed=0)
    for user in users:
        result = await _send_credential_link(
            db, queue, actor, user, recipients.get(user.id), list(data.channels), force=True
        )
        totals.queued += result.queued
        totals.skipped += result.skipped
        totals.failed += result.failed
    return totals


async def _issue_credential_token(
    db: AsyncSession, actor: CurrentUser, user: User, channels: list[str]
) -> dict[str, Any]:
    """Single-use set-password token (72 h) for ``user`` (no commit); returns the
    ``login_credential`` template context."""
    frontend = get_settings().frontend_url.rstrip("/")
    now = utcnow()
    await auth_repo.invalidate_reset_tokens(db, user.id, now)
    raw = generate_opaque_token(32)
    db.add(
        PasswordResetToken(
            user_id=user.id,
            token_hash=hash_token(raw),
            expires_at=now + timedelta(hours=CREDENTIAL_LINK_HOURS),
            requested_ip=None,
        )
    )
    await audit.record(db, actor, "send_login_credentials", "user", user.id, {"channels": channels})
    return {
        "username": user.username,
        "set_password_url": f"{frontend}/reset-password?token={raw}",
        "expires_hours": CREDENTIAL_LINK_HOURS,
        "login_url": f"{frontend}/login",
    }


def _credential_recipient(user: User, recipient: Recipient | None) -> Recipient:
    return recipient or Recipient(
        type=RecipientType.USER, ref_id=user.id, name=user.username, user_id=user.id
    )


async def _send_credential_link(
    db: AsyncSession,
    queue: JobQueue | None,
    actor: CurrentUser,
    user: User,
    recipient: Recipient | None,
    channels: list[str],
    *,
    force: bool,
) -> NotifyResult:
    context = await _issue_credential_token(db, actor, user, channels)
    return await notify(
        db,
        "login_credential",
        [_credential_recipient(user, recipient)],
        context,
        channels=channels,
        queue=queue,
        actor_id=actor.id,
        force=force,
    )


async def send_credential_links(
    db: AsyncSession,
    queue: JobQueue | None,
    actor: CurrentUser,
    user_ids: Sequence[int],
    channels: Sequence[str] = ("email",),
) -> dict[int, NotifyResult]:
    """For other modules (student/parent logins created by an admin with "send
    credentials"): send each account its username and a single-use set-password link,
    never the password. Call it **after** your own commit. Never raises: each user's token
    is written in a SAVEPOINT and sent through ``notify_safely``. Returns the result per
    user id (users whose send failed are missing)."""
    out: dict[int, NotifyResult] = {}
    ids = list(dict.fromkeys(user_ids))
    if not ids:
        return out
    try:
        async with db.begin_nested():
            users = list(
                (
                    await db.execute(
                        select(User).where(
                            User.id.in_(ids), User.deleted_at.is_(None), User.is_active.is_(True)
                        )
                    )
                ).scalars()
            )
            recipients = {r.user_id: r for r in await user_recipients(db, ids)}
    except Exception:
        logger.exception("credential_links_failed", user_ids=ids)
        return out
    for user in users:
        try:
            async with db.begin_nested():
                context = await _issue_credential_token(db, actor, user, list(channels))
            await db.commit()
        except Exception:
            logger.exception("credential_link_failed", user_id=user.id)
            continue
        result = await notify_safely(
            db,
            "login_credential",
            [_credential_recipient(user, recipients.get(user.id))],
            context,
            channels=list(channels),
            queue=queue,
            actor_id=actor.id,
            force=True,
        )
        if result is not None:
            out[user.id] = result
    return out
