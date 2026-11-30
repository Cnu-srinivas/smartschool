"""Alumni events: CRUD, photos and notifications to alumni contacts.

Rules (fixing legacy docs/23 §9.3 and quirk #7):
- descriptions are allowlist-sanitised HTML;
- the audience is every alumnus, or those of one pass-out year and/or class;
- notifications go through ``notify_safely`` with the ``alumni_event`` event, so the admin
  can edit the templates and the Notification Settings channel toggles are respected;
  recipients are the alumni contacts (profile email/phone, else the student's own);
- sending is idempotent per event "round": re-sending skips alumni already notified,
  ``resend=True`` starts a new round;
- events are soft deleted; photos are validated images served by signed URLs.
"""

from __future__ import annotations

from datetime import date
from typing import Any

from fastapi import UploadFile
from sqlalchemy import Select, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import audit
from app.core.db import utcnow
from app.core.deps import CurrentUser
from app.core.errors import NotFound, ValidationFailed
from app.core.pagination import Page, PageParams, apply_sort, like_pattern, paginate
from app.core.storage import Storage
from app.modules.academic_years.models import AcademicYear
from app.modules.alumni import service as alumni_service
from app.modules.alumni.models import AlumniEvent, AlumniEventPhoto
from app.modules.alumni.schemas import (
    AlumniEventCreate,
    AlumniEventNotify,
    AlumniEventNotifyResult,
    AlumniEventPhotoRead,
    AlumniEventRead,
    AlumniEventUpdate,
)
from app.modules.certificates.rendering import (
    format_date,
    save_image,
    school_date_format,
    signed_url,
)
from app.modules.communications.models import RecipientType
from app.modules.communications.notify import notify_safely
from app.modules.communications.recipients import Recipient
from app.modules.communications.sanitizer import sanitize_html
from app.modules.core_academics.models import SchoolClass
from app.workers.queue import JobQueue

EVENT_KEY = "alumni_event"
MAX_PHOTOS = 20
_AUDIT_FIELDS = (
    "title",
    "event_date",
    "end_date",
    "venue",
    "description_html",
    "pass_out_year_id",
    "class_id",
    "is_active",
)
SORT = {
    "event_date": AlumniEvent.event_date,
    "title": AlumniEvent.title,
    "created_at": AlumniEvent.created_at,
}


async def _names(
    db: AsyncSession, events: list[AlumniEvent]
) -> tuple[dict[int, str], dict[int, str]]:
    year_ids = {e.pass_out_year_id for e in events if e.pass_out_year_id}
    class_ids = {e.class_id for e in events if e.class_id}
    years: dict[int, str] = {}
    classes: dict[int, str] = {}
    if year_ids:
        rows = await db.execute(
            select(AcademicYear.id, AcademicYear.name).where(AcademicYear.id.in_(year_ids))
        )
        years = {int(r[0]): str(r[1]) for r in rows.all()}
    if class_ids:
        rows = await db.execute(
            select(SchoolClass.id, SchoolClass.name).where(SchoolClass.id.in_(class_ids))
        )
        classes = {int(r[0]): str(r[1]) for r in rows.all()}
    return years, classes


async def _photos(db: AsyncSession, event_ids: list[int]) -> dict[int, list[AlumniEventPhoto]]:
    out: dict[int, list[AlumniEventPhoto]] = {i: [] for i in event_ids}
    if not event_ids:
        return out
    rows = await db.execute(
        select(AlumniEventPhoto)
        .where(AlumniEventPhoto.event_id.in_(event_ids))
        .order_by(AlumniEventPhoto.id)
    )
    for photo in rows.scalars().all():
        out[photo.event_id].append(photo)
    return out


def _read(
    event: AlumniEvent,
    years: dict[int, str],
    classes: dict[int, str],
    photos: list[AlumniEventPhoto],
) -> AlumniEventRead:
    return AlumniEventRead(
        id=event.id,
        title=event.title,
        event_date=event.event_date,
        end_date=event.end_date,
        venue=event.venue,
        description_html=event.description_html,
        pass_out_year_id=event.pass_out_year_id,
        pass_out_year=years.get(event.pass_out_year_id) if event.pass_out_year_id else None,
        class_id=event.class_id,
        class_name=classes.get(event.class_id) if event.class_id else None,
        audience="all" if not (event.pass_out_year_id or event.class_id) else "filtered",
        is_active=event.is_active,
        notified_at=event.notified_at,
        notification_round=event.notification_round,
        photos=[
            AlumniEventPhotoRead(
                id=p.id, file_id=p.file_id, caption=p.caption, url=signed_url(p.file_id) or ""
            )
            for p in photos
        ],
        created_at=event.created_at,
        updated_at=event.updated_at,
    )


async def read_event(db: AsyncSession, event: AlumniEvent) -> AlumniEventRead:
    years, classes = await _names(db, [event])
    photos = await _photos(db, [event.id])
    return _read(event, years, classes, photos[event.id])


def _list_stmt(search: str | None, when: str | None, today: date) -> Select[Any]:
    stmt = select(AlumniEvent).where(AlumniEvent.deleted_at.is_(None))
    if when == "upcoming":
        stmt = stmt.where(or_(AlumniEvent.event_date >= today, AlumniEvent.end_date >= today))
    elif when == "past":
        stmt = stmt.where(
            AlumniEvent.event_date < today,
            or_(AlumniEvent.end_date.is_(None), AlumniEvent.end_date < today),
        )
    if search:
        pattern = like_pattern(search)
        stmt = stmt.where(
            or_(
                AlumniEvent.title.ilike(pattern, escape="\\"),
                AlumniEvent.venue.ilike(pattern, escape="\\"),
            )
        )
    return stmt


async def list_events(
    db: AsyncSession, params: PageParams, when: str | None, today: date
) -> Page[AlumniEventRead]:
    stmt = apply_sort(
        _list_stmt(params.search, when, today),
        params.sort,
        SORT,
        [AlumniEvent.event_date.desc(), AlumniEvent.id.desc()],
    )
    rows, total = await paginate(db, stmt, params)
    years, classes = await _names(db, rows)
    photos = await _photos(db, [e.id for e in rows])
    return Page[AlumniEventRead](
        items=[_read(e, years, classes, photos[e.id]) for e in rows],
        total=total,
        page=params.page,
        size=params.size,
    )


async def event_or_404(db: AsyncSession, event_id: int) -> AlumniEvent:
    event = await db.get(AlumniEvent, event_id)
    if event is None or event.deleted_at is not None:
        raise NotFound("Alumni event not found")
    return event


async def _check_refs(db: AsyncSession, values: dict[str, Any]) -> None:
    year_id = values.get("pass_out_year_id")
    if year_id is not None and await db.get(AcademicYear, year_id) is None:
        raise ValidationFailed("Unknown academic year", details={"field": "pass_out_year_id"})
    if values.get("class_id") is not None:
        school_class = await db.get(SchoolClass, values["class_id"])
        if school_class is None or school_class.deleted_at is not None:
            raise ValidationFailed("Unknown class", details={"field": "class_id"})


async def create_event(
    db: AsyncSession, actor: CurrentUser, data: AlumniEventCreate
) -> AlumniEventRead:
    values = data.model_dump()
    values["description_html"] = sanitize_html(values["description_html"] or "")
    await _check_refs(db, values)
    event = AlumniEvent(**values, created_by_id=actor.id)
    db.add(event)
    await db.flush()
    await audit.record(
        db, actor, "create", "alumni_event", event.id, audit.snapshot(event, _AUDIT_FIELDS)
    )
    await db.commit()
    return await read_event(db, event)


async def update_event(
    db: AsyncSession, actor: CurrentUser, event_id: int, data: AlumniEventUpdate
) -> AlumniEventRead:
    event = await event_or_404(db, event_id)
    changes = data.model_dump(exclude_unset=True)
    for key in ("title", "event_date", "is_active", "description_html"):
        if key in changes and changes[key] is None:
            if key == "description_html":
                changes[key] = ""
            else:
                raise ValidationFailed(f"{key} cannot be empty", details={"field": key})
    if "description_html" in changes:
        changes["description_html"] = sanitize_html(changes["description_html"])
    await _check_refs(db, changes)
    start = changes.get("event_date", event.event_date)
    end = changes.get("end_date", event.end_date)
    if end is not None and end < start:
        raise ValidationFailed(
            "end_date must be on or after event_date", details={"field": "end_date"}
        )
    before = audit.snapshot(event, _AUDIT_FIELDS)
    for key, value in changes.items():
        setattr(event, key, value)
    await db.flush()
    await audit.record(
        db,
        actor,
        "update",
        "alumni_event",
        event.id,
        audit.diff(before, audit.snapshot(event, _AUDIT_FIELDS)),
    )
    await db.commit()
    return await read_event(db, event)


async def delete_event(db: AsyncSession, actor: CurrentUser, event_id: int) -> None:
    event = await event_or_404(db, event_id)
    event.soft_delete()
    await audit.record(db, actor, "delete", "alumni_event", event.id, {"title": event.title})
    await db.commit()


async def add_photo(
    db: AsyncSession,
    storage: Storage,
    actor: CurrentUser,
    event_id: int,
    upload: UploadFile,
    caption: str | None,
) -> AlumniEventRead:
    event = await event_or_404(db, event_id)
    if len((await _photos(db, [event.id]))[event.id]) >= MAX_PHOTOS:
        raise ValidationFailed(
            f"An event can have at most {MAX_PHOTOS} photos", code="too_many_photos"
        )
    stored = await save_image(db, storage, actor, upload, "alumni_event_photo")
    photo = AlumniEventPhoto(event_id=event.id, file_id=stored.id, caption=caption or None)
    db.add(photo)
    await db.flush()
    await audit.record(db, actor, "add_photo", "alumni_event", event.id, {"photo_id": photo.id})
    await db.commit()
    return await read_event(db, event)


async def remove_photo(
    db: AsyncSession, actor: CurrentUser, event_id: int, photo_id: int
) -> AlumniEventRead:
    event = await event_or_404(db, event_id)
    photo = await db.get(AlumniEventPhoto, photo_id)
    if photo is None or photo.event_id != event.id:
        raise NotFound("Photo not found")
    await db.delete(photo)
    await audit.record(
        db,
        actor,
        "remove_photo",
        "alumni_event",
        event.id,
        {"photo_id": photo_id, "file_id": photo.file_id},
    )
    await db.commit()
    return await read_event(db, event)


async def audience(db: AsyncSession, event: AlumniEvent) -> list[Recipient]:
    stmt = alumni_service.alumni_stmt(
        pass_out_year_id=event.pass_out_year_id, class_id=event.class_id
    )
    recipients: list[Recipient] = []
    for row in (await db.execute(stmt)).all():
        item = alumni_service.to_read(row)
        recipients.append(
            Recipient(
                type=RecipientType.ADDRESS,
                ref_id=item.student_id,
                name=item.full_name,
                email=item.contact_email,
                phone=item.contact_phone,
            )
        )
    return recipients


async def notify_event(
    db: AsyncSession,
    actor: CurrentUser,
    queue: JobQueue | None,
    event_id: int,
    data: AlumniEventNotify,
) -> AlumniEventNotifyResult:
    event = await event_or_404(db, event_id)
    if not event.is_active:
        raise ValidationFailed("This event is inactive", code="event_inactive")
    if data.resend or event.notification_round == 0:
        event.notification_round += 1
    event.notified_at = utcnow()
    recipients = await audience(db, event)
    date_fmt = await school_date_format(db)
    when = format_date(event.event_date, date_fmt)
    if event.end_date and event.end_date != event.event_date:
        when = f"{when} - {format_date(event.end_date, date_fmt)}"
    await audit.record(
        db,
        actor,
        "notify",
        "alumni_event",
        event.id,
        {
            "channels": list(data.channels),
            "round": event.notification_round,
            "recipients": len(recipients),
        },
    )
    await db.commit()
    result = await notify_safely(
        db,
        EVENT_KEY,
        recipients,
        {"event_title": event.title, "event_date": when, "venue": event.venue or ""},
        list(dict.fromkeys(data.channels)),
        queue=queue,
        dedupe_key=f"alumni_event:{event.id}:{event.notification_round}",
        actor_id=actor.id,
    )
    return AlumniEventNotifyResult(
        recipients=len(recipients),
        queued=result.queued if result else 0,
        skipped=result.skipped if result else 0,
        failed=result.failed if result else len(recipients),
        duplicates=result.duplicates if result else 0,
        channels=list(result.channels) if result else [],
    )
