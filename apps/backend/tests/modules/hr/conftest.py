"""HR test helpers."""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import Any

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.academic_years.models import AcademicYear
from app.modules.core_staff.models import Department, Designation, Staff
from app.modules.hr.models import (
    CalcType,
    ComponentKind,
    LeaveAllocation,
    LeaveRequest,
    LeaveStatus,
    LeaveType,
    SalaryComponent,
)
from app.modules.settings.models import SchoolSettings
from tests.factories import Factory, next_id

API = "/api/v1"


class HrFactory:
    def __init__(self, db: AsyncSession, factory: Factory) -> None:
        self.db = db
        self.factory = factory

    async def department(self, name: str | None = None) -> Department:
        obj = Department(name=name or f"Dept {next_id()}")
        self.db.add(obj)
        await self.db.flush()
        return obj

    async def designation(self, name: str | None = None) -> Designation:
        obj = Designation(name=name or f"Desig {next_id()}")
        self.db.add(obj)
        await self.db.flush()
        return obj

    async def staff(self, **fields: Any) -> Staff:
        return await self.factory.staff(**fields)

    async def leave_type(self, name: str | None = None, *, is_paid: bool = True) -> LeaveType:
        obj = LeaveType(name=name or f"Leave {next_id()}", is_paid=is_paid)
        self.db.add(obj)
        await self.db.flush()
        return obj

    async def allocate(
        self,
        leave_type: LeaveType,
        days: str | int,
        *,
        staff: Staff | None = None,
        role_id: int | None = None,
        year: AcademicYear | None = None,
    ) -> LeaveAllocation:
        year = year or await self.factory.current_academic_year()
        obj = LeaveAllocation(
            academic_year_id=year.id,
            leave_type_id=leave_type.id,
            staff_id=staff.id if staff else None,
            role_id=role_id,
            days=Decimal(str(days)),
        )
        self.db.add(obj)
        await self.db.flush()
        return obj

    async def leave(
        self,
        staff: Staff,
        leave_type: LeaveType,
        start: date,
        end: date,
        days: str | int,
        status: LeaveStatus = LeaveStatus.APPROVED,
        year: AcademicYear | None = None,
    ) -> LeaveRequest:
        year = year or await self.factory.current_academic_year()
        obj = LeaveRequest(
            staff_id=staff.id,
            leave_type_id=leave_type.id,
            academic_year_id=year.id,
            start_date=start,
            end_date=end,
            days=Decimal(str(days)),
            status=status,
        )
        self.db.add(obj)
        await self.db.flush()
        return obj

    async def component(
        self, staff: Staff, name: str, kind: ComponentKind, calc: CalcType, value: str
    ) -> SalaryComponent:
        obj = SalaryComponent(
            staff_id=staff.id, name=name, kind=kind, calc_type=calc, value=Decimal(value)
        )
        self.db.add(obj)
        await self.db.flush()
        return obj

    async def set_hr_settings(self, **values: Any) -> None:
        row = (await self.db.execute(select(SchoolSettings))).scalar_one()
        extra = dict(row.extra or {})
        extra["hr"] = {**extra.get("hr", {}), **values}
        row.extra = extra
        await self.db.flush()


@pytest.fixture
def hr(db: AsyncSession, factory: Factory) -> HrFactory:
    return HrFactory(db, factory)


def error_code(response: Any) -> str:
    return response.json()["error"]["code"]
