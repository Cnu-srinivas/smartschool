from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass

import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.communications import jobs
from app.modules.core_academics.models import ClassSection
from app.modules.core_students.models import Guardian, Student
from app.modules.users.models import User, UserType
from tests.factories import Factory


@dataclass
class Family:
    class_section: ClassSection
    student: Student
    guardian: Guardian
    student_user: User
    parent_user: User


@pytest.fixture
def make_family(factory: Factory):
    async def _make(
        *,
        class_section: ClassSection | None = None,
        student_email: str | None = "kid@example.com",
        student_phone: str | None = "+15550001",
        guardian_email: str | None = "parent@example.com",
        guardian_phone: str | None = "+15550002",
        **student_fields: object,
    ) -> Family:
        cs = class_section or await factory.class_section()
        student = await factory.student(
            email=student_email, mobile_no=student_phone, **student_fields
        )
        await factory.enrollment(student, class_section=cs)
        guardian = await factory.guardian(
            children=[student], guardian_email=guardian_email, guardian_phone=guardian_phone
        )
        student_user = await factory.user(user_type=UserType.STUDENT, student=student)
        parent_user = await factory.user(user_type=UserType.PARENT, guardian=guardian)
        return Family(cs, student, guardian, student_user, parent_user)

    return _make


@pytest.fixture
def job_session(db: AsyncSession, monkeypatch: pytest.MonkeyPatch) -> AsyncSession:
    """Make ARQ jobs use the test session (bound to the rolled-back transaction)."""

    @asynccontextmanager
    async def _session() -> AsyncIterator[AsyncSession]:
        yield db

    monkeypatch.setattr(jobs, "open_session", _session)
    return db
