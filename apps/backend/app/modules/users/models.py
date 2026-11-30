"""Login accounts for staff, students and parents (one table, ``user_type`` discriminator)."""

from __future__ import annotations

from datetime import datetime
from enum import StrEnum
from typing import TYPE_CHECKING

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    String,
    func,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.db import Base, IdMixin, SoftDeleteMixin, TimestampMixin, str_enum

if TYPE_CHECKING:
    from app.modules.roles.models import Role


class UserType(StrEnum):
    STAFF = "staff"
    STUDENT = "student"
    PARENT = "parent"


class User(IdMixin, TimestampMixin, SoftDeleteMixin, Base):
    __tablename__ = "users"
    __table_args__ = (
        Index("uq_users_username_lower", func.lower(text("username")), unique=True),
        Index(
            "uq_users_email_lower",
            func.lower(text("email")),
            unique=True,
            postgresql_where=text("email IS NOT NULL"),
        ),
        CheckConstraint(
            "(user_type = 'staff' AND student_id IS NULL AND guardian_id IS NULL)"
            " OR (user_type = 'student' AND student_id IS NOT NULL"
            " AND staff_id IS NULL AND guardian_id IS NULL AND role_id IS NULL)"
            " OR (user_type = 'parent' AND guardian_id IS NOT NULL"
            " AND staff_id IS NULL AND student_id IS NULL AND role_id IS NULL)",
            name="user_type_links",
        ),
    )

    username: Mapped[str] = mapped_column(String(100))
    email: Mapped[str | None] = mapped_column(String(255))
    password_hash: Mapped[str] = mapped_column(String(255))
    user_type: Mapped[UserType] = mapped_column(str_enum(UserType, "user_type"), index=True)
    role_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("roles.id", ondelete="RESTRICT"), index=True
    )
    staff_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("staff.id", ondelete="RESTRICT"), unique=True
    )
    student_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("students.id", ondelete="RESTRICT"), unique=True
    )
    guardian_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("guardians.id", ondelete="RESTRICT"), unique=True
    )
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, server_default=text("true"))
    must_change_password: Mapped[bool] = mapped_column(
        Boolean, default=False, server_default=text("false")
    )
    last_login_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    password_changed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    role: Mapped[Role | None] = relationship(lazy="selectin")

    @property
    def is_superadmin(self) -> bool:
        return bool(self.role and self.role.is_superadmin and self.role.is_active)
