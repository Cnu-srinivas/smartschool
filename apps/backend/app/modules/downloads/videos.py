"""Video tutorials (legacy ``video_tutorial``): YouTube / Vimeo links per class-section.

The link is validated against the provider allowlist and normalised on the server; the
embed and thumbnail URLs are derived from the provider and video id (never taken from the
client, and no oEmbed / thumbnail download from third parties). Descriptions are sanitised.
"""

from __future__ import annotations

from typing import Any

from sqlalchemy import Select, exists, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import audit
from app.core.deps import CurrentUser
from app.core.errors import NotFound, ValidationFailed
from app.core.pagination import Page, PageParams, apply_sort, like_pattern, paginate
from app.modules.communications.sanitizer import sanitize_html
from app.modules.core_academics.models import ClassSection
from app.modules.downloads.models import DownloadVideoClassSection, DownloadVideoTutorial
from app.modules.downloads.schemas import (
    PortalVideoRead,
    VideoClassSectionRef,
    VideoCreate,
    VideoRead,
    VideoUpdate,
)
from app.modules.downloads.video_urls import (
    ParsedVideo,
    UnsupportedVideoUrl,
    VideoProvider,
    parse_video_url,
)
from app.modules.homework.common import user_names

SORTABLE = {
    "title": DownloadVideoTutorial.title,
    "created_at": DownloadVideoTutorial.created_at,
    "id": DownloadVideoTutorial.id,
}


def parse(url: str) -> ParsedVideo:
    try:
        return parse_video_url(url)
    except UnsupportedVideoUrl as exc:
        raise ValidationFailed(
            str(exc), code="unsupported_video_url", details={"video_url": str(exc)}
        ) from exc


def _derived(row: DownloadVideoTutorial) -> ParsedVideo:
    return parse_video_url(row.video_url)


async def video_reads(db: AsyncSession, rows: list[DownloadVideoTutorial]) -> list[VideoRead]:
    names = await user_names(db, (r.created_by_id for r in rows))
    result: list[VideoRead] = []
    for r in rows:
        parsed = _derived(r)
        result.append(
            VideoRead(
                id=r.id,
                title=r.title,
                provider=r.provider,
                video_id=r.video_id,
                video_url=r.video_url,
                embed_url=parsed.embed_url,
                thumbnail_url=parsed.thumbnail_url,
                description=r.description,
                class_sections=[
                    VideoClassSectionRef(id=link.class_section.id, label=link.class_section.label)
                    for link in r.class_section_links
                ],
                created_by_name=names.get(r.created_by_id) if r.created_by_id else None,
                created_at=r.created_at,
                updated_at=r.updated_at,
            )
        )
    return result


def _in_class_section(cs_id: int) -> Any:
    return exists(
        select(DownloadVideoClassSection.id).where(
            DownloadVideoClassSection.video_id == DownloadVideoTutorial.id,
            DownloadVideoClassSection.class_section_id == cs_id,
        )
    )


def list_stmt(
    *, search: str | None, class_section_id: int | None, provider: VideoProvider | None
) -> Select[Any]:
    stmt = select(DownloadVideoTutorial).where(DownloadVideoTutorial.deleted_at.is_(None))
    if search:
        stmt = stmt.where(DownloadVideoTutorial.title.ilike(like_pattern(search), escape="\\"))
    if class_section_id is not None:
        stmt = stmt.where(_in_class_section(class_section_id))
    if provider is not None:
        stmt = stmt.where(DownloadVideoTutorial.provider == provider)
    return stmt


async def list_videos(
    db: AsyncSession,
    params: PageParams,
    *,
    class_section_id: int | None,
    provider: VideoProvider | None,
) -> Page[VideoRead]:
    stmt = list_stmt(search=params.search, class_section_id=class_section_id, provider=provider)
    stmt = apply_sort(
        stmt, params.sort or "-created_at", SORTABLE, [DownloadVideoTutorial.id.desc()]
    )
    rows, total = await paginate(db, stmt, params)
    return Page[VideoRead](
        items=await video_reads(db, rows), total=total, page=params.page, size=params.size
    )


async def video_or_404(db: AsyncSession, video_id: int) -> DownloadVideoTutorial:
    row = await db.get(DownloadVideoTutorial, video_id)
    if row is None or row.deleted_at is not None:
        raise NotFound("Video tutorial not found")
    return row


async def read_video(db: AsyncSession, video_id: int) -> VideoRead:
    return (await video_reads(db, [await video_or_404(db, video_id)]))[0]


async def _check_class_sections(db: AsyncSession, ids: list[int]) -> None:
    found = set(
        (await db.execute(select(ClassSection.id).where(ClassSection.id.in_(ids)))).scalars()
    )
    missing = [i for i in ids if i not in found]
    if missing:
        message = f"Unknown class sections: {missing}"
        raise ValidationFailed(message, details={"class_section_ids": message})


async def _sync_class_sections(
    db: AsyncSession, row: DownloadVideoTutorial, wanted: list[int]
) -> None:
    current = {link.class_section_id: link for link in row.class_section_links}
    for cs_id, link in current.items():
        if cs_id not in wanted:
            await db.delete(link)
    for cs_id in wanted:
        if cs_id not in current:
            db.add(DownloadVideoClassSection(video_id=row.id, class_section_id=cs_id))
    await db.flush()
    await db.refresh(row, attribute_names=["class_section_links"])


def _description(value: str | None) -> str | None:
    return (sanitize_html(value) or None) if value else None


async def create_video(db: AsyncSession, actor: CurrentUser, data: VideoCreate) -> VideoRead:
    parsed = parse(data.video_url)
    await _check_class_sections(db, data.class_section_ids)
    row = DownloadVideoTutorial(
        title=data.title,
        provider=parsed.provider,
        video_id=parsed.video_id,
        video_url=parsed.url,
        description=_description(data.description),
        created_by_id=actor.id,
    )
    db.add(row)
    await db.flush()
    await db.refresh(row, attribute_names=["class_section_links"])
    await _sync_class_sections(db, row, data.class_section_ids)
    await audit.record(
        db,
        actor,
        "create",
        "video_tutorial",
        row.id,
        {"title": row.title, "video_url": row.video_url, "class_sections": data.class_section_ids},
    )
    await db.commit()
    return await read_video(db, row.id)


async def update_video(
    db: AsyncSession, actor: CurrentUser, video_id: int, data: VideoUpdate
) -> VideoRead:
    row = await video_or_404(db, video_id)
    changes = data.model_dump(exclude_unset=True)
    fields = ["title", "video_url"]
    before = audit.snapshot(row, fields)
    if changes.get("video_url") is not None:
        parsed = parse(changes["video_url"])
        row.provider, row.video_id, row.video_url = parsed.provider, parsed.video_id, parsed.url
    if changes.get("title") is not None:
        row.title = changes["title"]
    if "description" in changes:
        row.description = _description(changes["description"])
    diff = audit.diff(before, audit.snapshot(row, fields))
    if changes.get("class_section_ids") is not None:
        await _check_class_sections(db, changes["class_section_ids"])
        await _sync_class_sections(db, row, changes["class_section_ids"])
        diff["class_sections"] = changes["class_section_ids"]
    await audit.record(db, actor, "update", "video_tutorial", row.id, diff)
    await db.commit()
    return await read_video(db, row.id)


async def delete_video(db: AsyncSession, actor: CurrentUser, video_id: int) -> None:
    row = await video_or_404(db, video_id)
    row.soft_delete()
    await audit.record(db, actor, "delete", "video_tutorial", row.id, {"title": row.title})
    await db.commit()


async def class_section_videos(
    db: AsyncSession, cs_id: int, params: PageParams
) -> Page[PortalVideoRead]:
    stmt = list_stmt(search=params.search, class_section_id=cs_id, provider=None)
    stmt = apply_sort(
        stmt, params.sort or "-created_at", SORTABLE, [DownloadVideoTutorial.id.desc()]
    )
    rows, total = await paginate(db, stmt, params)
    items = []
    for r in rows:
        parsed = _derived(r)
        items.append(
            PortalVideoRead(
                id=r.id,
                title=r.title,
                provider=r.provider,
                video_url=r.video_url,
                embed_url=parsed.embed_url,
                thumbnail_url=parsed.thumbnail_url,
                description=r.description,
                created_at=r.created_at,
            )
        )
    return Page[PortalVideoRead](items=items, total=total, page=params.page, size=params.size)
