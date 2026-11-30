"""Minimal read schemas for shared student models (the students module extends them)."""

from __future__ import annotations

from datetime import date

from app.core.schemas import ORMModel
from app.modules.core_staff.models import Gender
from app.modules.core_students.models import EnrollmentStatus, GuardianRelation


class StudentBrief(ORMModel):
    id: int
    admission_no: str
    full_name: str
    gender: Gender | None
    date_of_birth: date | None
    mobile_no: str | None
    email: str | None
    photo_file_id: int | None
    is_active: bool


class GuardianBrief(ORMModel):
    id: int
    display_name: str
    father_name: str | None
    mother_name: str | None
    guardian_is: GuardianRelation
    guardian_name: str | None
    guardian_phone: str | None
    guardian_email: str | None


class EnrollmentRead(ORMModel):
    id: int
    student_id: int
    academic_year_id: int
    class_section_id: int
    roll_no: str | None
    status: EnrollmentStatus
    enrolled_on: date | None
    left_on: date | None
