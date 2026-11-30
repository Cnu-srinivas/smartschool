"""Download center in the student / parent portal (``download_center`` feature).

A share is visible for the selected student when it is live today (share date reached, not
past ``valid_until``, not deleted) and targets: all students (student login) or all parents
(parent login), the student's class-section in the year, or the student individually. The
same rule guards every content download (legacy ``Content::view`` / ``download_content``
did not check the audience). Video tutorials are those of the student's class-section.
"""

from __future__ import annotations

from typing import Any

from sqlalchemy import and_, exists, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.deps import CurrentUser
from app.core.errors import NotFound
from app.core.ownership import ensure_student_access
from app.core.pagination import Page, PageParams, apply_sort, paginate
from app.modules.academic_years.models import AcademicYear
from app.modules.downloads import service, videos
from app.modules.downloads.models import (
    DownloadAudienceKind,
    DownloadContent,
    DownloadShare,
    DownloadShareAudience,
)
from app.modules.downloads.schemas import PortalVideoRead, SharedItemRead
from app.modules.homework.common import enrollment_for, today
from app.modules.portal import service as portal_service
from app.modules.users.models import UserType


async def _context(
    db: AsyncSession, current: CurrentUser, student_id: int, year: AcademicYear
) -> int | None:
    """Checks the feature and ownership; returns the student's class-section (or None)."""
    await portal_service.ensure_feature(db, current, "download_center", "download_center")
    await ensure_student_access(db, current, student_id)
    enrollment = await enrollment_for(db, student_id, year.id)
    return enrollment.class_section_id if enrollment else None


def visibility(current: CurrentUser, student_id: int, cs_id: int | None) -> Any:
    everyone = (
        DownloadAudienceKind.ALL_PARENTS
        if current.user_type is UserType.PARENT
        else DownloadAudienceKind.ALL_STUDENTS
    )
    targeted = [
        DownloadShareAudience.kind == everyone,
        and_(
            DownloadShareAudience.kind == DownloadAudienceKind.STUDENT,
            DownloadShareAudience.student_id == student_id,
        ),
    ]
    if cs_id is not None:
        targeted.append(
            and_(
                DownloadShareAudience.kind == DownloadAudienceKind.CLASS_SECTION,
                DownloadShareAudience.class_section_id == cs_id,
            )
        )
    return exists(
        select(DownloadShareAudience.id).where(
            DownloadShareAudience.share_id == DownloadShare.id, or_(*targeted)
        )
    )


async def list_shared(
    db: AsyncSession,
    current: CurrentUser,
    student_id: int,
    year: AcademicYear,
    params: PageParams,
) -> Page[SharedItemRead]:
    cs_id = await _context(db, current, student_id, year)
    on = await today(db)
    stmt = select(DownloadShare).where(
        service.active_filter(on), visibility(current, student_id, cs_id)
    )
    stmt = apply_sort(
        stmt, params.sort or "-share_date", service.SHARE_SORT, [DownloadShare.id.desc()]
    )
    rows, total = await paginate(db, stmt, params)
    return Page[SharedItemRead](
        items=[service.shared_item(r) for r in rows],
        total=total,
        page=params.page,
        size=params.size,
    )


async def shared_content(
    db: AsyncSession,
    current: CurrentUser,
    student_id: int,
    year: AcademicYear,
    share_id: int,
    content_id: int,
) -> DownloadContent:
    cs_id = await _context(db, current, student_id, year)
    on = await today(db)
    stmt = select(DownloadShare).where(
        DownloadShare.id == share_id,
        service.active_filter(on),
        visibility(current, student_id, cs_id),
    )
    share = (await db.execute(stmt)).scalar_one_or_none()
    if share is None:
        raise NotFound("Content not found")
    return service.share_content(share, content_id)


async def list_videos(
    db: AsyncSession,
    current: CurrentUser,
    student_id: int,
    year: AcademicYear,
    params: PageParams,
) -> Page[PortalVideoRead]:
    cs_id = await _context(db, current, student_id, year)
    if cs_id is None:
        return Page[PortalVideoRead](items=[], total=0, page=params.page, size=params.size)
    return await videos.class_section_videos(db, cs_id, params)
