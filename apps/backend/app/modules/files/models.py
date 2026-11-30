"""Metadata for uploaded files. Bytes live in the configured Storage backend."""

from __future__ import annotations

from sqlalchemy import BigInteger, Boolean, ForeignKey, String, text
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base, IdMixin, SoftDeleteMixin, TimestampMixin


class StoredFile(IdMixin, TimestampMixin, SoftDeleteMixin, Base):
    __tablename__ = "files"

    storage_key: Mapped[str] = mapped_column(String(512), unique=True)
    original_name: Mapped[str] = mapped_column(String(255))
    content_type: Mapped[str] = mapped_column(String(100))
    extension: Mapped[str] = mapped_column(String(16))
    size_bytes: Mapped[int] = mapped_column(BigInteger)
    sha256: Mapped[str] = mapped_column(String(64))
    # Free-form purpose tag set by the owning module, e.g. "school_logo", "student_photo".
    category: Mapped[str] = mapped_column(String(50), default="general", index=True)
    # Public files (e.g. the school logo) may be served to anonymous users via signed URLs.
    is_public: Mapped[bool] = mapped_column(Boolean, default=False, server_default=text("false"))
    uploaded_by_id: Mapped[int | None] = mapped_column(
        # use_alter breaks the users -> staff/students -> files -> users FK cycle.
        BigInteger,
        ForeignKey("users.id", ondelete="RESTRICT", use_alter=True),
        index=True,
    )
