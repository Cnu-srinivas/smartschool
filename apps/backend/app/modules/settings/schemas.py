from __future__ import annotations

import re
from datetime import datetime
from typing import Any
from zoneinfo import available_timezones

from pydantic import BaseModel, EmailStr, Field, field_validator

from app.core.schemas import InputModel
from app.modules.academic_years.schemas import AcademicYearBrief
from app.modules.settings.models import AttendanceMode, CurrencyPosition

DATE_FORMATS = (
    "YYYY-MM-DD",
    "DD-MM-YYYY",
    "MM-DD-YYYY",
    "DD/MM/YYYY",
    "MM/DD/YYYY",
    "YYYY/MM/DD",
    "DD.MM.YYYY",
    "DD MMM YYYY",
)
_LOCALE_RE = re.compile(r"^[a-z]{2,3}(-[A-Za-z]{2,4})?$")


class SchoolSettingsRead(BaseModel):
    name: str
    code: str | None
    address: str | None
    phone: str | None
    email: str | None
    website: str | None
    logo_file_id: int | None
    logo_url: str | None
    currency_code: str
    currency_symbol: str
    currency_position: CurrencyPosition
    timezone: str
    date_format: str
    locale: str
    is_rtl: bool
    start_month: int
    week_start_day: int
    current_academic_year: AcademicYearBrief | None
    attendance_mode: AttendanceMode
    modules: dict[str, bool]
    student_portal: dict[str, bool]
    parent_portal: dict[str, bool]
    student_panel_login: bool
    parent_panel_login: bool
    maintenance_mode: bool
    extra: dict[str, Any]
    updated_at: datetime


class PublicSettingsRead(BaseModel):
    """Safe subset for the login page and portal shell (no auth required)."""

    name: str
    logo_url: str | None
    locale: str
    is_rtl: bool
    timezone: str
    date_format: str
    currency_code: str
    currency_symbol: str
    currency_position: CurrencyPosition
    student_panel_login: bool
    parent_panel_login: bool
    maintenance_mode: bool
    # Non-sensitive feature flags every signed-in user needs (nav filtering, portal shell).
    week_start_day: int
    attendance_mode: AttendanceMode
    modules: dict[str, bool]
    student_portal: dict[str, bool]
    parent_portal: dict[str, bool]


class ModuleSettingsRead(BaseModel):
    """GET /settings/modules (module_setting:view)."""

    modules: dict[str, bool]
    student_portal: dict[str, bool]
    parent_portal: dict[str, bool]
    updated_at: datetime


class SchoolSettingsUpdate(InputModel):
    name: str | None = Field(default=None, min_length=2, max_length=200)
    code: str | None = Field(default=None, max_length=50)
    address: str | None = Field(default=None, max_length=2000)
    phone: str | None = Field(default=None, max_length=50)
    email: EmailStr | None = None
    website: str | None = Field(default=None, max_length=255)
    logo_file_id: int | None = None
    currency_code: str | None = Field(default=None, pattern=r"^[A-Za-z]{3}$")
    currency_symbol: str | None = Field(default=None, min_length=1, max_length=8)
    currency_position: CurrencyPosition | None = None
    timezone: str | None = None
    date_format: str | None = None
    locale: str | None = None
    is_rtl: bool | None = None
    start_month: int | None = Field(default=None, ge=1, le=12)
    week_start_day: int | None = Field(default=None, ge=0, le=6)
    current_academic_year_id: int | None = None
    attendance_mode: AttendanceMode | None = None
    student_panel_login: bool | None = None
    parent_panel_login: bool | None = None
    maintenance_mode: bool | None = None
    extra: dict[str, dict[str, Any]] | None = Field(
        default=None, description="Shallow-merged per module key"
    )

    @field_validator("currency_code")
    @classmethod
    def _upper(cls, value: str | None) -> str | None:
        return value.upper() if value else value

    @field_validator("timezone")
    @classmethod
    def _tz(cls, value: str | None) -> str | None:
        if value is not None and value not in available_timezones():
            raise ValueError("Unknown timezone")
        return value

    @field_validator("date_format")
    @classmethod
    def _date_format(cls, value: str | None) -> str | None:
        if value is not None and value not in DATE_FORMATS:
            raise ValueError(f"date_format must be one of {', '.join(DATE_FORMATS)}")
        return value

    @field_validator("locale")
    @classmethod
    def _locale(cls, value: str | None) -> str | None:
        if value is not None and not _LOCALE_RE.match(value):
            raise ValueError("Invalid locale (expected e.g. 'en' or 'pt-BR')")
        return value


class ModuleSettingsUpdate(InputModel):
    modules: dict[str, bool] | None = None
    student_portal: dict[str, bool] | None = None
    parent_portal: dict[str, bool] | None = None
