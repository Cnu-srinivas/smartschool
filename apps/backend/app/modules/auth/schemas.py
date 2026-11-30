from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

from app.core.schemas import InputModel
from app.modules.academic_years.schemas import AcademicYearBrief
from app.modules.roles.schemas import RoleBrief


class LoginRequest(InputModel):
    username: str = Field(min_length=1, max_length=255, description="Username or email")
    password: str = Field(min_length=1, max_length=256)


class ChildRead(BaseModel):
    student_id: int
    full_name: str
    class_section_label: str | None
    enrollment_id: int | None


class MeRead(BaseModel):
    id: int
    username: str
    email: str | None
    full_name: str
    user_type: Literal["staff", "student", "parent"]
    role: RoleBrief | None
    permissions: list[str] = Field(description="'resource:action' keys; superadmin gets all")
    children: list[ChildRead] = Field(description="Linked children (parents only)")
    student_id: int | None = Field(description="Own student id (students only)")
    staff_id: int | None = Field(
        default=None, description="Linked staff record id (staff accounts only, when linked)"
    )
    academic_year: AcademicYearBrief | None = Field(description="School's current academic year")
    must_change_password: bool = False


class TokenResponse(BaseModel):
    access_token: str
    token_type: Literal["bearer"] = "bearer"
    expires_in: int = Field(description="Access token lifetime in seconds")
    user: MeRead


class ForgotPasswordRequest(InputModel):
    email_or_username: str = Field(min_length=1, max_length=255)


class ResetPasswordRequest(InputModel):
    token: str = Field(min_length=20, max_length=200)
    new_password: str = Field(min_length=1, max_length=128)


class ChangePasswordRequest(InputModel):
    current_password: str = Field(min_length=1, max_length=256)
    new_password: str = Field(min_length=1, max_length=128)
