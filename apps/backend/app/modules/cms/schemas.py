"""Request / response models for the Front CMS (admin) and the public website API."""

from __future__ import annotations

from datetime import date, datetime
from typing import Any, Literal

from pydantic import AwareDatetime, BaseModel, ConfigDict, EmailStr, Field, field_validator
from pydantic import model_validator as _model_validator

from app.core.schemas import InputModel
from app.modules.cms.models import (
    CmsContactStatus,
    CmsLinkType,
    CmsMediaKind,
    CmsMenuLocation,
    CmsPublishStatus,
    CmsSystemPage,
)
from app.modules.cms.validators import (
    check_color,
    check_http_url,
    check_link,
    check_map_embed_url,
    check_slug,
)

BODY_MAX = 200_000
SOCIAL_NETWORKS = ("facebook", "x", "instagram", "youtube", "linkedin", "whatsapp", "tiktok")
CmsContentState = Literal["draft", "scheduled", "published", "expired"]
CmsBannerState = Literal["active", "scheduled", "ended", "inactive"]


def _blank_to_none(value: Any) -> Any:
    if isinstance(value, str) and not value.strip():
        return None
    return value


def _slug(value: str | None) -> str | None:
    return None if value is None else check_slug(value)


# --- Media ---------------------------------------------------------------------------------------


class CmsMediaRef(BaseModel):
    id: int
    kind: CmsMediaKind
    title: str | None
    url: str


class CmsMediaRead(BaseModel):
    id: int
    file_id: int
    kind: CmsMediaKind
    title: str | None
    url: str
    original_name: str
    content_type: str
    size_bytes: int
    created_at: datetime
    updated_at: datetime


class CmsMediaUpdate(InputModel):
    title: str | None = Field(default=None, max_length=200)

    _blank = field_validator("title", mode="before")(_blank_to_none)


class CmsMediaUsage(BaseModel):
    """Where a media item is used (an item in use cannot be deleted)."""

    entity: Literal["page", "news", "event", "album", "album_image", "banner", "settings"]
    id: int
    title: str


class CmsMediaUsageList(BaseModel):
    media_id: int
    usages: list[CmsMediaUsage]


# --- Pages ---------------------------------------------------------------------------------------


class CmsPageCreate(InputModel):
    title: str = Field(min_length=1, max_length=200)
    slug: str | None = Field(default=None, max_length=120, description="Generated from the title")
    body_html: str = Field(default="", max_length=BODY_MAX)
    seo_title: str | None = Field(default=None, max_length=200)
    seo_description: str | None = Field(default=None, max_length=300)
    featured_media_id: int | None = Field(default=None, ge=1)
    status: CmsPublishStatus = CmsPublishStatus.DRAFT
    publish_at: AwareDatetime | None = None

    _blank = field_validator("slug", "seo_title", "seo_description", mode="before")(_blank_to_none)
    _check_slug = field_validator("slug")(_slug)


class CmsPageUpdate(InputModel):
    title: str | None = Field(default=None, min_length=1, max_length=200)
    slug: str | None = Field(default=None, max_length=120)
    body_html: str | None = Field(default=None, max_length=BODY_MAX)
    seo_title: str | None = Field(default=None, max_length=200)
    seo_description: str | None = Field(default=None, max_length=300)
    featured_media_id: int | None = Field(default=None, ge=1)
    status: CmsPublishStatus | None = None
    publish_at: AwareDatetime | None = None

    _blank = field_validator("seo_title", "seo_description", mode="before")(_blank_to_none)
    _check_slug = field_validator("slug")(_slug)


class CmsPageListItem(BaseModel):
    id: int
    title: str
    slug: str
    system_key: CmsSystemPage | None
    status: CmsPublishStatus
    state: CmsContentState
    publish_at: datetime | None
    featured_media: CmsMediaRef | None
    public_path: str
    created_at: datetime
    updated_at: datetime


class CmsPageRead(CmsPageListItem):
    body_html: str
    seo_title: str | None
    seo_description: str | None
    featured_media_id: int | None


# --- News ----------------------------------------------------------------------------------------


class CmsNewsCreate(InputModel):
    title: str = Field(min_length=1, max_length=200)
    slug: str | None = Field(default=None, max_length=120)
    summary: str | None = Field(default=None, max_length=500)
    body_html: str = Field(default="", max_length=BODY_MAX)
    image_media_id: int | None = Field(default=None, ge=1)
    status: CmsPublishStatus = CmsPublishStatus.DRAFT
    publish_at: AwareDatetime | None = None
    expires_at: AwareDatetime | None = None

    _blank = field_validator("slug", "summary", mode="before")(_blank_to_none)
    _check_slug = field_validator("slug")(_slug)

    @_model_validator(mode="after")
    def _expiry(self) -> CmsNewsCreate:
        if self.expires_at and self.publish_at and self.expires_at <= self.publish_at:
            raise ValueError("expires_at must be after publish_at")
        return self


class CmsNewsUpdate(InputModel):
    title: str | None = Field(default=None, min_length=1, max_length=200)
    slug: str | None = Field(default=None, max_length=120)
    summary: str | None = Field(default=None, max_length=500)
    body_html: str | None = Field(default=None, max_length=BODY_MAX)
    image_media_id: int | None = Field(default=None, ge=1)
    status: CmsPublishStatus | None = None
    publish_at: AwareDatetime | None = None
    expires_at: AwareDatetime | None = None

    _blank = field_validator("summary", mode="before")(_blank_to_none)
    _check_slug = field_validator("slug")(_slug)


class CmsNewsListItem(BaseModel):
    id: int
    title: str
    slug: str
    summary: str | None
    status: CmsPublishStatus
    state: CmsContentState
    publish_at: datetime | None
    expires_at: datetime | None
    image: CmsMediaRef | None
    public_path: str
    created_at: datetime
    updated_at: datetime


class CmsNewsRead(CmsNewsListItem):
    body_html: str
    image_media_id: int | None


# --- Events --------------------------------------------------------------------------------------


class CmsEventCreate(InputModel):
    title: str = Field(min_length=1, max_length=200)
    slug: str | None = Field(default=None, max_length=120)
    summary: str | None = Field(default=None, max_length=500)
    body_html: str = Field(default="", max_length=BODY_MAX)
    venue: str | None = Field(default=None, max_length=200)
    start_date: date
    end_date: date
    image_media_id: int | None = Field(default=None, ge=1)
    status: CmsPublishStatus = CmsPublishStatus.DRAFT
    publish_at: AwareDatetime | None = None

    _blank = field_validator("slug", "summary", "venue", mode="before")(_blank_to_none)
    _check_slug = field_validator("slug")(_slug)

    @_model_validator(mode="after")
    def _range(self) -> CmsEventCreate:
        if self.end_date < self.start_date:
            raise ValueError("end_date cannot be before start_date")
        return self


class CmsEventUpdate(InputModel):
    title: str | None = Field(default=None, min_length=1, max_length=200)
    slug: str | None = Field(default=None, max_length=120)
    summary: str | None = Field(default=None, max_length=500)
    body_html: str | None = Field(default=None, max_length=BODY_MAX)
    venue: str | None = Field(default=None, max_length=200)
    start_date: date | None = None
    end_date: date | None = None
    image_media_id: int | None = Field(default=None, ge=1)
    status: CmsPublishStatus | None = None
    publish_at: AwareDatetime | None = None

    _blank = field_validator("summary", "venue", mode="before")(_blank_to_none)
    _check_slug = field_validator("slug")(_slug)


class CmsEventListItem(BaseModel):
    id: int
    title: str
    slug: str
    summary: str | None
    venue: str | None
    start_date: date
    end_date: date
    status: CmsPublishStatus
    state: CmsContentState
    publish_at: datetime | None
    image: CmsMediaRef | None
    public_path: str
    created_at: datetime
    updated_at: datetime


class CmsEventRead(CmsEventListItem):
    body_html: str
    image_media_id: int | None


# --- Gallery -------------------------------------------------------------------------------------


class CmsAlbumCreate(InputModel):
    title: str = Field(min_length=1, max_length=200)
    slug: str | None = Field(default=None, max_length=120)
    description: str | None = Field(default=None, max_length=2000)
    cover_media_id: int | None = Field(default=None, ge=1)
    status: CmsPublishStatus = CmsPublishStatus.DRAFT
    publish_at: AwareDatetime | None = None

    _blank = field_validator("slug", "description", mode="before")(_blank_to_none)
    _check_slug = field_validator("slug")(_slug)


class CmsAlbumUpdate(InputModel):
    title: str | None = Field(default=None, min_length=1, max_length=200)
    slug: str | None = Field(default=None, max_length=120)
    description: str | None = Field(default=None, max_length=2000)
    cover_media_id: int | None = Field(default=None, ge=1)
    status: CmsPublishStatus | None = None
    publish_at: AwareDatetime | None = None

    _blank = field_validator("description", mode="before")(_blank_to_none)
    _check_slug = field_validator("slug")(_slug)


class CmsAlbumListItem(BaseModel):
    id: int
    title: str
    slug: str
    description: str | None
    status: CmsPublishStatus
    state: CmsContentState
    publish_at: datetime | None
    cover: CmsMediaRef | None
    image_count: int
    public_path: str
    created_at: datetime
    updated_at: datetime


class CmsAlbumImageRead(BaseModel):
    id: int
    media_id: int
    media: CmsMediaRef
    caption: str | None
    sort_order: int


class CmsAlbumRead(CmsAlbumListItem):
    cover_media_id: int | None
    images: list[CmsAlbumImageRead]


class CmsAlbumImagesAdd(InputModel):
    media_ids: list[int] = Field(min_length=1, max_length=100)


class CmsAlbumImageUpdate(InputModel):
    caption: str | None = Field(default=None, max_length=300)

    _blank = field_validator("caption", mode="before")(_blank_to_none)


class CmsIdOrder(InputModel):
    """The complete list of ids in their new display order."""

    ids: list[int] = Field(min_length=1, max_length=500)


# --- Banners -------------------------------------------------------------------------------------


class CmsBannerCreate(InputModel):
    title: str | None = Field(default=None, max_length=200)
    caption: str | None = Field(default=None, max_length=500)
    media_id: int = Field(ge=1)
    link_url: str | None = Field(default=None, max_length=2000)
    link_label: str | None = Field(default=None, max_length=100)
    is_active: bool = True
    starts_on: date | None = None
    ends_on: date | None = None

    _blank = field_validator("title", "caption", "link_url", "link_label", mode="before")(
        _blank_to_none
    )

    @field_validator("link_url")
    @classmethod
    def _link(cls, value: str | None) -> str | None:
        return None if value is None else check_link(value)

    @_model_validator(mode="after")
    def _range(self) -> CmsBannerCreate:
        if self.starts_on and self.ends_on and self.ends_on < self.starts_on:
            raise ValueError("ends_on cannot be before starts_on")
        return self


class CmsBannerUpdate(InputModel):
    title: str | None = Field(default=None, max_length=200)
    caption: str | None = Field(default=None, max_length=500)
    media_id: int | None = Field(default=None, ge=1)
    link_url: str | None = Field(default=None, max_length=2000)
    link_label: str | None = Field(default=None, max_length=100)
    is_active: bool | None = None
    starts_on: date | None = None
    ends_on: date | None = None

    _blank = field_validator("title", "caption", "link_url", "link_label", mode="before")(
        _blank_to_none
    )

    @field_validator("link_url")
    @classmethod
    def _link(cls, value: str | None) -> str | None:
        return None if value is None else check_link(value)


class CmsBannerRead(BaseModel):
    id: int
    title: str | None
    caption: str | None
    media_id: int
    media: CmsMediaRef
    link_url: str | None
    link_label: str | None
    sort_order: int
    is_active: bool
    starts_on: date | None
    ends_on: date | None
    state: CmsBannerState
    created_at: datetime
    updated_at: datetime


# --- Menus ---------------------------------------------------------------------------------------


class CmsMenuItemCreate(InputModel):
    label: str = Field(min_length=1, max_length=100)
    link_type: CmsLinkType
    page_id: int | None = Field(default=None, ge=1)
    url: str | None = Field(default=None, max_length=2000)
    open_in_new_tab: bool = False
    is_active: bool = True
    parent_id: int | None = Field(default=None, ge=1)

    _blank = field_validator("url", mode="before")(_blank_to_none)

    @field_validator("url")
    @classmethod
    def _url(cls, value: str | None) -> str | None:
        return None if value is None else check_http_url(value)


class CmsMenuItemUpdate(InputModel):
    label: str | None = Field(default=None, min_length=1, max_length=100)
    link_type: CmsLinkType | None = None
    page_id: int | None = Field(default=None, ge=1)
    url: str | None = Field(default=None, max_length=2000)
    open_in_new_tab: bool | None = None
    is_active: bool | None = None

    _blank = field_validator("url", mode="before")(_blank_to_none)

    @field_validator("url")
    @classmethod
    def _url(cls, value: str | None) -> str | None:
        return None if value is None else check_http_url(value)


class CmsMenuItemRead(BaseModel):
    id: int
    location: CmsMenuLocation
    parent_id: int | None
    label: str
    link_type: CmsLinkType
    page_id: int | None
    page_title: str | None
    url: str | None
    open_in_new_tab: bool
    is_active: bool
    sort_order: int
    href: str | None = Field(description="Public link; null when the target page is unavailable")
    children: list[CmsMenuItemRead] = Field(default_factory=list)


class CmsMenuRead(BaseModel):
    location: CmsMenuLocation
    max_depth: int = 2
    items: list[CmsMenuItemRead]


class CmsMenuOrderEntry(InputModel):
    id: int = Field(ge=1)
    parent_id: int | None = Field(default=None, ge=1)


class CmsMenuOrder(InputModel):
    """Every item of the menu, top to bottom; children follow the order given."""

    items: list[CmsMenuOrderEntry] = Field(min_length=1, max_length=500)


class CmsPageOption(BaseModel):
    id: int
    title: str
    slug: str
    system_key: CmsSystemPage | None
    state: CmsContentState


class CmsLinkOptions(BaseModel):
    pages: list[CmsPageOption]


# --- Settings ------------------------------------------------------------------------------------


class CmsHomeSections(BaseModel):
    model_config = ConfigDict(extra="forbid")

    banners: bool = True
    intro: bool = True
    news: bool = True
    events: bool = True
    gallery: bool = True


class CmsSettingsRead(BaseModel):
    is_enabled: bool
    module_enabled: bool
    site_live: bool
    primary_color: str
    accent_color: str
    favicon_media_id: int | None
    favicon: CmsMediaRef | None
    contact_email: str | None
    contact_phone: str | None
    contact_address: str | None
    footer_text: str | None
    map_embed_url: str | None
    seo_description: str | None
    show_apply_link: bool
    social_links: dict[str, str]
    home_sections: CmsHomeSections
    school_name: str
    school_logo_url: str | None
    updated_at: datetime


class CmsSettingsUpdate(InputModel):
    is_enabled: bool | None = None
    primary_color: str | None = None
    accent_color: str | None = None
    favicon_media_id: int | None = Field(default=None, ge=1)
    contact_email: EmailStr | None = None
    contact_phone: str | None = Field(default=None, max_length=50)
    contact_address: str | None = Field(default=None, max_length=1000)
    footer_text: str | None = Field(default=None, max_length=1000)
    map_embed_url: str | None = Field(default=None, max_length=4000)
    seo_description: str | None = Field(default=None, max_length=300)
    show_apply_link: bool | None = None
    social_links: dict[str, str] | None = None
    home_sections: CmsHomeSections | None = None

    _blank = field_validator(
        "contact_email",
        "contact_phone",
        "contact_address",
        "footer_text",
        "map_embed_url",
        "seo_description",
        mode="before",
    )(_blank_to_none)

    @field_validator("primary_color", "accent_color")
    @classmethod
    def _color(cls, value: str | None) -> str | None:
        return None if value is None else check_color(value)

    @field_validator("map_embed_url")
    @classmethod
    def _map(cls, value: str | None) -> str | None:
        return None if value is None else check_map_embed_url(value)

    @field_validator("social_links")
    @classmethod
    def _social(cls, value: dict[str, str] | None) -> dict[str, str] | None:
        if value is None:
            return None
        unknown = sorted(set(value) - set(SOCIAL_NETWORKS))
        if unknown:
            raise ValueError(f"Unknown social networks: {', '.join(unknown)}")
        return {k: check_http_url(v) for k, v in value.items() if v and v.strip()}


# --- Contact messages ----------------------------------------------------------------------------


class CmsContactSubmit(InputModel):
    name: str = Field(min_length=1, max_length=120)
    email: EmailStr = Field(max_length=255)
    phone: str | None = Field(default=None, max_length=30, pattern=r"^[0-9+()\-.\s]*$")
    subject: str = Field(min_length=1, max_length=200)
    message: str = Field(min_length=1, max_length=5000)
    # Honeypot: hidden in the form; bots that fill it are silently dropped.
    website: str | None = Field(default=None, max_length=200)

    _blank = field_validator("phone", mode="before")(_blank_to_none)


class CmsContactAccepted(BaseModel):
    message: str


class CmsContactMessageRead(BaseModel):
    id: int
    name: str
    email: str
    phone: str | None
    subject: str
    message: str
    status: CmsContactStatus
    ip_address: str | None
    notified_at: datetime | None
    created_at: datetime
    updated_at: datetime


class CmsContactMessageUpdate(InputModel):
    status: CmsContactStatus


# --- Public website ------------------------------------------------------------------------------


class PublicCmsMedia(BaseModel):
    url: str
    title: str | None


class PublicCmsMenuItem(BaseModel):
    label: str
    href: str
    external: bool
    open_in_new_tab: bool
    children: list[PublicCmsMenuItem] = Field(default_factory=list)


class PublicCmsMenus(BaseModel):
    header: list[PublicCmsMenuItem]
    footer: list[PublicCmsMenuItem]


class PublicCmsSite(BaseModel):
    enabled: bool
    school_name: str
    logo_url: str | None
    favicon_url: str | None
    locale: str
    is_rtl: bool
    primary_color: str
    accent_color: str
    contact_email: str | None
    contact_phone: str | None
    contact_address: str | None
    footer_text: str | None
    map_embed_url: str | None
    seo_description: str | None
    show_apply_link: bool
    social_links: dict[str, str]
    home_sections: CmsHomeSections
    menus: PublicCmsMenus


class PublicCmsPage(BaseModel):
    title: str
    slug: str
    system_key: CmsSystemPage | None
    body_html: str
    seo_title: str | None
    seo_description: str | None
    image: PublicCmsMedia | None
    published_at: datetime | None
    updated_at: datetime


class PublicCmsNewsCard(BaseModel):
    title: str
    slug: str
    summary: str | None
    image: PublicCmsMedia | None
    published_at: datetime | None


class PublicCmsNews(PublicCmsNewsCard):
    body_html: str
    updated_at: datetime


class PublicCmsEventCard(BaseModel):
    title: str
    slug: str
    summary: str | None
    venue: str | None
    start_date: date
    end_date: date
    image: PublicCmsMedia | None


class PublicCmsEvent(PublicCmsEventCard):
    body_html: str
    updated_at: datetime


class PublicCmsAlbumCard(BaseModel):
    title: str
    slug: str
    description: str | None
    cover: PublicCmsMedia | None
    image_count: int
    published_at: datetime | None


class PublicCmsAlbumImage(BaseModel):
    url: str
    title: str | None
    caption: str | None


class PublicCmsAlbum(PublicCmsAlbumCard):
    images: list[PublicCmsAlbumImage]
    updated_at: datetime


class PublicCmsBanner(BaseModel):
    id: int
    title: str | None
    caption: str | None
    image: PublicCmsMedia
    link_url: str | None
    link_label: str | None


class PublicCmsHome(BaseModel):
    sections: CmsHomeSections
    page: PublicCmsPage | None
    banners: list[PublicCmsBanner]
    news: list[PublicCmsNewsCard]
    events: list[PublicCmsEventCard]
    gallery: list[PublicCmsAlbumCard]


class PublicCmsSitemapEntry(BaseModel):
    path: str
    updated_at: datetime | None


class PublicCmsSitemap(BaseModel):
    entries: list[PublicCmsSitemapEntry]
