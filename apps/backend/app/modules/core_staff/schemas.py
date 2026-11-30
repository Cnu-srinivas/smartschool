"""Minimal read schemas for shared staff models (the hr module extends them)."""

from __future__ import annotations

from datetime import date

from app.core.schemas import ORMModel
from app.modules.core_staff.models import Gender


class DepartmentRead(ORMModel):
    id: int
    name: str
    is_active: bool


class DesignationRead(ORMModel):
    id: int
    name: str
    is_active: bool


class StaffBrief(ORMModel):
    id: int
    employee_id: str
    full_name: str
    email: str | None
    phone: str | None
    gender: Gender | None
    department: DepartmentRead | None
    designation: DesignationRead | None
    date_of_joining: date | None
    photo_file_id: int | None
    is_active: bool
