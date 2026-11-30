"""Front CMS admin endpoints (``/cms/...``)."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, File, Form, Query, UploadFile, status

from app.core.deps import CurrentUser, DbSession, require_permission
from app.core.pagination import Page, PageParams, page_params
from app.core.storage import Storage, get_storage
from app.modules.cms import (
    content_service,
    gallery_service,
    media_service,
    menus_service,
    site_service,
)
from app.modules.cms.models import CmsContactStatus, CmsMediaKind, CmsMenuLocation
from app.modules.cms.schemas import (
    CmsAlbumCreate,
    CmsAlbumImagesAdd,
    CmsAlbumImageUpdate,
    CmsAlbumListItem,
    CmsAlbumRead,
    CmsAlbumUpdate,
    CmsBannerCreate,
    CmsBannerRead,
    CmsBannerUpdate,
    CmsContactMessageRead,
    CmsContactMessageUpdate,
    CmsContentState,
    CmsEventCreate,
    CmsEventListItem,
    CmsEventRead,
    CmsEventUpdate,
    CmsIdOrder,
    CmsLinkOptions,
    CmsMediaRead,
    CmsMediaUpdate,
    CmsMediaUsageList,
    CmsMenuItemCreate,
    CmsMenuItemUpdate,
    CmsMenuOrder,
    CmsMenuRead,
    CmsNewsCreate,
    CmsNewsListItem,
    CmsNewsRead,
    CmsNewsUpdate,
    CmsPageCreate,
    CmsPageListItem,
    CmsPageRead,
    CmsPageUpdate,
    CmsSettingsRead,
    CmsSettingsUpdate,
)

router = APIRouter(prefix="/cms", tags=["front-cms"])
Params = Annotated[PageParams, Depends(page_params)]
StorageDep = Annotated[Storage, Depends(get_storage)]
StateFilter = Annotated[CmsContentState | None, Query(description="Publication state")]
NO_CONTENT = status.HTTP_204_NO_CONTENT


# --- Settings (System Settings > Front CMS) ------------------------------------------------------

SettingsView = Annotated[CurrentUser, Depends(require_permission("front_cms_setting", "view"))]
SettingsEdit = Annotated[CurrentUser, Depends(require_permission("front_cms_setting", "edit"))]


@router.get("/settings", response_model=CmsSettingsRead, summary="Public website settings")
async def read_settings(db: DbSession, _: SettingsView) -> CmsSettingsRead:
    return await site_service.read_settings(db)


@router.put("/settings", response_model=CmsSettingsRead, summary="Update website settings")
async def update_settings(
    db: DbSession, actor: SettingsEdit, body: CmsSettingsUpdate
) -> CmsSettingsRead:
    return await site_service.update_settings(db, actor, body)


@router.get(
    "/contact-messages",
    response_model=Page[CmsContactMessageRead],
    summary="Messages sent through the website contact form",
)
async def list_messages(
    db: DbSession,
    _: SettingsView,
    params: Params,
    status: Annotated[CmsContactStatus | None, Query()] = None,
) -> Page[CmsContactMessageRead]:
    return await site_service.list_messages(db, params, status)


@router.get(
    "/contact-messages/{message_id}",
    response_model=CmsContactMessageRead,
    summary="A contact form message",
)
async def get_message(db: DbSession, _: SettingsView, message_id: int) -> CmsContactMessageRead:
    return await site_service.get_message(db, message_id)


@router.patch(
    "/contact-messages/{message_id}",
    response_model=CmsContactMessageRead,
    summary="Mark a message read / archived",
)
async def update_message(
    db: DbSession, actor: SettingsEdit, message_id: int, body: CmsContactMessageUpdate
) -> CmsContactMessageRead:
    return await site_service.update_message(db, actor, message_id, body)


@router.delete("/contact-messages/{message_id}", status_code=NO_CONTENT, summary="Delete a message")
async def delete_message(db: DbSession, actor: SettingsEdit, message_id: int) -> None:
    await site_service.delete_message(db, actor, message_id)


# --- Pages ---------------------------------------------------------------------------------------

PageView = Annotated[CurrentUser, Depends(require_permission("cms_page", "view"))]
PageAdd = Annotated[CurrentUser, Depends(require_permission("cms_page", "add"))]
PageEdit = Annotated[CurrentUser, Depends(require_permission("cms_page", "edit"))]
PageDelete = Annotated[CurrentUser, Depends(require_permission("cms_page", "delete"))]


@router.get("/pages", response_model=Page[CmsPageListItem], summary="List pages")
async def list_pages(
    db: DbSession, _: PageView, params: Params, state: StateFilter = None
) -> Page[CmsPageListItem]:
    return await content_service.list_pages(db, params, state)


@router.post("/pages", response_model=CmsPageRead, status_code=201, summary="Create a page")
async def create_page(db: DbSession, actor: PageAdd, body: CmsPageCreate) -> CmsPageRead:
    return await content_service.create_page(db, actor, body)


@router.get("/pages/{page_id}", response_model=CmsPageRead, summary="Page details")
async def get_page(db: DbSession, _: PageView, page_id: int) -> CmsPageRead:
    return await content_service.get_page(db, page_id)


@router.patch("/pages/{page_id}", response_model=CmsPageRead, summary="Update a page")
async def update_page(
    db: DbSession, actor: PageEdit, page_id: int, body: CmsPageUpdate
) -> CmsPageRead:
    return await content_service.update_page(db, actor, page_id, body)


@router.delete("/pages/{page_id}", status_code=NO_CONTENT, summary="Delete a page")
async def delete_page(db: DbSession, actor: PageDelete, page_id: int) -> None:
    await content_service.delete_page(db, actor, page_id)


# --- News ----------------------------------------------------------------------------------------

NewsView = Annotated[CurrentUser, Depends(require_permission("cms_news", "view"))]
NewsAdd = Annotated[CurrentUser, Depends(require_permission("cms_news", "add"))]
NewsEdit = Annotated[CurrentUser, Depends(require_permission("cms_news", "edit"))]
NewsDelete = Annotated[CurrentUser, Depends(require_permission("cms_news", "delete"))]


@router.get("/news", response_model=Page[CmsNewsListItem], summary="List news")
async def list_news(
    db: DbSession, _: NewsView, params: Params, state: StateFilter = None
) -> Page[CmsNewsListItem]:
    return await content_service.list_news(db, params, state)


@router.post("/news", response_model=CmsNewsRead, status_code=201, summary="Create a news item")
async def create_news(db: DbSession, actor: NewsAdd, body: CmsNewsCreate) -> CmsNewsRead:
    return await content_service.create_news(db, actor, body)


@router.get("/news/{news_id}", response_model=CmsNewsRead, summary="News item details")
async def get_news(db: DbSession, _: NewsView, news_id: int) -> CmsNewsRead:
    return await content_service.get_news(db, news_id)


@router.patch("/news/{news_id}", response_model=CmsNewsRead, summary="Update a news item")
async def update_news(
    db: DbSession, actor: NewsEdit, news_id: int, body: CmsNewsUpdate
) -> CmsNewsRead:
    return await content_service.update_news(db, actor, news_id, body)


@router.delete("/news/{news_id}", status_code=NO_CONTENT, summary="Delete a news item")
async def delete_news(db: DbSession, actor: NewsDelete, news_id: int) -> None:
    await content_service.delete_news(db, actor, news_id)


# --- Events --------------------------------------------------------------------------------------

EventView = Annotated[CurrentUser, Depends(require_permission("cms_event", "view"))]
EventAdd = Annotated[CurrentUser, Depends(require_permission("cms_event", "add"))]
EventEdit = Annotated[CurrentUser, Depends(require_permission("cms_event", "edit"))]
EventDelete = Annotated[CurrentUser, Depends(require_permission("cms_event", "delete"))]


@router.get("/events", response_model=Page[CmsEventListItem], summary="List events")
async def list_events(
    db: DbSession, _: EventView, params: Params, state: StateFilter = None
) -> Page[CmsEventListItem]:
    return await content_service.list_events(db, params, state)


@router.post("/events", response_model=CmsEventRead, status_code=201, summary="Create an event")
async def create_event(db: DbSession, actor: EventAdd, body: CmsEventCreate) -> CmsEventRead:
    return await content_service.create_event(db, actor, body)


@router.get("/events/{event_id}", response_model=CmsEventRead, summary="Event details")
async def get_event(db: DbSession, _: EventView, event_id: int) -> CmsEventRead:
    return await content_service.get_event(db, event_id)


@router.patch("/events/{event_id}", response_model=CmsEventRead, summary="Update an event")
async def update_event(
    db: DbSession, actor: EventEdit, event_id: int, body: CmsEventUpdate
) -> CmsEventRead:
    return await content_service.update_event(db, actor, event_id, body)


@router.delete("/events/{event_id}", status_code=NO_CONTENT, summary="Delete an event")
async def delete_event(db: DbSession, actor: EventDelete, event_id: int) -> None:
    await content_service.delete_event(db, actor, event_id)


# --- Gallery -------------------------------------------------------------------------------------

GalleryView = Annotated[CurrentUser, Depends(require_permission("cms_gallery", "view"))]
GalleryAdd = Annotated[CurrentUser, Depends(require_permission("cms_gallery", "add"))]
GalleryEdit = Annotated[CurrentUser, Depends(require_permission("cms_gallery", "edit"))]
GalleryDelete = Annotated[CurrentUser, Depends(require_permission("cms_gallery", "delete"))]


@router.get("/gallery", response_model=Page[CmsAlbumListItem], summary="List gallery albums")
async def list_albums(
    db: DbSession, _: GalleryView, params: Params, state: StateFilter = None
) -> Page[CmsAlbumListItem]:
    return await gallery_service.list_albums(db, params, state)


@router.post("/gallery", response_model=CmsAlbumRead, status_code=201, summary="Create an album")
async def create_album(db: DbSession, actor: GalleryAdd, body: CmsAlbumCreate) -> CmsAlbumRead:
    return await gallery_service.create_album(db, actor, body)


@router.get("/gallery/{album_id}", response_model=CmsAlbumRead, summary="Album with its images")
async def get_album(db: DbSession, _: GalleryView, album_id: int) -> CmsAlbumRead:
    return await gallery_service.get_album(db, album_id)


@router.patch("/gallery/{album_id}", response_model=CmsAlbumRead, summary="Update an album")
async def update_album(
    db: DbSession, actor: GalleryEdit, album_id: int, body: CmsAlbumUpdate
) -> CmsAlbumRead:
    return await gallery_service.update_album(db, actor, album_id, body)


@router.delete("/gallery/{album_id}", status_code=NO_CONTENT, summary="Delete an album")
async def delete_album(db: DbSession, actor: GalleryDelete, album_id: int) -> None:
    await gallery_service.delete_album(db, actor, album_id)


@router.post(
    "/gallery/{album_id}/images",
    response_model=CmsAlbumRead,
    summary="Add images from the media library",
)
async def add_album_images(
    db: DbSession, actor: GalleryEdit, album_id: int, body: CmsAlbumImagesAdd
) -> CmsAlbumRead:
    return await gallery_service.add_album_images(db, actor, album_id, body)


@router.put(
    "/gallery/{album_id}/images/order", response_model=CmsAlbumRead, summary="Reorder images"
)
async def reorder_album_images(
    db: DbSession, actor: GalleryEdit, album_id: int, body: CmsIdOrder
) -> CmsAlbumRead:
    return await gallery_service.reorder_album_images(db, actor, album_id, body)


@router.patch(
    "/gallery/{album_id}/images/{image_id}",
    response_model=CmsAlbumRead,
    summary="Edit an image caption",
)
async def update_album_image(
    db: DbSession, actor: GalleryEdit, album_id: int, image_id: int, body: CmsAlbumImageUpdate
) -> CmsAlbumRead:
    return await gallery_service.update_album_image(db, actor, album_id, image_id, body)


@router.delete(
    "/gallery/{album_id}/images/{image_id}",
    response_model=CmsAlbumRead,
    summary="Remove an image from the album (it stays in the media library)",
)
async def remove_album_image(
    db: DbSession, actor: GalleryEdit, album_id: int, image_id: int
) -> CmsAlbumRead:
    return await gallery_service.remove_album_image(db, actor, album_id, image_id)


# --- Banners -------------------------------------------------------------------------------------
# The catalog has no ``cms_banner:edit`` (legacy had view/add/delete only): changing or
# reordering a banner requires ``cms_banner:add`` (see the module doc, "Requests").

BannerView = Annotated[CurrentUser, Depends(require_permission("cms_banner", "view"))]
BannerAdd = Annotated[CurrentUser, Depends(require_permission("cms_banner", "add"))]
BannerDelete = Annotated[CurrentUser, Depends(require_permission("cms_banner", "delete"))]


@router.get("/banners", response_model=Page[CmsBannerRead], summary="List home-page banners")
async def list_banners(
    db: DbSession,
    _: BannerView,
    params: Params,
    is_active: Annotated[bool | None, Query()] = None,
) -> Page[CmsBannerRead]:
    return await gallery_service.list_banners(db, params, is_active)


@router.post("/banners", response_model=CmsBannerRead, status_code=201, summary="Add a banner")
async def create_banner(db: DbSession, actor: BannerAdd, body: CmsBannerCreate) -> CmsBannerRead:
    return await gallery_service.create_banner(db, actor, body)


@router.put("/banners/order", response_model=Page[CmsBannerRead], summary="Reorder banners")
async def reorder_banners(db: DbSession, actor: BannerAdd, body: CmsIdOrder) -> Page[CmsBannerRead]:
    return await gallery_service.reorder_banners(db, actor, body)


@router.patch("/banners/{banner_id}", response_model=CmsBannerRead, summary="Update a banner")
async def update_banner(
    db: DbSession, actor: BannerAdd, banner_id: int, body: CmsBannerUpdate
) -> CmsBannerRead:
    return await gallery_service.update_banner(db, actor, banner_id, body)


@router.delete("/banners/{banner_id}", status_code=NO_CONTENT, summary="Delete a banner")
async def delete_banner(db: DbSession, actor: BannerDelete, banner_id: int) -> None:
    await gallery_service.delete_banner(db, actor, banner_id)


# --- Media library -------------------------------------------------------------------------------
# ``cms_media`` has view/add/delete: renaming an item requires ``cms_media:add``.

MediaView = Annotated[CurrentUser, Depends(require_permission("cms_media", "view"))]
MediaAdd = Annotated[CurrentUser, Depends(require_permission("cms_media", "add"))]
MediaDelete = Annotated[CurrentUser, Depends(require_permission("cms_media", "delete"))]


@router.get("/media", response_model=Page[CmsMediaRead], summary="List the media library")
async def list_media(
    db: DbSession,
    _: MediaView,
    params: Params,
    kind: Annotated[CmsMediaKind | None, Query()] = None,
) -> Page[CmsMediaRead]:
    return await media_service.list_media(db, params, kind)


@router.post(
    "/media",
    response_model=CmsMediaRead,
    status_code=201,
    summary="Upload to the media library (images: JPG/PNG/GIF/WEBP; documents: PDF/Office)",
)
async def upload_media(
    db: DbSession,
    actor: MediaAdd,
    storage: StorageDep,
    file: Annotated[UploadFile, File()],
    kind: Annotated[CmsMediaKind, Form()] = CmsMediaKind.IMAGE,
    title: Annotated[str | None, Form(max_length=200)] = None,
) -> CmsMediaRead:
    return await media_service.upload_media(db, storage, actor, file, kind, title)


@router.get("/media/{media_id}", response_model=CmsMediaRead, summary="Media item")
async def get_media(db: DbSession, _: MediaView, media_id: int) -> CmsMediaRead:
    return await media_service.get_media(db, media_id)


@router.patch("/media/{media_id}", response_model=CmsMediaRead, summary="Rename a media item")
async def update_media(
    db: DbSession, actor: MediaAdd, media_id: int, body: CmsMediaUpdate
) -> CmsMediaRead:
    return await media_service.update_media(db, actor, media_id, body)


@router.get("/media/{media_id}/usage", response_model=CmsMediaUsageList, summary="Where it is used")
async def media_usage(db: DbSession, _: MediaView, media_id: int) -> CmsMediaUsageList:
    return await media_service.get_usage(db, media_id)


@router.delete(
    "/media/{media_id}",
    status_code=NO_CONTENT,
    summary="Delete a media item (refused while it is used)",
)
async def delete_media(
    db: DbSession, actor: MediaDelete, storage: StorageDep, media_id: int
) -> None:
    await media_service.delete_media(db, storage, actor, media_id)


# --- Menus ---------------------------------------------------------------------------------------

MenuView = Annotated[CurrentUser, Depends(require_permission("cms_menu", "view"))]
MenuAdd = Annotated[CurrentUser, Depends(require_permission("cms_menu", "add"))]
MenuEdit = Annotated[CurrentUser, Depends(require_permission("cms_menu", "edit"))]
MenuDelete = Annotated[CurrentUser, Depends(require_permission("cms_menu", "delete"))]


@router.get(
    "/menus/link-options", response_model=CmsLinkOptions, summary="Pages a menu item can link to"
)
async def link_options(db: DbSession, _: MenuView) -> CmsLinkOptions:
    return await menus_service.link_options(db)


@router.get("/menus/{location}", response_model=CmsMenuRead, summary="A menu as a tree")
async def get_menu(db: DbSession, _: MenuView, location: CmsMenuLocation) -> CmsMenuRead:
    return await menus_service.get_menu(db, location)


@router.post(
    "/menus/{location}/items",
    response_model=CmsMenuRead,
    status_code=201,
    summary="Add a menu item",
)
async def create_menu_item(
    db: DbSession, actor: MenuAdd, location: CmsMenuLocation, body: CmsMenuItemCreate
) -> CmsMenuRead:
    return await menus_service.create_item(db, actor, location, body)


@router.put("/menus/{location}/order", response_model=CmsMenuRead, summary="Save order and nesting")
async def reorder_menu(
    db: DbSession, actor: MenuEdit, location: CmsMenuLocation, body: CmsMenuOrder
) -> CmsMenuRead:
    return await menus_service.reorder(db, actor, location, body)


@router.patch("/menu-items/{item_id}", response_model=CmsMenuRead, summary="Update a menu item")
async def update_menu_item(
    db: DbSession, actor: MenuEdit, item_id: int, body: CmsMenuItemUpdate
) -> CmsMenuRead:
    return await menus_service.update_item(db, actor, item_id, body)


@router.delete("/menu-items/{item_id}", response_model=CmsMenuRead, summary="Delete a menu item")
async def delete_menu_item(db: DbSession, actor: MenuDelete, item_id: int) -> CmsMenuRead:
    return await menus_service.delete_item(db, actor, item_id)
