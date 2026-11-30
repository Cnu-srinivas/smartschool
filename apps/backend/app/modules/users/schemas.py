from __future__ import annotations

from datetime import datetime

from pydantic import EmailStr, Field

from app.core.schemas import InputModel, ORMModel
from app.modules.roles.schemas import RoleBrief
from app.modules.users.models import UserType

USERNAME_PATTERN = r"^[A-Za-z0-9][A-Za-z0-9._@-]{2,99}$"


class UserRead(ORMModel):
    id: int
    username: str
    email: str | None
    full_name: str
    user_type: UserType
    role: RoleBrief | None
    staff_id: int | None
    student_id: int | None
    guardian_id: int | None
    is_active: bool
    must_change_password: bool
    last_login_at: datetime | None
    created_at: datetime


class UserCreate(InputModel):
    """Create a staff login account (student/parent accounts are created by the students
    module through ``users.service.create_user``)."""

    username: str = Field(pattern=USERNAME_PATTERN)
    email: EmailStr | None = None
    password: str = Field(min_length=1, max_length=128)
    role_id: int
    staff_id: int | None = None
    must_change_password: bool = True


class UserUpdate(InputModel):
    email: EmailStr | None = None
    role_id: int | None = None
    staff_id: int | None = None
    is_active: bool | None = None


class AdminPasswordReset(InputModel):
    new_password: str = Field(min_length=1, max_length=128)
    must_change_password: bool = True
