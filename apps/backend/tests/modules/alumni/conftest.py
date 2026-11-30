"""Alumni test helpers."""

from __future__ import annotations

from datetime import date
from typing import Any

from app.modules.academic_years.models import AcademicYear
from app.modules.core_academics.models import ClassSection
from app.modules.core_students.models import EnrollmentStatus, Student
from tests.factories import Factory

API = "/api/v1"


async def alumnus(
    factory: Factory,
    year: AcademicYear,
    cs: ClassSection | None = None,
    status: EnrollmentStatus = EnrollmentStatus.LEFT,
    **fields: Any,
) -> Student:
    """A student whose latest enrollment (in ``year``) is ``left``/``alumni``."""
    student = await factory.student(**fields)
    enrollment = await factory.enrollment(student, year=year, class_section=cs)
    enrollment.status = status
    enrollment.left_on = date(year.end_date.year, 3, 31)
    await factory.db.flush()
    return student
