"""Front CMS tables (legacy ``front_cms_*``), all prefixed ``cms_``.

Content (pages, news, events, gallery albums, banners) is soft deleted; slugs are unique
among live rows (partial unique indexes). Images are ``cms_media`` rows that wrap a public
``files`` row, referenced with ``ON DELETE RESTRICT``.
"""

from __future__ import annotations

from datetime import date, datetime
from enum import StrEnum
from typing import Any

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.db import Base, IdMixin, SoftDeleteMixin, TimestampMixin, str_enum
from app.modules.files.models import StoredFile


class CmsPublishStatus(StrEnum):
    DRAFT = "draft"
    PUBLISHED = "published"


class CmsMediaKind(StrEnum):
    IMAGE = "image"
    DOCUMENT = "document"


class CmsMenuLocation(StrEnum):
    HEADER = "header"
    FOOTER = "footer"


class CmsLinkType(StrEnum):
    PAGE = "page"
    NEWS = "news"
    EVENTS = "events"
    GALLERY = "gallery"
    URL = "url"


class CmsSystemPage(StrEnum):
    HOME = "home"
    CONTACT = "contact"


class CmsContactStatus(StrEnum):
    NEW = "new"
    READ = "read"
    ARCHIVED = "archived"


def _live_slug_index(table: str) -> Index:
    return Index(
        f"uq_{table}_slug_live", "slug", unique=True, postgresql_where=text("deleted_at IS NULL")
    )


# --- Media library -------------------------------------------------------------------------------


class CmsMedia(IdMixin, TimestampMixin, Base):
    """A library item: one uploaded (public) file plus its display title / alt text."""

    __tablename__ = "cms_media"

    file_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("files.id", ondelete="RESTRICT"), unique=True
    )
    kind: Mapped[CmsMediaKind] = mapped_column(str_enum(CmsMediaKind, "cms_media_kind"))
    title: Mapped[str | None] = mapped_column(String(200))

    file: Mapped[StoredFile] = relationship(lazy="selectin")


# --- Settings (single row) -----------------------------------------------------------------------


class CmsSettings(IdMixin, TimestampMixin, Base):
    __tablename__ = "cms_settings"
    __table_args__ = (CheckConstraint("singleton", name="singleton_true"),)

    singleton: Mapped[bool] = mapped_column(
        Boolean, default=True, server_default=text("true"), unique=True
    )
    # Off by default: "/" keeps redirecting to the login page until an admin turns it on.
    is_enabled: Mapped[bool] = mapped_column(Boolean, default=False, server_default=text("false"))
    primary_color: Mapped[str] = mapped_column(String(7), default="#1d4ed8")
    accent_color: Mapped[str] = mapped_column(String(7), default="#f59e0b")
    favicon_media_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("cms_media.id", ondelete="RESTRICT")
    )
    contact_email: Mapped[str | None] = mapped_column(String(255))
    contact_phone: Mapped[str | None] = mapped_column(String(50))
    contact_address: Mapped[str | None] = mapped_column(String(1000))
    footer_text: Mapped[str | None] = mapped_column(String(1000))
    map_embed_url: Mapped[str | None] = mapped_column(String(2000))
    seo_description: Mapped[str | None] = mapped_column(String(300))
    show_apply_link: Mapped[bool] = mapped_column(
        Boolean, default=True, server_default=text("true")
    )
    # {"facebook": "https://...", ...}: keys from schemas.SOCIAL_NETWORKS, values http(s).
    social_links: Mapped[dict[str, str]] = mapped_column(JSONB, default=dict)
    # {"banners": true, "intro": true, "news": true, "events": true, "gallery": true}
    home_sections: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)

    favicon: Mapped[CmsMedia | None] = relationship(lazy="selectin")


# --- Pages ---------------------------------------------------------------------------------------


class CmsPage(IdMixin, TimestampMixin, SoftDeleteMixin, Base):
    __tablename__ = "cms_pages"
    __table_args__ = (_live_slug_index("cms_pages"),)

    title: Mapped[str] = mapped_column(String(200))
    slug: Mapped[str] = mapped_column(String(120))
    # "home" / "contact": created automatically, cannot be deleted, slug is fixed.
    system_key: Mapped[CmsSystemPage | None] = mapped_column(
        str_enum(CmsSystemPage, "cms_system_page"), unique=True
    )
    body_html: Mapped[str] = mapped_column(Text, default="", server_default="")
    seo_title: Mapped[str | None] = mapped_column(String(200))
    seo_description: Mapped[str | None] = mapped_column(String(300))
    featured_media_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("cms_media.id", ondelete="RESTRICT"), index=True
    )
    status: Mapped[CmsPublishStatus] = mapped_column(
        str_enum(CmsPublishStatus, "cms_publish_status"), default=CmsPublishStatus.DRAFT
    )
    publish_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    featured_media: Mapped[CmsMedia | None] = relationship(lazy="selectin")


# --- News ----------------------------------------------------------------------------------------


class CmsNews(IdMixin, TimestampMixin, SoftDeleteMixin, Base):
    __tablename__ = "cms_news"
    __table_args__ = (
        _live_slug_index("cms_news"),
        CheckConstraint(
            "expires_at IS NULL OR publish_at IS NULL OR expires_at > publish_at",
            name="expiry_after_publish",
        ),
    )

    title: Mapped[str] = mapped_column(String(200))
    slug: Mapped[str] = mapped_column(String(120))
    summary: Mapped[str | None] = mapped_column(String(500))
    body_html: Mapped[str] = mapped_column(Text, default="", server_default="")
    image_media_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("cms_media.id", ondelete="RESTRICT"), index=True
    )
    status: Mapped[CmsPublishStatus] = mapped_column(
        str_enum(CmsPublishStatus, "cms_publish_status"), default=CmsPublishStatus.DRAFT
    )
    publish_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), index=True)
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    image: Mapped[CmsMedia | None] = relationship(lazy="selectin")


# --- Events --------------------------------------------------------------------------------------


class CmsEvent(IdMixin, TimestampMixin, SoftDeleteMixin, Base):
    __tablename__ = "cms_events"
    __table_args__ = (
        _live_slug_index("cms_events"),
        CheckConstraint("end_date >= start_date", name="date_range"),
    )

    title: Mapped[str] = mapped_column(String(200))
    slug: Mapped[str] = mapped_column(String(120))
    summary: Mapped[str | None] = mapped_column(String(500))
    body_html: Mapped[str] = mapped_column(Text, default="", server_default="")
    venue: Mapped[str | None] = mapped_column(String(200))
    start_date: Mapped[date] = mapped_column(Date, index=True)
    end_date: Mapped[date] = mapped_column(Date)
    image_media_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("cms_media.id", ondelete="RESTRICT"), index=True
    )
    status: Mapped[CmsPublishStatus] = mapped_column(
        str_enum(CmsPublishStatus, "cms_publish_status"), default=CmsPublishStatus.DRAFT
    )
    publish_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    image: Mapped[CmsMedia | None] = relationship(lazy="selectin")


# --- Gallery -------------------------------------------------------------------------------------


class CmsGalleryAlbum(IdMixin, TimestampMixin, SoftDeleteMixin, Base):
    __tablename__ = "cms_gallery_albums"
    __table_args__ = (_live_slug_index("cms_gallery_albums"),)

    title: Mapped[str] = mapped_column(String(200))
    slug: Mapped[str] = mapped_column(String(120))
    description: Mapped[str | None] = mapped_column(String(2000))
    cover_media_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("cms_media.id", ondelete="RESTRICT"), index=True
    )
    status: Mapped[CmsPublishStatus] = mapped_column(
        str_enum(CmsPublishStatus, "cms_publish_status"), default=CmsPublishStatus.DRAFT
    )
    publish_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    cover: Mapped[CmsMedia | None] = relationship(lazy="selectin")


class CmsGalleryImage(IdMixin, TimestampMixin, Base):
    """An image of an album (link row owned by the album; the media stays in the library)."""

    __tablename__ = "cms_gallery_images"
    __table_args__ = (UniqueConstraint("album_id", "media_id"),)

    album_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("cms_gallery_albums.id", ondelete="RESTRICT"), index=True
    )
    media_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("cms_media.id", ondelete="RESTRICT"), index=True
    )
    caption: Mapped[str | None] = mapped_column(String(300))
    sort_order: Mapped[int] = mapped_column(Integer, default=0, server_default=text("0"))

    media: Mapped[CmsMedia] = relationship(lazy="selectin")


# --- Banners (home slider) -----------------------------------------------------------------------


class CmsBanner(IdMixin, TimestampMixin, Base):
    """A slide of the home-page carousel (presentation only: hard deleted)."""

    __tablename__ = "cms_banners"
    __table_args__ = (
        CheckConstraint(
            "ends_on IS NULL OR starts_on IS NULL OR ends_on >= starts_on", name="date_range"
        ),
    )

    title: Mapped[str | None] = mapped_column(String(200))
    caption: Mapped[str | None] = mapped_column(String(500))
    media_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("cms_media.id", ondelete="RESTRICT"), index=True
    )
    link_url: Mapped[str | None] = mapped_column(String(2000))
    link_label: Mapped[str | None] = mapped_column(String(100))
    sort_order: Mapped[int] = mapped_column(Integer, default=0, server_default=text("0"))
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, server_default=text("true"))
    starts_on: Mapped[date | None] = mapped_column(Date)
    ends_on: Mapped[date | None] = mapped_column(Date)

    media: Mapped[CmsMedia] = relationship(lazy="selectin")


# --- Menus ---------------------------------------------------------------------------------------


class CmsMenuItem(IdMixin, TimestampMixin, Base):
    """Header / footer navigation, two levels deep (a top-level item and its children)."""

    __tablename__ = "cms_menu_items"
    __table_args__ = (
        CheckConstraint("(link_type = 'page') = (page_id IS NOT NULL)", name="page_link"),
        CheckConstraint("(link_type = 'url') = (url IS NOT NULL)", name="url_link"),
        Index("ix_cms_menu_items_location_order", "location", "parent_id", "sort_order"),
    )

    location: Mapped[CmsMenuLocation] = mapped_column(
        str_enum(CmsMenuLocation, "cms_menu_location")
    )
    parent_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("cms_menu_items.id", ondelete="RESTRICT")
    )
    label: Mapped[str] = mapped_column(String(100))
    link_type: Mapped[CmsLinkType] = mapped_column(str_enum(CmsLinkType, "cms_link_type"))
    page_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("cms_pages.id", ondelete="RESTRICT"), index=True
    )
    url: Mapped[str | None] = mapped_column(String(2000))
    open_in_new_tab: Mapped[bool] = mapped_column(
        Boolean, default=False, server_default=text("false")
    )
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, server_default=text("true"))
    sort_order: Mapped[int] = mapped_column(Integer, default=0, server_default=text("0"))

    page: Mapped[CmsPage | None] = relationship(lazy="selectin")


# --- Contact form submissions --------------------------------------------------------------------


class CmsContactMessage(IdMixin, TimestampMixin, Base):
    __tablename__ = "cms_contact_messages"

    name: Mapped[str] = mapped_column(String(120))
    email: Mapped[str] = mapped_column(String(255))
    phone: Mapped[str | None] = mapped_column(String(50))
    subject: Mapped[str] = mapped_column(String(200))
    message: Mapped[str] = mapped_column(Text)
    status: Mapped[CmsContactStatus] = mapped_column(
        str_enum(CmsContactStatus, "cms_contact_status"),
        default=CmsContactStatus.NEW,
        index=True,
    )
    ip_address: Mapped[str | None] = mapped_column(String(64))
    user_agent: Mapped[str | None] = mapped_column(String(300))
    notified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
