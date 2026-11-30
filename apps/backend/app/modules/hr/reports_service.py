"""HR reports: the staff report (legacy ``report/staff_report``, with B4/Q6 fixed)."""

from __future__ import annotations

import csv
import io
from datetime import date
from decimal import Decimal
from typing import Literal

from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.academic_years.models import AcademicYear
from app.modules.core_staff.models import Staff
from app.modules.hr import repository as repo
from app.modules.hr.common import accounts_for, csv_safe
from app.modules.hr.schemas import StaffReport, StaffReportRow

StatusFilter = Literal["active", "disabled", "all"]


async def staff_report(
    db: AsyncSession,
    year: AcademicYear,
    *,
    status: StatusFilter = "active",
    joined_from: date | None = None,
    joined_to: date | None = None,
    department_id: int | None = None,
    designation_id: int | None = None,
    role_id: int | None = None,
) -> StaffReport:
    is_active = {"active": True, "disabled": False, "all": None}[status]
    stmt = repo.staff_list_stmt(
        search=None,
        is_active=is_active,
        department_id=department_id,
        designation_id=designation_id,
        role_id=role_id,
    )
    if joined_from is not None:
        stmt = stmt.where(Staff.date_of_joining >= joined_from)
    if joined_to is not None:
        stmt = stmt.where(Staff.date_of_joining <= joined_to)
    staff = list((await db.execute(stmt.order_by(Staff.first_name, Staff.id))).scalars())
    accounts = await accounts_for(db, [s.id for s in staff])
    types = {t.id: t.name for t in await repo.leave_types(db)}
    role_allocs: dict[int, dict[str, Decimal]] = {}
    rows = []
    for s in staff:
        account = accounts.get(s.id)
        allocs: dict[str, Decimal] = {}
        if account is not None and account.role_id is not None:
            if account.role_id not in role_allocs:
                role_allocs[account.role_id] = {
                    types[a.leave_type_id]: a.days
                    for a in await repo.allocations_for(db, year.id, role_id=account.role_id)
                    if a.leave_type_id in types
                }
            allocs.update(role_allocs[account.role_id])
        for a in await repo.allocations_for(db, year.id, staff_id=s.id):
            if a.leave_type_id in types:
                allocs[types[a.leave_type_id]] = a.days
        rows.append(
            StaffReportRow(
                staff_id=s.id,
                employee_id=s.employee_id,
                full_name=s.full_name,
                email=s.email,
                phone=s.phone,
                gender=s.gender,
                department=s.department.name if s.department else None,
                designation=s.designation.name if s.designation else None,
                role=account.role.name if account and account.role else None,
                date_of_joining=s.date_of_joining,
                contract_type=s.contract_type,
                basic_salary=s.basic_salary,
                is_active=s.is_active,
                leave_allocations=allocs,
            )
        )
    return StaffReport(total=len(rows), rows=rows)


def staff_report_csv(report: StaffReport) -> str:
    leave_names = sorted({name for r in report.rows for name in r.leave_allocations})
    out = io.StringIO()
    writer = csv.writer(out)
    writer.writerow(
        [
            "employee_id",
            "name",
            "email",
            "phone",
            "gender",
            "department",
            "designation",
            "role",
            "date_of_joining",
            "contract_type",
            "basic_salary",
            "status",
            *leave_names,
        ]
    )
    for r in report.rows:
        writer.writerow(
            [
                csv_safe(r.employee_id),
                csv_safe(r.full_name),
                csv_safe(r.email or ""),
                csv_safe(r.phone or ""),
                r.gender.value if r.gender else "",
                csv_safe(r.department or ""),
                csv_safe(r.designation or ""),
                csv_safe(r.role or ""),
                r.date_of_joining or "",
                r.contract_type.value if r.contract_type else "",
                r.basic_salary,
                "active" if r.is_active else "disabled",
                *(r.leave_allocations.get(n, "") for n in leave_names),
            ]
        )
    return out.getvalue()
