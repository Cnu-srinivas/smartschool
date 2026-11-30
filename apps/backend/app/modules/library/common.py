"""Helpers shared by the library services: today, policies, member names, CSV."""

from __future__ import annotations

import csv
import io
from collections.abc import Iterable, Sequence
from datetime import date
from decimal import Decimal
from typing import Any

from fastapi.responses import Response
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.deps import get_school_settings_row
from app.core.errors import PermissionDenied
from app.modules.library import repository as repo
from app.modules.library.models import LibraryMemberType
from app.modules.library.schemas import LibraryPolicyRead

MODULE_KEY = "library"
CSV_ROW_LIMIT = 20000

DEFAULT_POLICIES: dict[LibraryMemberType, dict[str, Any]] = {
    LibraryMemberType.STUDENT: {
        "max_books": 3,
        "loan_days": 14,
        "max_renewals": 1,
        "fine_per_day": Decimal("0.00"),
        "max_fine": None,
        "card_prefix": "LS",
    },
    LibraryMemberType.STAFF: {
        "max_books": 5,
        "loan_days": 30,
        "max_renewals": 2,
        "fine_per_day": Decimal("0.00"),
        "max_fine": None,
        "card_prefix": "LT",
    },
}


async def today(db: AsyncSession) -> date:
    """The school's local date (settings timezone)."""
    from app.modules.dashboard.service import school_today

    return await school_today(db)


async def ensure_enabled(db: AsyncSession) -> None:
    from app.modules.settings.service import is_module_enabled

    if not await is_module_enabled(db, MODULE_KEY):
        raise PermissionDenied("The library module is switched off", code="module_disabled")


async def currency(db: AsyncSession) -> str:
    row = await get_school_settings_row(db)
    return row.currency_code if row else ""


async def effective_policy(db: AsyncSession, member_type: LibraryMemberType) -> LibraryPolicyRead:
    row = await repo.get_policy(db, member_type)
    if row is None:
        return LibraryPolicyRead(
            member_type=member_type, is_default=True, **DEFAULT_POLICIES[member_type]
        )
    return LibraryPolicyRead(
        member_type=row.member_type,
        max_books=row.max_books,
        loan_days=row.loan_days,
        max_renewals=row.max_renewals,
        fine_per_day=row.fine_per_day,
        max_fine=row.max_fine,
        card_prefix=row.card_prefix,
    )


def type_permission(member_type: LibraryMemberType) -> str:
    return (
        "library_member_student"
        if member_type is LibraryMemberType.STUDENT
        else "library_member_staff"
    )


class PersonColumns:
    """The member-name columns selected by ``repository.member_name_columns()``."""

    def __init__(self, values: Sequence[Any]) -> None:
        (
            self.s_first,
            self.s_middle,
            self.s_last,
            self.admission_no,
            self.s_active,
            self.s_deleted,
            self.t_first,
            self.t_last,
            self.employee_id,
            self.t_active,
            self.t_deleted,
        ) = values

    @property
    def full_name(self) -> str:
        if self.s_first is not None:
            return " ".join(p for p in (self.s_first, self.s_middle, self.s_last) if p)
        return " ".join(p for p in (self.t_first, self.t_last) if p)

    @property
    def code(self) -> str | None:
        return self.admission_no if self.s_first is not None else self.employee_id

    @property
    def active(self) -> bool:
        if self.s_first is not None:
            return bool(self.s_active) and self.s_deleted is None
        return bool(self.t_active) and self.t_deleted is None


def csv_safe(value: object) -> object:
    """Neutralise spreadsheet formula injection in exported cells."""
    if isinstance(value, str) and value[:1] in ("=", "+", "-", "@", "\t", "\r"):
        return "'" + value
    if isinstance(value, Decimal):
        return format(value, "f")
    return "" if value is None else value


def csv_response(
    header: Sequence[str], rows: Iterable[Sequence[object]], filename: str
) -> Response:
    out = io.StringIO()
    writer = csv.writer(out)
    writer.writerow(header)
    for row in rows:
        writer.writerow([csv_safe(v) for v in row])
    return Response(
        content="﻿" + out.getvalue(),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )
