"""Download center API: content types, contents, shares (+ public links), videos, portal.

The two ``/public/downloads/...`` endpoints are anonymous by design: they only serve a share
through its random public token (hash lookup, expiry, share window; 404 otherwise).
"""

from __future__ import annotations

from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, File, Query, UploadFile, status
from fastapi.responses import Response

from app.core.deps import (
    AcademicYearDep,
    CurrentUser,
    DbSession,
    require_any_permission,
    require_permission,
    require_portal_user,
    require_staff_user,
)
from app.core.errors import NotFound
from app.core.pagination import Page, PageParams, page_params
from app.core.storage import Storage, get_storage
from app.modules.downloads import portal_service, service, videos
from app.modules.downloads.schemas import (
    ContentCreate,
    ContentRead,
    ContentTypeCreate,
    ContentTypeRead,
    ContentTypeUpdate,
    DownloadFileRead,
    PortalVideoRead,
    PublicLinkCreate,
    PublicLinkRead,
    PublicShareRead,
    RoleOption,
    ShareCreate,
    SharedItemRead,
    ShareRead,
    ShareState,
    StudentOption,
    VideoCreate,
    VideoRead,
    VideoUpdate,
)
from app.modules.downloads.video_urls import VideoProvider
from app.modules.homework.common import stream
from app.modules.settings import service as settings_service

router = APIRouter()
staff = APIRouter(prefix="/downloads", tags=["downloads"])
public = APIRouter(prefix="/public/downloads", tags=["public", "downloads"])
portal = APIRouter(prefix="/portal/students/{student_id}", tags=["portal", "downloads"])

Params = Annotated[PageParams, Depends(page_params)]
StorageDep = Annotated[Storage, Depends(get_storage)]
OptId = Annotated[int | None, Query(ge=1)]
_BINARY: dict[int | str, dict[str, Any]] = {200: {"content": {"application/octet-stream": {}}}}


def _perm(resource: str, action: str) -> Any:
    return Annotated[CurrentUser, Depends(require_permission(resource, action))]


TypeAdd = _perm("content_type", "add")
TypeView = _perm("content_type", "view")
TypeEdit = _perm("content_type", "edit")
TypeDelete = _perm("content_type", "delete")
TypeLookup = Annotated[
    CurrentUser,
    Depends(require_any_permission("content_type:view", "content:view", "content:add")),
]
ContentView = _perm("content", "view")
ContentAdd = _perm("content", "add")
ContentDelete = _perm("content", "delete")
ContentList = Annotated[CurrentUser, Depends(require_any_permission("content:view", "content:add"))]
ContentDownload = Annotated[
    CurrentUser, Depends(require_any_permission("content:view", "content_share:view"))
]
ShareView = _perm("content_share", "view")
ShareDelete = _perm("content_share", "delete")
ShareDetail = Annotated[
    CurrentUser, Depends(require_any_permission("content_share:view", "content:add"))
]
VideoView = _perm("video_tutorial", "view")
VideoAdd = _perm("video_tutorial", "add")
VideoEdit = _perm("video_tutorial", "edit")
VideoDelete = _perm("video_tutorial", "delete")
Staff = Annotated[CurrentUser, Depends(require_staff_user())]
Portal = Annotated[CurrentUser, Depends(require_portal_user())]


# =========================================================================================
# Content types
# =========================================================================================


@staff.get("/content-types", response_model=Page[ContentTypeRead], summary="List content types")
async def list_types(
    db: DbSession, _: TypeLookup, params: Params, is_active: bool | None = None
) -> Page[ContentTypeRead]:
    return await service.list_types(db, params, is_active)


@staff.post(
    "/content-types",
    response_model=ContentTypeRead,
    status_code=status.HTTP_201_CREATED,
    summary="Create a content type",
)
async def create_type(db: DbSession, actor: TypeAdd, body: ContentTypeCreate) -> ContentTypeRead:
    return await service.create_type(db, actor, body)


@staff.get("/content-types/{type_id}", response_model=ContentTypeRead, summary="Get a content type")
async def get_type(db: DbSession, _: TypeView, type_id: int) -> ContentTypeRead:
    return await service.read_type(db, type_id)


@staff.patch(
    "/content-types/{type_id}", response_model=ContentTypeRead, summary="Update a content type"
)
async def update_type(
    db: DbSession, actor: TypeEdit, type_id: int, body: ContentTypeUpdate
) -> ContentTypeRead:
    return await service.update_type(db, actor, type_id, body)


@staff.delete(
    "/content-types/{type_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Delete an unused content type",
)
async def delete_type(db: DbSession, actor: TypeDelete, type_id: int) -> None:
    await service.delete_type(db, actor, type_id)


# =========================================================================================
# Contents
# =========================================================================================


@staff.post(
    "/uploads",
    response_model=DownloadFileRead,
    status_code=status.HTTP_201_CREATED,
    summary="Upload a file for the download center (validated); then create the content",
)
async def upload(
    db: DbSession, actor: ContentAdd, storage: StorageDep, file: Annotated[UploadFile, File()]
) -> DownloadFileRead:
    return await service.upload(db, storage, actor, file)


@staff.get("/contents", response_model=Page[ContentRead], summary="List uploaded content")
async def list_contents(
    db: DbSession,
    _: ContentList,
    params: Params,
    content_type_id: OptId = None,
    kind: Literal["file", "link"] | None = None,
) -> Page[ContentRead]:
    return await service.list_contents(db, params, content_type_id=content_type_id, kind=kind)


@staff.post(
    "/contents",
    response_model=ContentRead,
    status_code=status.HTTP_201_CREATED,
    summary="Add content (an uploaded file or a link)",
)
async def create_content(db: DbSession, actor: ContentAdd, body: ContentCreate) -> ContentRead:
    return await service.create_content(db, actor, body)


@staff.get("/contents/{content_id}", response_model=ContentRead, summary="Get content")
async def get_content(db: DbSession, _: ContentView, content_id: int) -> ContentRead:
    return await service.read_content(db, content_id)


@staff.delete(
    "/contents/{content_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Delete content that is not part of a live share",
)
async def delete_content(db: DbSession, actor: ContentDelete, content_id: int) -> None:
    await service.delete_content(db, actor, content_id)


@staff.get(
    "/contents/{content_id}/download",
    response_class=Response,
    responses=_BINARY,
    summary="Download an uploaded content file",
)
async def download_content(
    db: DbSession, _: ContentDownload, storage: StorageDep, content_id: int
) -> Response:
    row = await service.content_or_404(db, content_id)
    return await stream(storage, service.content_file(row))


# =========================================================================================
# Shares
# =========================================================================================


@staff.get(
    "/audience-options/roles", response_model=list[RoleOption], summary="Roles for audiences"
)
async def role_options(db: DbSession, _: ContentAdd) -> list[RoleOption]:
    return await service.role_options(db)


@staff.get(
    "/audience-options/students",
    response_model=Page[StudentOption],
    summary="Students for audiences (search by name / admission no)",
)
async def student_options(
    db: DbSession,
    _: ContentAdd,
    year: AcademicYearDep,
    params: Params,
    class_section_id: OptId = None,
) -> Page[StudentOption]:
    return await service.student_options(db, year.id, params, class_section_id)


@staff.get(
    "/shared-with-me",
    response_model=Page[SharedItemRead],
    summary="Live shares that target the caller's role (any staff user)",
)
async def shared_with_me(db: DbSession, actor: Staff, params: Params) -> Page[SharedItemRead]:
    return await service.shared_with_me(db, actor, params)


@staff.get(
    "/shared-with-me/{share_id}/contents/{content_id}/download",
    response_class=Response,
    responses=_BINARY,
    summary="Download a file shared with the caller's role",
)
async def shared_with_me_download(
    db: DbSession, actor: Staff, storage: StorageDep, share_id: int, content_id: int
) -> Response:
    row = await service.shared_with_me_content(db, actor, share_id, content_id)
    return await stream(storage, service.content_file(row))


@staff.get("/shares", response_model=Page[ShareRead], summary="Content share list")
async def list_shares(
    db: DbSession, _: ShareView, params: Params, state: ShareState | None = None
) -> Page[ShareRead]:
    return await service.list_shares(db, params, state)


@staff.post(
    "/shares",
    response_model=ShareRead,
    status_code=status.HTTP_201_CREATED,
    summary="Share contents with audiences for a date window",
)
async def create_share(db: DbSession, actor: ContentAdd, body: ShareCreate) -> ShareRead:
    return await service.create_share(db, actor, body)


@staff.get("/shares/{share_id}", response_model=ShareRead, summary="Get a share")
async def get_share(db: DbSession, _: ShareDetail, share_id: int) -> ShareRead:
    return await service.read_share(db, share_id)


@staff.delete(
    "/shares/{share_id}", status_code=status.HTTP_204_NO_CONTENT, summary="Delete a share"
)
async def delete_share(db: DbSession, actor: ShareDelete, share_id: int) -> None:
    await service.delete_share(db, actor, share_id)


@staff.post(
    "/shares/{share_id}/public-link",
    response_model=PublicLinkRead,
    status_code=status.HTTP_201_CREATED,
    summary="Create (or replace) the expiring public link; the token is shown once",
)
async def create_public_link(
    db: DbSession, actor: ContentAdd, share_id: int, body: PublicLinkCreate
) -> PublicLinkRead:
    return await service.create_public_link(db, actor, share_id, body)


@staff.delete(
    "/shares/{share_id}/public-link",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Revoke the public link",
)
async def revoke_public_link(db: DbSession, actor: ContentAdd, share_id: int) -> None:
    await service.revoke_public_link(db, actor, share_id)


@staff.get(
    "/shares/{share_id}/contents/{content_id}/download",
    response_class=Response,
    responses=_BINARY,
    summary="Download a file of a share",
)
async def share_download(
    db: DbSession, _: ShareView, storage: StorageDep, share_id: int, content_id: int
) -> Response:
    share = await service.share_or_404(db, share_id)
    return await stream(storage, service.content_file(service.share_content(share, content_id)))


# =========================================================================================
# Video tutorials
# =========================================================================================


@staff.get("/videos", response_model=Page[VideoRead], summary="List video tutorials")
async def list_videos(
    db: DbSession,
    _: VideoView,
    params: Params,
    class_section_id: OptId = None,
    provider: VideoProvider | None = None,
) -> Page[VideoRead]:
    return await videos.list_videos(
        db, params, class_section_id=class_section_id, provider=provider
    )


@staff.post(
    "/videos",
    response_model=VideoRead,
    status_code=status.HTTP_201_CREATED,
    summary="Add a video tutorial (YouTube / Vimeo link)",
)
async def create_video(db: DbSession, actor: VideoAdd, body: VideoCreate) -> VideoRead:
    return await videos.create_video(db, actor, body)


@staff.get("/videos/{video_id}", response_model=VideoRead, summary="Get a video tutorial")
async def get_video(db: DbSession, _: VideoView, video_id: int) -> VideoRead:
    return await videos.read_video(db, video_id)


@staff.patch("/videos/{video_id}", response_model=VideoRead, summary="Update a video tutorial")
async def update_video(
    db: DbSession, actor: VideoEdit, video_id: int, body: VideoUpdate
) -> VideoRead:
    return await videos.update_video(db, actor, video_id, body)


@staff.delete(
    "/videos/{video_id}", status_code=status.HTTP_204_NO_CONTENT, summary="Delete a video"
)
async def delete_video(db: DbSession, actor: VideoDelete, video_id: int) -> None:
    await videos.delete_video(db, actor, video_id)


# =========================================================================================
# Public share links (anonymous)
# =========================================================================================


async def _module_on(db: DbSession) -> None:
    if not await settings_service.is_module_enabled(db, "download_center"):
        raise NotFound("Link expired or invalid")


@public.get(
    "/shares/{token}",
    response_model=PublicShareRead,
    summary="Open a public share link (no login)",
)
async def public_share(db: DbSession, token: str) -> PublicShareRead:
    await _module_on(db)
    return await service.read_public_share(db, token)


@public.get(
    "/shares/{token}/contents/{content_id}/download",
    response_class=Response,
    responses=_BINARY,
    summary="Download a file of a public share (no login)",
)
async def public_download(
    db: DbSession, storage: StorageDep, token: str, content_id: int
) -> Response:
    await _module_on(db)
    share = await service.public_share(db, token)
    return await stream(storage, service.content_file(service.share_content(share, content_id)))


# =========================================================================================
# Portal
# =========================================================================================


@portal.get(
    "/downloads",
    response_model=Page[SharedItemRead],
    summary="Live shares for the student / parent (download center)",
)
async def portal_shares(
    db: DbSession, current: Portal, year: AcademicYearDep, student_id: int, params: Params
) -> Page[SharedItemRead]:
    return await portal_service.list_shared(db, current, student_id, year, params)


@portal.get(
    "/downloads/{share_id}/contents/{content_id}/download",
    response_class=Response,
    responses=_BINARY,
    summary="Download a shared file",
)
async def portal_download(
    db: DbSession,
    current: Portal,
    year: AcademicYearDep,
    storage: StorageDep,
    student_id: int,
    share_id: int,
    content_id: int,
) -> Response:
    row = await portal_service.shared_content(db, current, student_id, year, share_id, content_id)
    return await stream(storage, service.content_file(row))


@portal.get(
    "/videos",
    response_model=Page[PortalVideoRead],
    summary="Video tutorials of the student's class-section",
)
async def portal_videos(
    db: DbSession, current: Portal, year: AcademicYearDep, student_id: int, params: Params
) -> Page[PortalVideoRead]:
    return await portal_service.list_videos(db, current, student_id, year, params)


router.include_router(staff)
router.include_router(public)
router.include_router(portal)
