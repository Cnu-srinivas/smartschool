"""Notice board and in-app notification services."""

from __future__ import annotations

from datetime import date
from typing import Any

from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import audit
from app.core.db import utcnow
from app.core.deps import CurrentUser, get_school_settings_row
from app.core.errors import NotFound, PermissionDenied, ValidationFailed
from app.core.pagination import Page, PageParams, apply_sort, paginate
from app.modules.communications import repository as repo
from app.modules.communications.models import (
    Notice,
    NoticeAttachment,
    Notification,
)
from app.modules.communications.models import (
    NoticeRead as NoticeReadRow,
)
from app.modules.communications.notify import notify
from app.modules.communications.recipients import (
    Recipient,
    dedupe,
    enrolled_student_ids,
    role_recipients,
    student_recipients,
)
from app.modules.communications.sanitizer import sanitize_html
from app.modules.communications.schemas import (
    MarkedCount,
    NoticeAttachmentRead,
    NoticeCreate,
    NoticeRead,
    NoticeState,
    NoticeUpdate,
    NotificationRead,
    UnreadCount,
)
from app.modules.files import service as file_service
from app.modules.files.models import StoredFile
from app.modules.roles.models import Role
from app.modules.settings import service as settings_service
from app.modules.users import repository as users_repo
from app.modules.users.models import User, UserType
from app.workers.queue import JobQueue

NOTICE_FIELDS = (
    "title",
    "body_html",
    "audience_all_staff",
    "audience_role_ids",
    "audience_students",
    "audience_parents",
    "publish_date",
    "expiry_date",
    "send_notification",
)
NOTICE_SORT = {
    "publish_date": Notice.publish_date,
    "title": Notice.title,
    "created_at": Notice.created_at,
}


def today() -> date:
    return utcnow().date()


def notice_state(notice: Notice, on: date) -> NoticeState:
    if notice.publish_date > on:
        return "upcoming"
    if notice.expiry_date is not None and notice.expiry_date < on:
        return "expired"
    return "active"


async def _attachments(db: AsyncSession, notice: Notice) -> list[NoticeAttachmentRead]:
    ids = [a.file_id for a in notice.attachments]
    if not ids:
        return []
    rows = {
        f.id: f
        for f in (
            await db.execute(
                select(StoredFile).where(StoredFile.id.in_(ids), StoredFile.deleted_at.is_(None))
            )
        ).scalars()
    }
    result = []
    for file_id in ids:
        file = rows.get(file_id)
        if file is None:
            continue
        url, _ = file_service.signed_url(file.id)
        result.append(
            NoticeAttachmentRead(
                file_id=file.id,
                name=file.original_name,
                content_type=file.content_type,
                size_bytes=file.size_bytes,
                url=url,
            )
        )
    return result


async def _creator_names(db: AsyncSession, notices: list[Notice]) -> dict[int, str]:
    ids = {n.created_by_id for n in notices if n.created_by_id}
    if not ids:
        return {}
    users = list((await db.execute(select(User).where(User.id.in_(ids)))).scalars())
    return await users_repo.full_names(db, users)


async def _to_reads(
    db: AsyncSession,
    notices: list[Notice],
    *,
    with_read_counts: bool = False,
    reader_id: int | None = None,
) -> list[NoticeRead]:
    on = today()
    names = await _creator_names(db, notices)
    ids = [n.id for n in notices]
    counts = await repo.read_counts(db, ids) if with_read_counts else {}
    read = await repo.read_by_user(db, reader_id, ids) if reader_id is not None else set()
    items = []
    for n in notices:
        items.append(
            NoticeRead(
                id=n.id,
                title=n.title,
                body_html=n.body_html,
                audience_all_staff=n.audience_all_staff,
                audience_role_ids=list(n.audience_role_ids or []),
                audience_students=n.audience_students,
                audience_parents=n.audience_parents,
                publish_date=n.publish_date,
                expiry_date=n.expiry_date,
                send_notification=n.send_notification,
                notified_at=n.notified_at,
                state=notice_state(n, on),
                attachments=await _attachments(db, n),
                created_by_id=n.created_by_id,
                created_by_name=names.get(n.created_by_id) if n.created_by_id else None,
                read_count=counts.get(n.id, 0) if with_read_counts else None,
                is_read=(n.id in read) if reader_id is not None else None,
                created_at=n.created_at,
                updated_at=n.updated_at,
            )
        )
    return items


# --- Staff management -------------------------------------------------------------------------


async def list_notices(
    db: AsyncSession, params: PageParams, state: NoticeState | None
) -> Page[NoticeRead]:
    stmt = repo.notices_stmt(params.search)
    on = today()
    if state == "active":
        stmt = stmt.where(repo.active_on(on))
    elif state == "upcoming":
        stmt = stmt.where(Notice.publish_date > on)
    elif state == "expired":
        stmt = stmt.where(Notice.expiry_date.is_not(None), Notice.expiry_date < on)
    stmt = apply_sort(
        stmt, params.sort, NOTICE_SORT, [Notice.publish_date.desc(), Notice.id.desc()]
    )
    rows, total = await paginate(db, stmt, params)
    return Page[NoticeRead](
        items=await _to_reads(db, rows, with_read_counts=True),
        total=total,
        page=params.page,
        size=params.size,
    )


async def _get_or_404(db: AsyncSession, notice_id: int) -> Notice:
    notice = await db.get(Notice, notice_id)
    if notice is None or notice.deleted_at is not None:
        raise NotFound("Notice not found")
    return notice


async def get_notice(db: AsyncSession, notice_id: int) -> NoticeRead:
    notice = await _get_or_404(db, notice_id)
    return (await _to_reads(db, [notice], with_read_counts=True))[0]


async def _validate_roles(db: AsyncSession, role_ids: list[int]) -> list[int]:
    ids = sorted(set(role_ids))
    if not ids:
        return []
    found = set((await db.execute(select(Role.id).where(Role.id.in_(ids)))).scalars())
    missing = sorted(set(ids) - found)
    if missing:
        raise ValidationFailed(
            "Unknown roles", details={"field": "audience_role_ids", "unknown": missing}
        )
    return ids


async def _validate_files(db: AsyncSession, actor: CurrentUser, file_ids: list[int]) -> list[int]:
    ids = list(dict.fromkeys(file_ids))
    for file_id in ids:
        file = await db.get(StoredFile, file_id)
        if file is None or file.deleted_at is not None or not file_service.can_access(actor, file):
            raise ValidationFailed(
                "Attachment not found", details={"field": "attachment_file_ids", "id": file_id}
            )
    return ids


def _ensure_audience(notice: Notice) -> None:
    if not (
        notice.audience_all_staff
        or notice.audience_role_ids
        or notice.audience_students
        or notice.audience_parents
    ):
        raise ValidationFailed(
            "Choose at least one audience", details={"field": "audience_all_staff"}
        )


async def create_notice(
    db: AsyncSession, queue: JobQueue | None, actor: CurrentUser, data: NoticeCreate
) -> NoticeRead:
    notice = Notice(
        title=data.title,
        body_html=sanitize_html(data.body_html),
        audience_all_staff=data.audience_all_staff,
        audience_role_ids=await _validate_roles(db, data.audience_role_ids),
        audience_students=data.audience_students,
        audience_parents=data.audience_parents,
        publish_date=data.publish_date,
        expiry_date=data.expiry_date,
        send_notification=data.send_notification,
        created_by_id=actor.id,
    )
    if not notice.body_html:
        raise ValidationFailed("The notice body is empty", details={"field": "body_html"})
    _ensure_audience(notice)
    files = await _validate_files(db, actor, data.attachment_file_ids)
    notice.attachments = [NoticeAttachment(file_id=f) for f in files]
    db.add(notice)
    await db.flush()
    await audit.record(
        db,
        actor,
        "create",
        "notice",
        notice.id,
        {**audit.snapshot(notice, NOTICE_FIELDS), "attachment_file_ids": files},
    )
    await db.commit()
    await notify_if_due(db, queue, notice)
    return await get_notice(db, notice.id)


async def update_notice(
    db: AsyncSession, queue: JobQueue | None, actor: CurrentUser, notice_id: int, data: NoticeUpdate
) -> NoticeRead:
    notice = await _get_or_404(db, notice_id)
    changes = data.model_dump(exclude_unset=True)
    before = audit.snapshot(notice, NOTICE_FIELDS)
    before["attachment_file_ids"] = [a.file_id for a in notice.attachments]
    for name in ("title", "body_html", "publish_date"):
        if name in changes and changes[name] is None:
            raise ValidationFailed(f"{name} cannot be empty", details={"field": name})
    if "body_html" in changes:
        changes["body_html"] = sanitize_html(changes["body_html"])
        if not changes["body_html"]:
            raise ValidationFailed("The notice body is empty", details={"field": "body_html"})
    if "audience_role_ids" in changes:
        changes["audience_role_ids"] = await _validate_roles(db, changes["audience_role_ids"] or [])
    files = changes.pop("attachment_file_ids", None)
    for name, value in changes.items():
        if value is None and name in (
            "audience_all_staff", "audience_students", "audience_parents", "send_notification"
        ):  # fmt: skip
            continue
        setattr(notice, name, value)
    if notice.expiry_date and notice.expiry_date < notice.publish_date:
        raise ValidationFailed(
            "expiry_date must be on or after publish_date", details={"field": "expiry_date"}
        )
    _ensure_audience(notice)
    if files is not None:
        wanted = await _validate_files(db, actor, files)
        keep = [a for a in notice.attachments if a.file_id in wanted]
        have = {a.file_id for a in keep}
        notice.attachments = keep + [NoticeAttachment(file_id=f) for f in wanted if f not in have]
    after = audit.snapshot(notice, NOTICE_FIELDS)
    after["attachment_file_ids"] = [a.file_id for a in notice.attachments]
    await audit.record(db, actor, "update", "notice", notice.id, audit.diff(before, after))
    await db.commit()
    await notify_if_due(db, queue, notice)
    return await get_notice(db, notice.id)


async def delete_notice(db: AsyncSession, actor: CurrentUser, notice_id: int) -> None:
    notice = await _get_or_404(db, notice_id)
    notice.soft_delete()
    await audit.record(db, actor, "delete", "notice", notice.id, {"title": notice.title})
    await db.commit()


# --- Publishing notifications -----------------------------------------------------------------


async def notice_audience(db: AsyncSession, notice: Notice) -> list[Recipient]:
    recipients: list[Recipient] = []
    if notice.audience_all_staff:
        role_ids = list((await db.execute(select(Role.id))).scalars())
        recipients += await role_recipients(db, role_ids)
    elif notice.audience_role_ids:
        recipients += await role_recipients(db, notice.audience_role_ids)
    if notice.audience_students or notice.audience_parents:
        settings_row = await get_school_settings_row(db)
        year_id = settings_row.current_academic_year_id if settings_row else None
        if year_id is not None:
            ids = await enrolled_student_ids(db, year_id)
            recipients += await student_recipients(
                db, ids, students=notice.audience_students, guardians=notice.audience_parents
            )
    return dedupe(recipients)


async def notify_if_due(db: AsyncSession, queue: JobQueue | None, notice: Notice) -> bool:
    """Fire ``notice_published`` once, when the notice is live and asked for it."""
    on = today()
    if (
        not notice.send_notification
        or notice.notified_at is not None
        or notice.deleted_at is not None
        or notice_state(notice, on) != "active"
    ):
        return False
    notice.notified_at = utcnow()
    await db.commit()
    recipients = await notice_audience(db, notice)
    await notify(
        db,
        "notice_published",
        recipients,
        {"notice_title": notice.title, "publish_date": notice.publish_date.isoformat()},
        queue=queue,
        dedupe_key=f"notice:{notice.id}",
    )
    return True


async def notify_due_notices(db: AsyncSession, queue: JobQueue | None) -> int:
    on = today()
    stmt = select(Notice).where(
        Notice.deleted_at.is_(None),
        Notice.send_notification.is_(True),
        Notice.notified_at.is_(None),
        repo.active_on(on),
    )
    count = 0
    for notice in list((await db.execute(stmt)).scalars()):
        if await notify_if_due(db, queue, notice):
            count += 1
    return count


# --- Reader views -----------------------------------------------------------------------------


def _staff_visibility(actor: CurrentUser) -> Any:
    if actor.is_superadmin:
        return None
    role_id = actor.user.role_id
    conditions = [Notice.audience_all_staff.is_(True)]
    if role_id is not None:
        conditions.append(Notice.audience_role_ids.contains([role_id]))
    return or_(*conditions)


async def _portal_visibility(db: AsyncSession, actor: CurrentUser) -> Any:
    if actor.user_type is UserType.STUDENT:
        panel, column = "student", Notice.audience_students
    else:
        panel, column = "parent", Notice.audience_parents
    row = await get_school_settings_row(db)
    if row is not None:
        modules = settings_service.effective_modules(row)
        portal = settings_service.effective_portal(row, panel)
        if not modules.get("communicate", True) or not portal.get("notice_board", True):
            raise PermissionDenied("The notice board is disabled", code="feature_disabled")
    return column.is_(True)


async def _feed(
    db: AsyncSession, actor: CurrentUser, params: PageParams, visibility: Any
) -> Page[NoticeRead]:
    stmt = repo.notices_stmt(params.search).where(repo.active_on(today()))
    if visibility is not None:
        stmt = stmt.where(visibility)
    stmt = stmt.order_by(Notice.publish_date.desc(), Notice.id.desc())
    rows, total = await paginate(db, stmt, params)
    return Page[NoticeRead](
        items=await _to_reads(db, rows, reader_id=actor.id),
        total=total,
        page=params.page,
        size=params.size,
    )


async def staff_feed(db: AsyncSession, actor: CurrentUser, params: PageParams) -> Page[NoticeRead]:
    return await _feed(db, actor, params, _staff_visibility(actor))


async def portal_feed(db: AsyncSession, actor: CurrentUser, params: PageParams) -> Page[NoticeRead]:
    return await _feed(db, actor, params, await _portal_visibility(db, actor))


async def _visible_notice(db: AsyncSession, actor: CurrentUser, notice_id: int) -> Notice:
    visibility = (
        await _portal_visibility(db, actor) if actor.is_portal_user else _staff_visibility(actor)
    )
    stmt = repo.notices_stmt(None).where(Notice.id == notice_id, repo.active_on(today()))
    if visibility is not None:
        stmt = stmt.where(visibility)
    notice = (await db.execute(stmt)).scalar_one_or_none()
    if notice is None:
        raise NotFound("Notice not found")
    return notice


async def read_visible_notice(db: AsyncSession, actor: CurrentUser, notice_id: int) -> NoticeRead:
    notice = await _visible_notice(db, actor, notice_id)
    return (await _to_reads(db, [notice], reader_id=actor.id))[0]


async def mark_notice_read(db: AsyncSession, actor: CurrentUser, notice_id: int) -> NoticeRead:
    """Read receipt (idempotent). The receipt row itself is the record of the action."""
    notice = await _visible_notice(db, actor, notice_id)
    if await repo.get_notice_read(db, notice.id, actor.id) is None:
        db.add(NoticeReadRow(notice_id=notice.id, user_id=actor.id, read_at=utcnow()))
        await db.commit()
    return (await _to_reads(db, [notice], reader_id=actor.id))[0]


# --- In-app notifications ---------------------------------------------------------------------


async def list_notifications(
    db: AsyncSession, actor: CurrentUser, params: PageParams, unread_only: bool
) -> Page[NotificationRead]:
    stmt = repo.notifications_stmt(actor.id, unread_only).order_by(
        Notification.created_at.desc(), Notification.id.desc()
    )
    rows, total = await paginate(db, stmt, params)
    return Page[NotificationRead](
        items=[NotificationRead.model_validate(r) for r in rows],
        total=total,
        page=params.page,
        size=params.size,
    )


async def unread_count(db: AsyncSession, actor: CurrentUser) -> UnreadCount:
    return UnreadCount(count=await repo.unread_count(db, actor.id))


async def mark_notification_read(
    db: AsyncSession, actor: CurrentUser, notification_id: int
) -> NotificationRead:
    row = await db.get(Notification, notification_id)
    if row is None or row.user_id != actor.id:
        raise NotFound("Notification not found")
    if row.read_at is None:
        row.read_at = utcnow()
        await db.commit()
    return NotificationRead.model_validate(row)


async def mark_all_notifications_read(db: AsyncSession, actor: CurrentUser) -> MarkedCount:
    updated = await repo.mark_all_read(db, actor.id, utcnow())
    await db.commit()
    return MarkedCount(updated=updated)
