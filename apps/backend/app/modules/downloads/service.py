"""Download center: content types, contents, shares, public links, audience lookups.

Rules (docs/23 §3; fixes PUB-03 and the "per-share random token" follow-up in fixes/02):
- content is either a validated upload (``POST /downloads/uploads``, by the actor) or an
  http(s) link; content that belongs to a live share cannot be deleted (409 ``in_use``);
- a share has 1..50 contents and 1..100 audiences (all students, all parents, a staff role,
  a class-section, a student) and a date window ``share_date .. valid_until``;
- public links use a random per-share token (256 bits) that is returned once and stored only
  as its SHA-256 hash, with a mandatory expiry (at most a year); the public endpoint checks
  the hash, the link expiry, the share window and that the share is not deleted, and answers
  404 for every failure. Regenerating replaces the old token; revoking removes it.
"""

from __future__ import annotations

from collections.abc import Iterable
from datetime import UTC, date, timedelta
from typing import Any
from urllib.parse import urlsplit

from fastapi import UploadFile
from sqlalchemy import Select, and_, exists, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import audit
from app.core.config import get_settings
from app.core.db import utcnow
from app.core.deps import CurrentUser
from app.core.errors import Conflict, NotFound, ValidationFailed
from app.core.pagination import Page, PageParams, apply_sort, like_pattern, paginate
from app.core.security import generate_opaque_token, hash_token
from app.core.storage import FileKind, Storage
from app.modules.communications.sanitizer import sanitize_html
from app.modules.core_academics.models import ClassSection
from app.modules.core_students.models import Enrollment, Student
from app.modules.downloads.models import (
    DownloadAudienceKind,
    DownloadContent,
    DownloadContentType,
    DownloadShare,
    DownloadShareAudience,
    DownloadShareContent,
)
from app.modules.downloads.schemas import (
    AudienceInput,
    AudienceRead,
    ContentCreate,
    ContentRead,
    ContentTypeCreate,
    ContentTypeRead,
    ContentTypeRef,
    ContentTypeUpdate,
    DownloadFileRead,
    PublicLinkCreate,
    PublicLinkRead,
    PublicShareRead,
    RoleOption,
    ShareCreate,
    SharedContentRead,
    SharedItemRead,
    ShareRead,
    ShareState,
    StudentOption,
)
from app.modules.files import service as file_service
from app.modules.files.models import StoredFile
from app.modules.homework.common import today, user_names
from app.modules.roles.models import Role

UPLOAD_CATEGORY = "download_content"
PUBLIC_LINK_MAX_DAYS = 365
TYPE_SORT = {"name": DownloadContentType.name, "id": DownloadContentType.id}
CONTENT_SORT = {
    "title": DownloadContent.title,
    "created_at": DownloadContent.created_at,
    "id": DownloadContent.id,
}
SHARE_SORT = {
    "title": DownloadShare.title,
    "share_date": DownloadShare.share_date,
    "valid_until": DownloadShare.valid_until,
    "created_at": DownloadShare.created_at,
    "id": DownloadShare.id,
}


# =========================================================================================
# Content types
# =========================================================================================


async def _type_reads(db: AsyncSession, rows: list[DownloadContentType]) -> list[ContentTypeRead]:
    ids = [r.id for r in rows]
    counts: dict[int, int] = {}
    if ids:
        stmt = (
            select(DownloadContent.content_type_id, func.count())
            .where(DownloadContent.content_type_id.in_(ids), DownloadContent.deleted_at.is_(None))
            .group_by(DownloadContent.content_type_id)
        )
        counts = {tid: int(n) for tid, n in (await db.execute(stmt)).all()}
    return [
        ContentTypeRead(
            id=r.id,
            name=r.name,
            description=r.description,
            is_active=r.is_active,
            contents_count=counts.get(r.id, 0),
            created_at=r.created_at,
            updated_at=r.updated_at,
        )
        for r in rows
    ]


async def list_types(
    db: AsyncSession, params: PageParams, is_active: bool | None
) -> Page[ContentTypeRead]:
    stmt = select(DownloadContentType).where(DownloadContentType.deleted_at.is_(None))
    if params.search:
        stmt = stmt.where(DownloadContentType.name.ilike(like_pattern(params.search), escape="\\"))
    if is_active is not None:
        stmt = stmt.where(DownloadContentType.is_active.is_(is_active))
    stmt = apply_sort(stmt, params.sort or "name", TYPE_SORT, [DownloadContentType.id])
    rows, total = await paginate(db, stmt, params)
    return Page[ContentTypeRead](
        items=await _type_reads(db, rows), total=total, page=params.page, size=params.size
    )


async def _type_or_404(db: AsyncSession, type_id: int) -> DownloadContentType:
    row = await db.get(DownloadContentType, type_id)
    if row is None or row.deleted_at is not None:
        raise NotFound("Content type not found")
    return row


async def read_type(db: AsyncSession, type_id: int) -> ContentTypeRead:
    return (await _type_reads(db, [await _type_or_404(db, type_id)]))[0]


async def _type_name_taken(db: AsyncSession, name: str, exclude_id: int | None = None) -> bool:
    stmt = select(DownloadContentType.id).where(
        DownloadContentType.deleted_at.is_(None),
        func.lower(DownloadContentType.name) == name.lower(),
    )
    if exclude_id is not None:
        stmt = stmt.where(DownloadContentType.id != exclude_id)
    return (await db.execute(stmt.limit(1))).first() is not None


async def create_type(
    db: AsyncSession, actor: CurrentUser, data: ContentTypeCreate
) -> ContentTypeRead:
    if await _type_name_taken(db, data.name):
        raise Conflict("A content type with this name exists", code="name_taken")
    row = DownloadContentType(**data.model_dump())
    db.add(row)
    await db.flush()
    await audit.record(db, actor, "create", "content_type", row.id, data.model_dump())
    await db.commit()
    return await read_type(db, row.id)


async def update_type(
    db: AsyncSession, actor: CurrentUser, type_id: int, data: ContentTypeUpdate
) -> ContentTypeRead:
    row = await _type_or_404(db, type_id)
    changes = data.model_dump(exclude_unset=True)
    if changes.get("name") and await _type_name_taken(db, changes["name"], exclude_id=row.id):
        raise Conflict("A content type with this name exists", code="name_taken")
    fields = ["name", "description", "is_active"]
    before = audit.snapshot(row, fields)
    for key, value in changes.items():
        if value is not None or key == "description":
            setattr(row, key, value)
    await audit.record(
        db, actor, "update", "content_type", row.id, audit.diff(before, audit.snapshot(row, fields))
    )
    await db.commit()
    return await read_type(db, row.id)


async def delete_type(db: AsyncSession, actor: CurrentUser, type_id: int) -> None:
    row = await _type_or_404(db, type_id)
    used = select(DownloadContent.id).where(
        DownloadContent.content_type_id == row.id, DownloadContent.deleted_at.is_(None)
    )
    if (await db.execute(used.limit(1))).first() is not None:
        raise Conflict("This content type is used by uploaded content", code="in_use")
    row.soft_delete()
    await audit.record(db, actor, "delete", "content_type", row.id, {"name": row.name})
    await db.commit()


# =========================================================================================
# Contents
# =========================================================================================


def _file_read(stored: StoredFile) -> DownloadFileRead:
    return DownloadFileRead(
        file_id=stored.id,
        original_name=stored.original_name,
        content_type=stored.content_type,
        size_bytes=stored.size_bytes,
    )


async def content_reads(db: AsyncSession, rows: list[DownloadContent]) -> list[ContentRead]:
    ids = [r.id for r in rows]
    shares: dict[int, int] = {}
    if ids:
        stmt = (
            select(DownloadShareContent.content_id, func.count())
            .join(DownloadShare, DownloadShare.id == DownloadShareContent.share_id)
            .where(DownloadShareContent.content_id.in_(ids), DownloadShare.deleted_at.is_(None))
            .group_by(DownloadShareContent.content_id)
        )
        shares = {cid: int(n) for cid, n in (await db.execute(stmt)).all()}
    names = await user_names(db, (r.uploaded_by_id for r in rows))
    return [
        ContentRead(
            id=r.id,
            title=r.title,
            content_type=ContentTypeRef(id=r.content_type.id, name=r.content_type.name),
            description=r.description,
            kind="file" if r.file_id is not None else "link",
            file=_file_read(r.file) if r.file is not None else None,
            external_url=r.external_url,
            uploaded_by_name=names.get(r.uploaded_by_id) if r.uploaded_by_id else None,
            shares_count=shares.get(r.id, 0),
            created_at=r.created_at,
        )
        for r in rows
    ]


async def list_contents(
    db: AsyncSession,
    params: PageParams,
    *,
    content_type_id: int | None,
    kind: str | None,
) -> Page[ContentRead]:
    stmt = select(DownloadContent).where(DownloadContent.deleted_at.is_(None))
    if params.search:
        stmt = stmt.where(DownloadContent.title.ilike(like_pattern(params.search), escape="\\"))
    if content_type_id is not None:
        stmt = stmt.where(DownloadContent.content_type_id == content_type_id)
    if kind == "file":
        stmt = stmt.where(DownloadContent.file_id.is_not(None))
    elif kind == "link":
        stmt = stmt.where(DownloadContent.external_url.is_not(None))
    stmt = apply_sort(stmt, params.sort or "-created_at", CONTENT_SORT, [DownloadContent.id.desc()])
    rows, total = await paginate(db, stmt, params)
    return Page[ContentRead](
        items=await content_reads(db, rows), total=total, page=params.page, size=params.size
    )


async def content_or_404(db: AsyncSession, content_id: int) -> DownloadContent:
    row = await db.get(DownloadContent, content_id)
    if row is None or row.deleted_at is not None:
        raise NotFound("Content not found")
    return row


async def read_content(db: AsyncSession, content_id: int) -> ContentRead:
    return (await content_reads(db, [await content_or_404(db, content_id)]))[0]


def check_link(value: str) -> str:
    url = value.strip()
    parts = urlsplit(url)
    if parts.scheme.lower() not in {"http", "https"} or not parts.hostname or parts.username:
        message = "Enter a full http(s) link"
        raise ValidationFailed(message, details={"external_url": message})
    return url


async def upload(
    db: AsyncSession, storage: Storage, actor: CurrentUser, file: UploadFile
) -> DownloadFileRead:
    stored = await file_service.save_upload(
        db, storage, actor, file, kind=FileKind.ANY, category=UPLOAD_CATEGORY
    )
    await db.commit()
    return _file_read(stored)


async def create_content(db: AsyncSession, actor: CurrentUser, data: ContentCreate) -> ContentRead:
    content_type = await db.get(DownloadContentType, data.content_type_id)
    if content_type is None or content_type.deleted_at is not None or not content_type.is_active:
        message = "Unknown or inactive content type"
        raise ValidationFailed(message, details={"content_type_id": message})
    external_url = check_link(data.external_url) if data.external_url else None
    if data.file_id is not None:
        stored = await db.get(StoredFile, data.file_id)
        taken = (
            await db.execute(
                select(DownloadContent.id).where(DownloadContent.file_id == data.file_id).limit(1)
            )
        ).first()
        if (
            stored is None
            or stored.deleted_at is not None
            or stored.category != UPLOAD_CATEGORY
            or (stored.uploaded_by_id != actor.id and not actor.is_superadmin)
            or taken is not None
        ):
            message = "Unknown file"
            raise ValidationFailed(message, details={"file_id": message})
    row = DownloadContent(
        title=data.title,
        content_type_id=content_type.id,
        description=data.description or None,
        file_id=data.file_id,
        external_url=external_url,
        uploaded_by_id=actor.id,
    )
    db.add(row)
    await db.flush()
    await db.refresh(row, attribute_names=["content_type", "file"])
    await audit.record(
        db,
        actor,
        "create",
        "content",
        row.id,
        {"title": row.title, "file_id": row.file_id, "external_url": row.external_url},
    )
    await db.commit()
    return await read_content(db, row.id)


async def delete_content(db: AsyncSession, actor: CurrentUser, content_id: int) -> None:
    row = await content_or_404(db, content_id)
    live = (
        select(DownloadShareContent.id)
        .join(DownloadShare, DownloadShare.id == DownloadShareContent.share_id)
        .where(DownloadShareContent.content_id == row.id, DownloadShare.deleted_at.is_(None))
    )
    if (await db.execute(live.limit(1))).first() is not None:
        raise Conflict("This content is part of a share; delete the share first", code="in_use")
    row.soft_delete()
    await audit.record(db, actor, "delete", "content", row.id, {"title": row.title})
    await db.commit()


def content_file(row: DownloadContent) -> StoredFile:
    if row.file is None or row.file.deleted_at is not None:
        raise NotFound("This content is a link, not a file")
    return row.file


# =========================================================================================
# Shares
# =========================================================================================


def share_state(share: DownloadShare, on: date) -> ShareState:
    if share.share_date > on:
        return "upcoming"
    if share.valid_until is not None and share.valid_until < on:
        return "expired"
    return "active"


def active_filter(on: date) -> Any:
    return and_(
        DownloadShare.deleted_at.is_(None),
        DownloadShare.share_date <= on,
        or_(DownloadShare.valid_until.is_(None), DownloadShare.valid_until >= on),
    )


async def _audience_labels(
    db: AsyncSession, audiences: Iterable[DownloadShareAudience]
) -> dict[int, str]:
    rows = list(audiences)
    role_ids = {a.role_id for a in rows if a.role_id is not None}
    cs_ids = {a.class_section_id for a in rows if a.class_section_id is not None}
    student_ids = {a.student_id for a in rows if a.student_id is not None}
    roles = (
        {
            r.id: r.name
            for r in (await db.execute(select(Role).where(Role.id.in_(role_ids)))).scalars()
        }
        if role_ids
        else {}
    )
    sections = (
        {
            c.id: c.label
            for c in (
                await db.execute(select(ClassSection).where(ClassSection.id.in_(cs_ids)))
            ).scalars()
        }
        if cs_ids
        else {}
    )
    students = (
        {
            s.id: f"{s.full_name} ({s.admission_no})"
            for s in (
                await db.execute(select(Student).where(Student.id.in_(student_ids)))
            ).scalars()
        }
        if student_ids
        else {}
    )
    labels: dict[int, str] = {}
    for a in rows:
        if a.kind is DownloadAudienceKind.ROLE:
            labels[a.id] = roles.get(a.role_id or 0, "")
        elif a.kind is DownloadAudienceKind.CLASS_SECTION:
            labels[a.id] = sections.get(a.class_section_id or 0, "")
        elif a.kind is DownloadAudienceKind.STUDENT:
            labels[a.id] = students.get(a.student_id or 0, "")
        else:
            labels[a.id] = a.kind.value
    return labels


async def share_reads(db: AsyncSession, rows: list[DownloadShare]) -> list[ShareRead]:
    on = await today(db)
    now = utcnow()
    labels = await _audience_labels(db, (a for r in rows for a in r.audiences))
    names = await user_names(db, (r.created_by_id for r in rows))
    result: list[ShareRead] = []
    for r in rows:
        contents = [link.content for link in r.contents if link.content.deleted_at is None]
        result.append(
            ShareRead(
                id=r.id,
                title=r.title,
                description=r.description,
                share_date=r.share_date,
                valid_until=r.valid_until,
                state=share_state(r, on),
                contents=await content_reads(db, contents),
                audiences=[
                    AudienceRead(
                        kind=a.kind,
                        role_id=a.role_id,
                        class_section_id=a.class_section_id,
                        student_id=a.student_id,
                        label=labels.get(a.id, ""),
                    )
                    for a in r.audiences
                ],
                public_link_active=bool(
                    r.public_token_hash and r.public_expires_at and r.public_expires_at > now
                ),
                public_expires_at=r.public_expires_at if r.public_token_hash else None,
                created_by_name=names.get(r.created_by_id) if r.created_by_id else None,
                created_at=r.created_at,
            )
        )
    return result


async def list_shares(
    db: AsyncSession, params: PageParams, state: ShareState | None
) -> Page[ShareRead]:
    on = await today(db)
    stmt = select(DownloadShare).where(DownloadShare.deleted_at.is_(None))
    if params.search:
        stmt = stmt.where(DownloadShare.title.ilike(like_pattern(params.search), escape="\\"))
    if state == "upcoming":
        stmt = stmt.where(DownloadShare.share_date > on)
    elif state == "expired":
        stmt = stmt.where(DownloadShare.valid_until < on)
    elif state == "active":
        stmt = stmt.where(active_filter(on))
    stmt = apply_sort(stmt, params.sort or "-share_date", SHARE_SORT, [DownloadShare.id.desc()])
    rows, total = await paginate(db, stmt, params)
    return Page[ShareRead](
        items=await share_reads(db, rows), total=total, page=params.page, size=params.size
    )


async def share_or_404(db: AsyncSession, share_id: int) -> DownloadShare:
    row = await db.get(DownloadShare, share_id)
    if row is None or row.deleted_at is not None:
        raise NotFound("Share not found")
    return row


async def read_share(db: AsyncSession, share_id: int) -> ShareRead:
    return (await share_reads(db, [await share_or_404(db, share_id)]))[0]


async def _check_audiences(db: AsyncSession, audiences: list[AudienceInput]) -> list[AudienceInput]:
    unique: dict[tuple[Any, ...], AudienceInput] = {}
    for a in audiences:
        unique[(a.kind, a.role_id, a.class_section_id, a.student_id)] = a
    errors: dict[str, str] = {}
    for index, a in enumerate(unique.values()):
        if a.role_id is not None:
            role = await db.get(Role, a.role_id)
            if role is None or not role.is_active:
                errors[f"audiences.{index}.role_id"] = "Unknown role"
        if (
            a.class_section_id is not None
            and await db.get(ClassSection, a.class_section_id) is None
        ):
            errors[f"audiences.{index}.class_section_id"] = "Unknown class section"
        if a.student_id is not None:
            student = await db.get(Student, a.student_id)
            if student is None or student.deleted_at is not None:
                errors[f"audiences.{index}.student_id"] = "Unknown student"
    if errors:
        raise ValidationFailed("Some audiences are invalid", details=errors)
    return list(unique.values())


async def create_share(db: AsyncSession, actor: CurrentUser, data: ShareCreate) -> ShareRead:
    if data.valid_until is not None and data.valid_until < data.share_date:
        message = "The end date must be on or after the share date"
        raise ValidationFailed(message, details={"valid_until": message})
    contents = []
    for content_id in data.content_ids:
        row = await db.get(DownloadContent, content_id)
        if row is None or row.deleted_at is not None:
            message = f"Unknown content {content_id}"
            raise ValidationFailed(message, details={"content_ids": message})
        contents.append(row)
    audiences = await _check_audiences(db, data.audiences)
    description = sanitize_html(data.description) if data.description else None
    share = DownloadShare(
        title=data.title,
        description=description or None,
        share_date=data.share_date,
        valid_until=data.valid_until,
        created_by_id=actor.id,
    )
    db.add(share)
    await db.flush()
    for row in contents:
        db.add(DownloadShareContent(share_id=share.id, content_id=row.id))
    for a in audiences:
        db.add(
            DownloadShareAudience(
                share_id=share.id,
                kind=a.kind,
                role_id=a.role_id,
                class_section_id=a.class_section_id,
                student_id=a.student_id,
            )
        )
    await db.flush()
    await db.refresh(share, attribute_names=["contents", "audiences"])
    await audit.record(
        db,
        actor,
        "create",
        "content_share",
        share.id,
        {
            "title": share.title,
            "share_date": share.share_date,
            "valid_until": share.valid_until,
            "content_ids": data.content_ids,
            "audiences": [a.model_dump(mode="json") for a in audiences],
        },
    )
    await db.commit()
    return await read_share(db, share.id)


async def delete_share(db: AsyncSession, actor: CurrentUser, share_id: int) -> None:
    share = await share_or_404(db, share_id)
    share.soft_delete()
    share.public_token_hash = None
    share.public_expires_at = None
    await audit.record(db, actor, "delete", "content_share", share.id, {"title": share.title})
    await db.commit()


def share_content(share: DownloadShare, content_id: int) -> DownloadContent:
    for link in share.contents:
        if link.content_id == content_id and link.content.deleted_at is None:
            return link.content
    raise NotFound("Content not found")


# --- Public links ----------------------------------------------------------------------------


def public_url(token: str) -> str:
    return f"{get_settings().frontend_url.rstrip('/')}/share/{token}"


async def create_public_link(
    db: AsyncSession, actor: CurrentUser, share_id: int, data: PublicLinkCreate
) -> PublicLinkRead:
    share = await share_or_404(db, share_id)
    now = utcnow()
    expires_at = data.expires_at
    if expires_at.tzinfo is None:
        expires_at = expires_at.replace(tzinfo=UTC)
    if expires_at <= now or expires_at > now + timedelta(days=PUBLIC_LINK_MAX_DAYS):
        message = f"The link must expire in the future, within {PUBLIC_LINK_MAX_DAYS} days"
        raise ValidationFailed(message, details={"expires_at": message})
    token = generate_opaque_token(32)
    share.public_token_hash = hash_token(token)
    share.public_expires_at = expires_at
    await audit.record(
        db, actor, "create_public_link", "content_share", share.id, {"expires_at": expires_at}
    )
    await db.commit()
    return PublicLinkRead(url=public_url(token), token=token, expires_at=expires_at)


async def revoke_public_link(db: AsyncSession, actor: CurrentUser, share_id: int) -> None:
    share = await share_or_404(db, share_id)
    share.public_token_hash = None
    share.public_expires_at = None
    await audit.record(db, actor, "revoke_public_link", "content_share", share.id, None)
    await db.commit()


async def public_share(db: AsyncSession, token: str) -> DownloadShare:
    """The share behind a public token, or 404 (unknown, revoked, expired, outside its dates)."""
    if not token or len(token) > 128:
        raise NotFound("Link expired or invalid")
    share = (
        await db.execute(
            select(DownloadShare).where(DownloadShare.public_token_hash == hash_token(token))
        )
    ).scalar_one_or_none()
    on = await today(db)
    if (
        share is None
        or share.deleted_at is not None
        or share.public_expires_at is None
        or share.public_expires_at <= utcnow()
        or share_state(share, on) != "active"
    ):
        raise NotFound("Link expired or invalid")
    return share


def shared_item(share: DownloadShare) -> SharedItemRead:
    return SharedItemRead(
        id=share.id,
        title=share.title,
        description=share.description,
        share_date=share.share_date,
        valid_until=share.valid_until,
        contents=[
            SharedContentRead(
                id=link.content.id,
                title=link.content.title,
                content_type_name=link.content.content_type.name,
                description=link.content.description,
                kind="file" if link.content.file_id is not None else "link",
                file_name=link.content.file.original_name if link.content.file else None,
                mime_type=link.content.file.content_type if link.content.file else None,
                size_bytes=link.content.file.size_bytes if link.content.file else None,
                external_url=link.content.external_url,
            )
            for link in share.contents
            if link.content.deleted_at is None
        ],
    )


async def read_public_share(db: AsyncSession, token: str) -> PublicShareRead:
    share = await public_share(db, token)
    assert share.public_expires_at is not None  # noqa: S101 - checked in public_share
    return PublicShareRead(**shared_item(share).model_dump(), expires_at=share.public_expires_at)


# --- Staff "shared with me" ------------------------------------------------------------------


def staff_visibility(role_id: int | None) -> Any:
    audience = select(DownloadShareAudience.id).where(
        DownloadShareAudience.share_id == DownloadShare.id,
        DownloadShareAudience.kind == DownloadAudienceKind.ROLE,
        DownloadShareAudience.role_id == (role_id or 0),
    )
    return exists(audience)


async def shared_with_me(
    db: AsyncSession, actor: CurrentUser, params: PageParams
) -> Page[SharedItemRead]:
    on = await today(db)
    stmt: Select[Any] = select(DownloadShare).where(
        active_filter(on), staff_visibility(actor.user.role_id)
    )
    stmt = apply_sort(stmt, params.sort or "-share_date", SHARE_SORT, [DownloadShare.id.desc()])
    rows, total = await paginate(db, stmt, params)
    return Page[SharedItemRead](
        items=[shared_item(r) for r in rows], total=total, page=params.page, size=params.size
    )


async def shared_with_me_content(
    db: AsyncSession, actor: CurrentUser, share_id: int, content_id: int
) -> DownloadContent:
    on = await today(db)
    stmt = select(DownloadShare).where(
        DownloadShare.id == share_id, active_filter(on), staff_visibility(actor.user.role_id)
    )
    share = (await db.execute(stmt)).scalar_one_or_none()
    if share is None:
        raise NotFound("Share not found")
    return share_content(share, content_id)


# --- Audience lookups ------------------------------------------------------------------------


async def role_options(db: AsyncSession) -> list[RoleOption]:
    stmt = select(Role).where(Role.is_active.is_(True)).order_by(Role.name)
    return [RoleOption(id=r.id, name=r.name) for r in (await db.execute(stmt)).scalars()]


async def student_options(
    db: AsyncSession, year_id: int, params: PageParams, class_section_id: int | None
) -> Page[StudentOption]:
    stmt = (
        select(Student, Enrollment)
        .outerjoin(
            Enrollment,
            and_(Enrollment.student_id == Student.id, Enrollment.academic_year_id == year_id),
        )
        .where(Student.deleted_at.is_(None), Student.is_active.is_(True))
    )
    if params.search:
        pattern = like_pattern(params.search)
        stmt = stmt.where(
            or_(
                Student.first_name.ilike(pattern, escape="\\"),
                Student.last_name.ilike(pattern, escape="\\"),
                Student.admission_no.ilike(pattern, escape="\\"),
            )
        )
    if class_section_id is not None:
        stmt = stmt.where(Enrollment.class_section_id == class_section_id)
    stmt = stmt.order_by(Student.first_name, Student.id)
    rows, total = await paginate(db, stmt, params, scalars=False)
    items: list[StudentOption] = []
    for student, enrollment in rows:
        items.append(
            StudentOption(
                id=student.id,
                full_name=student.full_name,
                admission_no=student.admission_no,
                class_section_label=enrollment.class_section.label if enrollment else None,
            )
        )
    return Page[StudentOption](items=items, total=total, page=params.page, size=params.size)
