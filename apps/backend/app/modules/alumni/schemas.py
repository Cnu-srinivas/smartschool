"""Request/response models for alumni, alumni events and the alumni report."""

from __future__ import annotations

from datetime import date, datetime
from enum import StrEnum
from typing import Annotated, Literal

from pydantic import BaseModel, EmailStr, Field, model_validator

from app.core.schemas import InputModel
from app.modules.core_staff.models import Gender


class AlumniStatus(StrEnum):
    ALUMNI = "alumni"
    LEFT = "left"


Short = Annotated[str | None, Field(max_length=200)]


class AlumniProfileRead(BaseModel):
    current_email: str | None
    current_phone: str | None
    occupation: str | None
    organisation: str | None
    address: str | None
    notes: str | None
    photo_file_id: int | None
    photo_url: str | None
    updated_at: datetime


class AlumniRead(BaseModel):
    student_id: int
    admission_no: str
    full_name: str
    gender: Gender | None
    status: AlumniStatus
    left_on: date | None
    pass_out_year_id: int
    pass_out_year: str
    class_id: int
    class_name: str
    section_name: str
    class_section_id: int
    class_section_label: str
    student_email: str | None
    student_phone: str | None
    contact_email: str | None
    contact_phone: str | None
    profile: AlumniProfileRead | None


class AlumniProfileUpdate(InputModel):
    current_email: EmailStr | None = None
    current_phone: Annotated[str | None, Field(max_length=30, pattern=r"^[0-9+()\-. ]*$")] = None
    occupation: Annotated[str | None, Field(max_length=150)] = None
    organisation: Short = None
    address: Annotated[str | None, Field(max_length=1000)] = None
    notes: Annotated[str | None, Field(max_length=2000)] = None


class AlumniOption(BaseModel):
    id: int
    name: str


class AlumniFilters(BaseModel):
    pass_out_years: list[AlumniOption]
    classes: list[AlumniOption]


# --- Events ----------------------------------------------------------------------------------


class AlumniEventCreate(InputModel):
    title: Annotated[str, Field(min_length=1, max_length=200)]
    event_date: date
    end_date: date | None = None
    venue: Short = None
    description_html: Annotated[str, Field(max_length=50_000)] = ""
    pass_out_year_id: Annotated[int | None, Field(ge=1)] = None
    class_id: Annotated[int | None, Field(ge=1)] = None
    is_active: bool = True

    @model_validator(mode="after")
    def _dates(self) -> AlumniEventCreate:
        if self.end_date is not None and self.end_date < self.event_date:
            raise ValueError("end_date must be on or after event_date")
        return self


class AlumniEventUpdate(InputModel):
    title: Annotated[str | None, Field(min_length=1, max_length=200)] = None
    event_date: date | None = None
    end_date: date | None = None
    venue: Short = None
    description_html: Annotated[str | None, Field(max_length=50_000)] = None
    pass_out_year_id: Annotated[int | None, Field(ge=1)] = None
    class_id: Annotated[int | None, Field(ge=1)] = None
    is_active: bool | None = None


class AlumniEventPhotoRead(BaseModel):
    id: int
    file_id: int
    caption: str | None
    url: str


class AlumniEventRead(BaseModel):
    id: int
    title: str
    event_date: date
    end_date: date | None
    venue: str | None
    description_html: str
    pass_out_year_id: int | None
    pass_out_year: str | None
    class_id: int | None
    class_name: str | None
    audience: Literal["all", "filtered"]
    is_active: bool
    notified_at: datetime | None
    notification_round: int
    photos: list[AlumniEventPhotoRead]
    created_at: datetime
    updated_at: datetime


class AlumniEventNotify(InputModel):
    channels: Annotated[list[Literal["email", "sms"]], Field(min_length=1, max_length=2)]
    # False: alumni who already received this event are skipped (idempotent re-send).
    # True: start a new round (e.g. after the date changed) and send to everybody again.
    resend: bool = False


class AlumniEventNotifyResult(BaseModel):
    recipients: int
    queued: int
    skipped: int
    failed: int
    duplicates: int
    channels: list[str]
