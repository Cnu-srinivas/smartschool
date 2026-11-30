"""Test data builders. Import in tests via the ``factory`` fixture (see tests/README.md)."""

from __future__ import annotations

import itertools
from collections.abc import Iterable
from datetime import date

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db import utcnow
from app.core.security import create_access_token, hash_password
from app.modules.academic_years.models import AcademicYear
from app.modules.core_academics.models import ClassSection, SchoolClass, Section
from app.modules.core_staff.models import Staff
from app.modules.core_students.models import Enrollment, Guardian, Student, StudentGuardian
from app.modules.roles.models import Permission, Role, RolePermission
from app.modules.settings.models import SchoolSettings
from app.modules.users.models import User, UserType

DEFAULT_PASSWORD = "Passw0rd-123"
_seq = itertools.count(1)


def next_id() -> int:
    return next(_seq)


def auth_headers(user: User) -> dict[str, str]:
    token, _ = create_access_token(user.id)
    return {"Authorization": f"Bearer {token}"}


class Factory:
    def __init__(self, db: AsyncSession) -> None:
        self.db = db

    # --- RBAC ------------------------------------------------------------------------------

    async def role(
        self, permissions: Iterable[str] = (), *, name: str | None = None, **fields: object
    ) -> Role:
        role = Role(name=name or f"Role {next_id()}", **fields)
        self.db.add(role)
        await self.db.flush()
        wanted = set(permissions)
        if wanted:
            perms = [p for p in (await self.db.execute(select(Permission))).scalars()
                     if p.key in wanted]  # fmt: skip
            missing = wanted - {p.key for p in perms}
            if missing:
                raise ValueError(f"Unknown permissions: {sorted(missing)}")
            self.db.add_all(RolePermission(role_id=role.id, permission_id=p.id) for p in perms)
            await self.db.flush()
        await self.db.refresh(role, attribute_names=["permissions"])
        return role

    async def superadmin_role(self) -> Role:
        stmt = select(Role).where(Role.is_superadmin.is_(True)).limit(1)
        role = (await self.db.execute(stmt)).scalar_one_or_none()
        return role or await self.role(name="Super Admin", is_superadmin=True, is_system=True)

    # --- People ----------------------------------------------------------------------------

    async def staff(self, **fields: object) -> Staff:
        n = next_id()
        values: dict[str, object] = {"employee_id": f"EMP{n:05d}", "first_name": f"Staff{n}"}
        values.update(fields)
        staff = Staff(**values)
        self.db.add(staff)
        await self.db.flush()
        return staff

    async def student(self, **fields: object) -> Student:
        n = next_id()
        values: dict[str, object] = {"admission_no": f"ADM{n:05d}", "first_name": f"Student{n}"}
        values.update(fields)
        student = Student(**values)
        self.db.add(student)
        await self.db.flush()
        return student

    async def guardian(self, children: Iterable[Student] = (), **fields: object) -> Guardian:
        values: dict[str, object] = {"guardian_name": f"Guardian{next_id()}"}
        values.update(fields)
        guardian = Guardian(**values)
        self.db.add(guardian)
        await self.db.flush()
        for i, child in enumerate(children):
            self.db.add(
                StudentGuardian(student_id=child.id, guardian_id=guardian.id, is_primary=i == 0)
            )
        await self.db.flush()
        return guardian

    async def user(
        self,
        *,
        permissions: Iterable[str] = (),
        superadmin: bool = False,
        role: Role | None = None,
        user_type: UserType = UserType.STAFF,
        username: str | None = None,
        email: str | None = None,
        password: str = DEFAULT_PASSWORD,
        is_active: bool = True,
        student: Student | None = None,
        guardian: Guardian | None = None,
        staff: Staff | None = None,
    ) -> User:
        """Create a login. Staff users get a fresh role with ``permissions`` (or ``role``)."""
        n = next_id()
        role_id = None
        staff_id = None
        if user_type is UserType.STAFF:
            if superadmin:
                role = await self.superadmin_role()
            elif role is None:
                role = await self.role(permissions)
            role_id = role.id
            staff_id = (staff or await self.staff()).id
        elif user_type is UserType.STUDENT:
            student = student or await self.student()
        elif user_type is UserType.PARENT:
            guardian = guardian or await self.guardian()
        user = User(
            username=username or f"user{n}",
            email=email,
            password_hash=hash_password(password),
            user_type=user_type,
            role_id=role_id,
            staff_id=staff_id,
            student_id=student.id if student and user_type is UserType.STUDENT else None,
            guardian_id=guardian.id if guardian and user_type is UserType.PARENT else None,
            is_active=is_active,
            password_changed_at=utcnow(),
        )
        self.db.add(user)
        await self.db.flush()
        await self.db.refresh(user, attribute_names=["role"])
        return user

    # --- Academics -------------------------------------------------------------------------

    async def academic_year(self, name: str | None = None, **fields: object) -> AcademicYear:
        n = next_id()
        values: dict[str, object] = {
            "name": name or f"T{n:04d}",
            "start_date": date(2000 + n % 90, 4, 1),
            "end_date": date(2001 + n % 90, 3, 31),
        }
        values.update(fields)
        year = AcademicYear(**values)
        self.db.add(year)
        await self.db.flush()
        return year

    async def current_academic_year(self) -> AcademicYear:
        settings = (await self.db.execute(select(SchoolSettings))).scalar_one()
        assert settings.current_academic_year_id is not None
        year = await self.db.get(AcademicYear, settings.current_academic_year_id)
        assert year is not None
        return year

    async def class_section(
        self, class_name: str | None = None, section: str = "A"
    ) -> ClassSection:
        n = next_id()
        school_class = SchoolClass(name=class_name or f"Class {n}")
        sec = Section(name=f"{section}{n}")
        self.db.add_all([school_class, sec])
        await self.db.flush()
        cs = ClassSection(class_id=school_class.id, section_id=sec.id)
        self.db.add(cs)
        await self.db.flush()
        await self.db.refresh(cs, attribute_names=["school_class", "section"])
        return cs

    async def enrollment(
        self,
        student: Student,
        *,
        year: AcademicYear | None = None,
        class_section: ClassSection | None = None,
        roll_no: str | None = None,
    ) -> Enrollment:
        year = year or await self.current_academic_year()
        class_section = class_section or await self.class_section()
        enrollment = Enrollment(
            student_id=student.id,
            academic_year_id=year.id,
            class_section_id=class_section.id,
            roll_no=roll_no,
            enrolled_on=utcnow().date(),
        )
        self.db.add(enrollment)
        await self.db.flush()
        await self.db.refresh(enrollment, attribute_names=["class_section"])
        return enrollment
