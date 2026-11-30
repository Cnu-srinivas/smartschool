from __future__ import annotations

from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Depends, File, Query, UploadFile, status

from app.core.deps import (
    CurrentUser,
    CurrentUserDep,
    DbSession,
    require_any_permission,
    require_permission,
    require_portal_user,
    require_staff_user,
)
from app.core.pagination import Page, PageParams, page_params
from app.core.storage import FileKind, Storage, get_storage
from app.modules.communications import notices as notice_service
from app.modules.communications import service
from app.modules.communications.models import (
    Channel,
    MessageStatus,
    ScheduleStatus,
    TemplateChannel,
)
from app.modules.communications.repository import LogFilters
from app.modules.communications.schemas import (
    AudiencePreview,
    AudiencePreviewRequest,
    AudienceSearchResult,
    ClassSectionOption,
    ComposeRequest,
    ComposeResult,
    CredentialUserRead,
    EventRead,
    EventSettingsUpdate,
    EventTemplateUpdate,
    LoginCredentialsRequest,
    LoginCredentialsResult,
    MarkedCount,
    MessageLogRead,
    NoticeCreate,
    NoticeRead,
    NoticeState,
    NoticeUpdate,
    NotificationRead,
    ResendRequest,
    ResendResult,
    RoleOption,
    ScheduledMessageRead,
    ScheduledMessageUpdate,
    TemplateCreate,
    TemplatePreview,
    TemplatePreviewRequest,
    TemplateRead,
    TemplateUpdate,
    UnreadCount,
)
from app.modules.files import service as file_service
from app.modules.files.schemas import FileRead
from app.modules.users.models import UserType
from app.workers.queue import JobQueue, get_queue

router = APIRouter()
comms = APIRouter(prefix="/communications", tags=["communications"])
notices = APIRouter(prefix="/notices", tags=["notice board"])
portal = APIRouter(prefix="/portal/notices", tags=["portal", "notice board"])
inbox = APIRouter(prefix="/notifications", tags=["notifications"])

Params = Annotated[PageParams, Depends(page_params)]
QueueDep = Annotated[JobQueue, Depends(get_queue)]
Staff = Annotated[CurrentUser, Depends(require_staff_user())]
Portal = Annotated[CurrentUser, Depends(require_portal_user())]

CanViewEvents = Annotated[
    CurrentUser,
    Depends(
        require_any_permission(
            "notification_setting:view", "email_template:view", "sms_template:view"
        )
    ),
]
CanEditSettings = Annotated[
    CurrentUser, Depends(require_permission("notification_setting", "edit"))
]
CanViewAnyTemplate = Annotated[
    CurrentUser, Depends(require_any_permission("email_template:view", "sms_template:view"))
]
CanCompose = Annotated[CurrentUser, Depends(require_any_permission("email:view", "sms:view"))]
CanPickRoles = Annotated[
    CurrentUser,
    Depends(
        require_any_permission(
            "email:view", "sms:view", "notice_board:view", "notice_board:add", "notice_board:edit"
        )
    ),
]
CanSend = Annotated[CurrentUser, Depends(require_any_permission("email:add", "sms:add"))]
CanViewLogs = Annotated[CurrentUser, Depends(require_permission("email_sms_log", "view"))]
CanViewSchedule = Annotated[
    CurrentUser, Depends(require_permission("schedule_email_sms_log", "view"))
]
CanEditSchedule = Annotated[
    CurrentUser, Depends(require_permission("schedule_email_sms_log", "edit"))
]
CanViewCredentials = Annotated[
    CurrentUser, Depends(require_permission("login_credentials_send", "view"))
]
CanSendCredentials = Annotated[
    CurrentUser, Depends(require_permission("login_credentials_send", "add"))
]
CanViewNotices = Annotated[CurrentUser, Depends(require_permission("notice_board", "view"))]
CanAddNotice = Annotated[CurrentUser, Depends(require_permission("notice_board", "add"))]
CanEditNotice = Annotated[CurrentUser, Depends(require_permission("notice_board", "edit"))]
CanDeleteNotice = Annotated[CurrentUser, Depends(require_permission("notice_board", "delete"))]
CanUploadNoticeFile = Annotated[
    CurrentUser, Depends(require_any_permission("notice_board:add", "notice_board:edit"))
]

# --- Events / notification settings -----------------------------------------------------------


@comms.get("/events", response_model=list[EventRead], summary="Notification events and settings")
async def list_events(db: DbSession, _: CanViewEvents) -> list[EventRead]:
    return await service.list_events(db)


@comms.put(
    "/events/{event_key}/settings",
    response_model=EventRead,
    summary="Update an event's channel toggles and recipient flags",
)
async def update_event_settings(
    db: DbSession, actor: CanEditSettings, event_key: str, body: EventSettingsUpdate
) -> EventRead:
    return await service.update_event_settings(db, actor, event_key, body)


# --- Templates ----------------------------------------------------------------------------------


@comms.get(
    "/templates/events",
    response_model=list[TemplateRead],
    summary="Event templates of one channel (defaults included)",
)
async def list_event_templates(
    db: DbSession, actor: CanViewAnyTemplate, channel: Annotated[TemplateChannel, Query()]
) -> list[TemplateRead]:
    service.check_template_permission(actor, channel, "view")
    return await service.list_event_templates(db, channel)


@comms.get(
    "/templates/events/{event_key}/{channel}",
    response_model=TemplateRead,
    summary="Get an event template",
)
async def get_event_template(
    db: DbSession, actor: CanViewAnyTemplate, event_key: str, channel: TemplateChannel
) -> TemplateRead:
    service.check_template_permission(actor, channel, "view")
    return await service.get_event_template(db, event_key, channel)


@comms.put(
    "/templates/events/{event_key}/{channel}",
    response_model=TemplateRead,
    summary="Customise an event template",
)
async def update_event_template(
    db: DbSession,
    actor: CanViewAnyTemplate,
    event_key: str,
    channel: TemplateChannel,
    body: EventTemplateUpdate,
) -> TemplateRead:
    service.check_template_permission(actor, channel, "edit")
    return await service.update_event_template(db, actor, event_key, channel, body)


@comms.delete(
    "/templates/events/{event_key}/{channel}",
    response_model=TemplateRead,
    summary="Reset an event template to the built-in default",
)
async def reset_event_template(
    db: DbSession, actor: CanViewAnyTemplate, event_key: str, channel: TemplateChannel
) -> TemplateRead:
    service.check_template_permission(actor, channel, "edit")
    return await service.reset_event_template(db, actor, event_key, channel)


@comms.post(
    "/templates/preview",
    response_model=TemplatePreview,
    summary="Render a template with sample data",
)
async def preview_template(
    actor: CanViewAnyTemplate, body: TemplatePreviewRequest
) -> TemplatePreview:
    return service.preview_template(body)


@comms.get(
    "/templates", response_model=Page[TemplateRead], summary="List custom (reusable) templates"
)
async def list_custom_templates(
    db: DbSession,
    actor: CurrentUserDep,
    params: Params,
    channel: Annotated[TemplateChannel, Query()],
) -> Page[TemplateRead]:
    # Composers may load templates too.
    resource = "email" if channel is TemplateChannel.EMAIL else "sms"
    if not actor.has(resource, "add"):
        service.check_template_permission(actor, channel, "view")
    return await service.list_custom_templates(db, channel, params)


@comms.post(
    "/templates",
    response_model=TemplateRead,
    status_code=status.HTTP_201_CREATED,
    summary="Create a custom template",
)
async def create_custom_template(
    db: DbSession, actor: CanViewAnyTemplate, body: TemplateCreate
) -> TemplateRead:
    return await service.create_custom_template(db, actor, body)


@comms.get("/templates/{template_id}", response_model=TemplateRead, summary="Get a custom template")
async def get_custom_template(
    db: DbSession, actor: CanViewAnyTemplate, template_id: int
) -> TemplateRead:
    return await service.get_custom_template(db, actor, template_id)


@comms.patch(
    "/templates/{template_id}", response_model=TemplateRead, summary="Update a custom template"
)
async def update_custom_template(
    db: DbSession, actor: CanViewAnyTemplate, template_id: int, body: TemplateUpdate
) -> TemplateRead:
    return await service.update_custom_template(db, actor, template_id, body)


@comms.delete(
    "/templates/{template_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Delete a custom template",
)
async def delete_custom_template(
    db: DbSession, actor: CanViewAnyTemplate, template_id: int
) -> None:
    await service.delete_custom_template(db, actor, template_id)


# --- Audience & compose -------------------------------------------------------------------------


@comms.get(
    "/audience/class-sections",
    response_model=list[ClassSectionOption],
    summary="Class-sections for the audience builder",
)
async def audience_class_sections(db: DbSession, _: CanCompose) -> list[ClassSectionOption]:
    return await service.class_section_options(db)


@comms.get(
    "/audience/roles", response_model=list[RoleOption], summary="Staff roles for the audience"
)
async def audience_roles(db: DbSession, _: CanPickRoles) -> list[RoleOption]:
    return await service.role_options(db)


@comms.get(
    "/audience/search",
    response_model=list[AudienceSearchResult],
    summary="Search students, guardians and staff",
)
async def audience_search(
    db: DbSession, _: CanCompose, q: Annotated[str, Query(min_length=2, max_length=100)]
) -> list[AudienceSearchResult]:
    return await service.search_people(db, q)


@comms.post(
    "/audience/preview", response_model=AudiencePreview, summary="Count and sample recipients"
)
async def audience_preview(
    db: DbSession, _: CanCompose, body: AudiencePreviewRequest
) -> AudiencePreview:
    return await service.preview_audience(db, body.audience)


@comms.post(
    "/messages",
    response_model=ComposeResult,
    status_code=status.HTTP_202_ACCEPTED,
    summary="Send (or schedule) an email/SMS message",
)
async def compose(
    db: DbSession, actor: CanSend, queue: QueueDep, body: ComposeRequest
) -> ComposeResult:
    return await service.compose(db, queue, actor, body)


# --- Scheduled ----------------------------------------------------------------------------------


@comms.get(
    "/scheduled", response_model=Page[ScheduledMessageRead], summary="List scheduled messages"
)
async def list_scheduled(
    db: DbSession,
    _: CanViewSchedule,
    params: Params,
    status_filter: Annotated[ScheduleStatus | None, Query(alias="status")] = None,
) -> Page[ScheduledMessageRead]:
    return await service.list_scheduled(db, params, status_filter)


@comms.get(
    "/scheduled/{message_id}",
    response_model=ScheduledMessageRead,
    summary="Get a scheduled message",
)
async def get_scheduled(db: DbSession, _: CanViewSchedule, message_id: int) -> ScheduledMessageRead:
    return await service.get_scheduled(db, message_id)


@comms.patch(
    "/scheduled/{message_id}",
    response_model=ScheduledMessageRead,
    summary="Edit a scheduled message",
)
async def update_scheduled(
    db: DbSession, actor: CanEditSchedule, message_id: int, body: ScheduledMessageUpdate
) -> ScheduledMessageRead:
    return await service.update_scheduled(db, actor, message_id, body)


@comms.post(
    "/scheduled/{message_id}/cancel",
    response_model=ScheduledMessageRead,
    summary="Cancel a scheduled message",
)
async def cancel_scheduled(
    db: DbSession, actor: CanEditSchedule, message_id: int
) -> ScheduledMessageRead:
    return await service.cancel_scheduled(db, actor, message_id)


# --- Logs ---------------------------------------------------------------------------------------


@comms.get("/logs", response_model=Page[MessageLogRead], summary="Email/SMS/in-app delivery log")
async def list_logs(
    db: DbSession,
    _: CanViewLogs,
    params: Params,
    channel: Annotated[Channel | None, Query()] = None,
    status_filter: Annotated[MessageStatus | None, Query(alias="status")] = None,
    event_key: Annotated[str | None, Query(max_length=64)] = None,
    batch_id: Annotated[str | None, Query(max_length=36)] = None,
    scheduled_message_id: Annotated[int | None, Query(ge=1)] = None,
    date_from: Annotated[datetime | None, Query(description="Inclusive, ISO datetime")] = None,
    date_to: Annotated[datetime | None, Query(description="Exclusive, ISO datetime")] = None,
) -> Page[MessageLogRead]:
    filters = LogFilters(
        channel=channel,
        status=status_filter,
        event_key=event_key,
        batch_id=batch_id,
        scheduled_message_id=scheduled_message_id,
        date_from=date_from,
        date_to=date_to,
    )
    return await service.list_logs(db, params, filters)


@comms.get("/logs/{log_id}", response_model=MessageLogRead, summary="Get one log entry")
async def get_log(db: DbSession, _: CanViewLogs, log_id: int) -> MessageLogRead:
    return await service.get_log(db, log_id)


@comms.post("/logs/resend", response_model=ResendResult, summary="Resend failed messages")
async def resend(
    db: DbSession, actor: CanSend, queue: QueueDep, body: ResendRequest
) -> ResendResult:
    return await service.resend(db, queue, actor, body.log_ids)


# --- Login credentials --------------------------------------------------------------------------


@comms.get(
    "/login-credentials/users",
    response_model=Page[CredentialUserRead],
    summary="Accounts that can receive login credentials",
)
async def credential_users(
    db: DbSession,
    _: CanViewCredentials,
    params: Params,
    user_type: Annotated[UserType | None, Query()] = None,
) -> Page[CredentialUserRead]:
    return await service.list_credential_users(db, params, user_type)


@comms.post(
    "/login-credentials",
    response_model=LoginCredentialsResult,
    status_code=status.HTTP_202_ACCEPTED,
    summary="Send usernames and set-password links",
)
async def send_login_credentials(
    db: DbSession, actor: CanSendCredentials, queue: QueueDep, body: LoginCredentialsRequest
) -> LoginCredentialsResult:
    return await service.send_login_credentials(db, queue, actor, body)


# --- Notices (staff) ----------------------------------------------------------------------------


@notices.get("", response_model=Page[NoticeRead], summary="Manage notices")
async def list_notices(
    db: DbSession,
    _: CanViewNotices,
    params: Params,
    state: Annotated[NoticeState | None, Query()] = None,
) -> Page[NoticeRead]:
    return await notice_service.list_notices(db, params, state)


@notices.get("/feed", response_model=Page[NoticeRead], summary="Notices addressed to me (staff)")
async def staff_feed(db: DbSession, actor: Staff, params: Params) -> Page[NoticeRead]:
    return await notice_service.staff_feed(db, actor, params)


@notices.post(
    "/attachments",
    response_model=FileRead,
    status_code=status.HTTP_201_CREATED,
    summary="Upload a notice attachment",
)
async def upload_attachment(
    db: DbSession,
    actor: CanUploadNoticeFile,
    storage: Annotated[Storage, Depends(get_storage)],
    file: Annotated[UploadFile, File()],
) -> FileRead:
    stored = await file_service.save_upload(
        db, storage, actor, file, kind=FileKind.ANY, category="notice_attachment"
    )
    await db.commit()
    return FileRead.model_validate(stored)


@notices.post(
    "",
    response_model=NoticeRead,
    status_code=status.HTTP_201_CREATED,
    summary="Create a notice",
)
async def create_notice(
    db: DbSession, actor: CanAddNotice, queue: QueueDep, body: NoticeCreate
) -> NoticeRead:
    return await notice_service.create_notice(db, queue, actor, body)


@notices.get("/{notice_id}", response_model=NoticeRead, summary="Get a notice (management)")
async def get_notice(db: DbSession, _: CanViewNotices, notice_id: int) -> NoticeRead:
    return await notice_service.get_notice(db, notice_id)


@notices.patch("/{notice_id}", response_model=NoticeRead, summary="Update a notice")
async def update_notice(
    db: DbSession, actor: CanEditNotice, queue: QueueDep, notice_id: int, body: NoticeUpdate
) -> NoticeRead:
    return await notice_service.update_notice(db, queue, actor, notice_id, body)


@notices.delete("/{notice_id}", status_code=status.HTTP_204_NO_CONTENT, summary="Delete a notice")
async def delete_notice(db: DbSession, actor: CanDeleteNotice, notice_id: int) -> None:
    await notice_service.delete_notice(db, actor, notice_id)


@notices.get(
    "/feed/{notice_id}", response_model=NoticeRead, summary="Read a notice addressed to me"
)
async def read_staff_notice(db: DbSession, actor: Staff, notice_id: int) -> NoticeRead:
    return await notice_service.read_visible_notice(db, actor, notice_id)


@notices.post("/feed/{notice_id}/read", response_model=NoticeRead, summary="Mark a notice as read")
async def mark_staff_notice_read(db: DbSession, actor: Staff, notice_id: int) -> NoticeRead:
    return await notice_service.mark_notice_read(db, actor, notice_id)


# --- Notices (portal) ---------------------------------------------------------------------------


@portal.get("", response_model=Page[NoticeRead], summary="Notices for the student/parent")
async def portal_feed(db: DbSession, actor: Portal, params: Params) -> Page[NoticeRead]:
    return await notice_service.portal_feed(db, actor, params)


@portal.get("/{notice_id}", response_model=NoticeRead, summary="Read a notice")
async def portal_notice(db: DbSession, actor: Portal, notice_id: int) -> NoticeRead:
    return await notice_service.read_visible_notice(db, actor, notice_id)


@portal.post("/{notice_id}/read", response_model=NoticeRead, summary="Mark a notice as read")
async def portal_mark_read(db: DbSession, actor: Portal, notice_id: int) -> NoticeRead:
    return await notice_service.mark_notice_read(db, actor, notice_id)


# --- In-app notifications -----------------------------------------------------------------------


@inbox.get("", response_model=Page[NotificationRead], summary="My notifications")
async def list_notifications(
    db: DbSession,
    actor: CurrentUserDep,
    params: Params,
    unread_only: Annotated[bool, Query()] = False,
) -> Page[NotificationRead]:
    return await notice_service.list_notifications(db, actor, params, unread_only)


@inbox.get("/unread-count", response_model=UnreadCount, summary="My unread notification count")
async def unread_count(db: DbSession, actor: CurrentUserDep) -> UnreadCount:
    return await notice_service.unread_count(db, actor)


@inbox.post("/read-all", response_model=MarkedCount, summary="Mark all my notifications read")
async def mark_all_read(db: DbSession, actor: CurrentUserDep) -> MarkedCount:
    return await notice_service.mark_all_notifications_read(db, actor)


@inbox.post("/{notification_id}/read", response_model=NotificationRead, summary="Mark one as read")
async def mark_read(db: DbSession, actor: CurrentUserDep, notification_id: int) -> NotificationRead:
    return await notice_service.mark_notification_read(db, actor, notification_id)


router.include_router(comms)
router.include_router(notices)
router.include_router(portal)
router.include_router(inbox)
