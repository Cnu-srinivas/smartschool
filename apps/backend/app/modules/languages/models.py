"""Languages offered by the UI, per-key translation overrides and users' language choice.

The UI strings live in the frontend bundle (``apps/frontend/src/messages/<locale>.json``).
This module stores which languages are offered (bundled ones plus custom ones that start
from English), their RTL flag, and per-key overrides that the frontend merges over the
bundled messages. The school default language is ``school_settings.locale``.
"""

from __future__ import annotations

from sqlalchemy import BigInteger, Boolean, ForeignKey, String, Text, UniqueConstraint, text
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base, IdMixin, TimestampMixin


class LanguageLocale(IdMixin, TimestampMixin, Base):
    __tablename__ = "language_locales"

    code: Mapped[str] = mapped_column(String(16), unique=True)
    name: Mapped[str] = mapped_column(String(100))
    native_name: Mapped[str | None] = mapped_column(String(100))
    is_rtl: Mapped[bool] = mapped_column(Boolean, default=False, server_default=text("false"))
    # Offered in the language switchers.
    is_enabled: Mapped[bool] = mapped_column(Boolean, default=True, server_default=text("true"))
    # Shipped with the frontend bundle (cannot be deleted).
    is_builtin: Mapped[bool] = mapped_column(Boolean, default=False, server_default=text("false"))


class LanguageOverride(IdMixin, TimestampMixin, Base):
    """One translated string: ``messages[namespace][key]`` (``key`` may be dotted for nested
    message objects, e.g. ``items.sms_settings`` in the ``nav`` namespace)."""

    __tablename__ = "language_overrides"
    __table_args__ = (UniqueConstraint("language_id", "namespace", "key"),)

    language_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("language_locales.id", ondelete="RESTRICT"), index=True
    )
    namespace: Mapped[str] = mapped_column(String(64))
    key: Mapped[str] = mapped_column(String(200))
    value: Mapped[str] = mapped_column(Text)
    updated_by_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("users.id", ondelete="RESTRICT")
    )


class LanguageUserPreference(IdMixin, TimestampMixin, Base):
    """A user's own language (falls back to the school default when it is not enabled)."""

    __tablename__ = "language_user_preferences"

    user_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("users.id", ondelete="RESTRICT"), unique=True
    )
    locale: Mapped[str] = mapped_column(String(16))
