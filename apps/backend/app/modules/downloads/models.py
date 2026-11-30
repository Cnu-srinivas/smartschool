"""Download center tables (legacy ``content_types``, ``upload_contents``, ``share_contents``,
``share_content_for``, ``share_upload_contents``, ``video_tutorial``,
``video_tutorial_class_sections``).

Deletes: content types, contents, shares and videos are soft deleted; a content type in use
by content, or content that is part of a live share, is refused (409). Link rows are owned
by their parent. Every FK is ``ON DELETE RESTRICT``.
"""

from __future__ import annotations

from datetime import date, datetime
from enum import StrEnum

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Index,
    String,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.db import Base, IdMixin, SoftDeleteMixin, TimestampMixin, str_enum
from app.modules.core_academics.models import ClassSection
from app.modules.downloads.video_urls import VideoProvider
from app.modules.files.models import StoredFile


class DownloadAudienceKind(StrEnum):
    ALL_STUDENTS = "all_students"
    ALL_PARENTS = "all_parents"
    ROLE = "role"  # staff holding a role
    CLASS_SECTION = "class_section"  # students of the class-section and their parents
    STUDENT = "student"  # one student and their parents


class DownloadContentType(IdMixin, TimestampMixin, SoftDeleteMixin, Base):
    __tablename__ = "downloads_content_types"
    __table_args__ = (
        Index(
            "uq_downloads_content_types_name_lower",
            func.lower(text("name")),
            unique=True,
            postgresql_where=text("deleted_at IS NULL"),
        ),
    )

    name: Mapped[str] = mapped_column(String(100))
    description: Mapped[str | None] = mapped_column(Text)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, server_default=text("true"))


class DownloadContent(IdMixin, TimestampMixin, SoftDeleteMixin, Base):
    """An uploaded file or an external link that can be shared."""

    __tablename__ = "downloads_contents"
    __table_args__ = (
        CheckConstraint(
            "(file_id IS NOT NULL AND external_url IS NULL) "
            "OR (file_id IS NULL AND external_url IS NOT NULL)",
            name="file_or_url",
        ),
    )

    title: Mapped[str] = mapped_column(String(200))
    content_type_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("downloads_content_types.id", ondelete="RESTRICT"), index=True
    )
    # Plain text.
    description: Mapped[str | None] = mapped_column(Text)
    file_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("files.id", ondelete="RESTRICT"), unique=True
    )
    external_url: Mapped[str | None] = mapped_column(String(500))
    uploaded_by_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("users.id", ondelete="RESTRICT")
    )

    content_type: Mapped[DownloadContentType] = relationship(lazy="selectin")
    file: Mapped[StoredFile | None] = relationship(lazy="selectin")


class DownloadShare(IdMixin, TimestampMixin, SoftDeleteMixin, Base):
    """A set of contents shared with audiences between two dates; optionally a public link."""

    __tablename__ = "downloads_shares"
    __table_args__ = (
        CheckConstraint("valid_until IS NULL OR valid_until >= share_date", name="dates_ordered"),
    )

    title: Mapped[str] = mapped_column(String(200))
    # Rich text, sanitised with the allowlist before storage.
    description: Mapped[str | None] = mapped_column(Text)
    share_date: Mapped[date] = mapped_column(Date, index=True)
    valid_until: Mapped[date | None] = mapped_column(Date)
    created_by_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("users.id", ondelete="RESTRICT")
    )
    # Public link: a random per-share token, stored only as its SHA-256 hash.
    public_token_hash: Mapped[str | None] = mapped_column(String(64), unique=True)
    public_expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    contents: Mapped[list[DownloadShareContent]] = relationship(
        lazy="selectin", order_by="DownloadShareContent.id"
    )
    audiences: Mapped[list[DownloadShareAudience]] = relationship(
        lazy="selectin", order_by="DownloadShareAudience.id"
    )


class DownloadShareContent(IdMixin, TimestampMixin, Base):
    __tablename__ = "downloads_share_contents"
    __table_args__ = (UniqueConstraint("share_id", "content_id"),)

    share_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("downloads_shares.id", ondelete="RESTRICT"), index=True
    )
    content_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("downloads_contents.id", ondelete="RESTRICT"), index=True
    )

    content: Mapped[DownloadContent] = relationship(lazy="selectin")


class DownloadShareAudience(IdMixin, TimestampMixin, Base):
    __tablename__ = "downloads_share_audiences"
    __table_args__ = (
        CheckConstraint(
            "(kind = 'role') = (role_id IS NOT NULL) "
            "AND (kind = 'class_section') = (class_section_id IS NOT NULL) "
            "AND (kind = 'student') = (student_id IS NOT NULL)",
            name="target_matches_kind",
        ),
        Index("ix_downloads_share_audiences_kind", "kind", "class_section_id", "student_id"),
    )

    share_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("downloads_shares.id", ondelete="RESTRICT"), index=True
    )
    kind: Mapped[DownloadAudienceKind] = mapped_column(
        str_enum(DownloadAudienceKind, "downloads_audience_kind")
    )
    role_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("roles.id", ondelete="RESTRICT")
    )
    class_section_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("class_sections.id", ondelete="RESTRICT")
    )
    student_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("students.id", ondelete="RESTRICT")
    )


class DownloadVideoTutorial(IdMixin, TimestampMixin, SoftDeleteMixin, Base):
    __tablename__ = "downloads_video_tutorials"

    title: Mapped[str] = mapped_column(String(200))
    provider: Mapped[VideoProvider] = mapped_column(
        str_enum(VideoProvider, "downloads_video_provider")
    )
    video_id: Mapped[str] = mapped_column(String(32))
    # Canonical watch URL; the embed / thumbnail URLs are derived from provider + id.
    video_url: Mapped[str] = mapped_column(String(500))
    # Rich text, sanitised with the allowlist before storage.
    description: Mapped[str | None] = mapped_column(Text)
    created_by_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("users.id", ondelete="RESTRICT")
    )

    class_section_links: Mapped[list[DownloadVideoClassSection]] = relationship(
        lazy="selectin", order_by="DownloadVideoClassSection.id"
    )


class DownloadVideoClassSection(IdMixin, TimestampMixin, Base):
    __tablename__ = "downloads_video_class_sections"
    __table_args__ = (UniqueConstraint("video_id", "class_section_id"),)

    video_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("downloads_video_tutorials.id", ondelete="RESTRICT"), index=True
    )
    class_section_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("class_sections.id", ondelete="RESTRICT"), index=True
    )

    class_section: Mapped[ClassSection] = relationship(lazy="selectin")
