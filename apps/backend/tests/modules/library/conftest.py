"""Library test helpers."""

from __future__ import annotations

from datetime import date, timedelta
from decimal import Decimal
from typing import Any

import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.dashboard.service import school_today
from app.modules.library.models import (
    LibraryBook,
    LibraryBookCopy,
    LibraryCopyStatus,
    LibraryLoan,
    LibraryLoanStatus,
    LibraryMember,
    LibraryMemberType,
    LibraryPolicy,
)
from tests.factories import Factory, next_id

API = "/api/v1"


class LibFactory:
    def __init__(self, db: AsyncSession, factory: Factory) -> None:
        self.db = db
        self.factory = factory

    async def today(self) -> date:
        return await school_today(self.db)

    async def book(
        self, title: str | None = None, *, copies: int = 1, **fields: Any
    ) -> tuple[LibraryBook, list[LibraryBookCopy]]:
        n = next_id()
        book = LibraryBook(title=title or f"Book {n}", **fields)
        self.db.add(book)
        await self.db.flush()
        made = []
        for i in range(copies):
            copy = LibraryBookCopy(
                book_id=book.id, accession_no=f"T{n}-{i + 1}", status=LibraryCopyStatus.AVAILABLE
            )
            self.db.add(copy)
            made.append(copy)
        await self.db.flush()
        return book, made

    async def student_member(self, student: Any = None, **fields: Any) -> LibraryMember:
        student = student or await self.factory.student()
        member = LibraryMember(
            member_type=LibraryMemberType.STUDENT,
            student_id=student.id,
            card_no=fields.pop("card_no", f"CS{next_id()}"),
            joined_on=await self.today(),
            **fields,
        )
        self.db.add(member)
        await self.db.flush()
        return member

    async def staff_member(self, staff: Any = None, **fields: Any) -> LibraryMember:
        staff = staff or await self.factory.staff()
        member = LibraryMember(
            member_type=LibraryMemberType.STAFF,
            staff_id=staff.id,
            card_no=fields.pop("card_no", f"CT{next_id()}"),
            joined_on=await self.today(),
            **fields,
        )
        self.db.add(member)
        await self.db.flush()
        return member

    async def policy(
        self,
        member_type: LibraryMemberType = LibraryMemberType.STUDENT,
        *,
        max_books: int = 3,
        loan_days: int = 14,
        max_renewals: int = 1,
        fine_per_day: str = "0.00",
        max_fine: str | None = None,
        card_prefix: str = "LS",
    ) -> LibraryPolicy:
        row = LibraryPolicy(
            member_type=member_type,
            max_books=max_books,
            loan_days=loan_days,
            max_renewals=max_renewals,
            fine_per_day=Decimal(fine_per_day),
            max_fine=Decimal(max_fine) if max_fine is not None else None,
            card_prefix=card_prefix,
        )
        self.db.add(row)
        await self.db.flush()
        return row

    async def loan(
        self,
        member: LibraryMember,
        copy: LibraryBookCopy,
        *,
        issued_days_ago: int = 20,
        due_days_ago: int = 6,
    ) -> LibraryLoan:
        """An open loan created directly (to get past issue/due dates)."""
        today = await self.today()
        loan = LibraryLoan(
            copy_id=copy.id,
            book_id=copy.book_id,
            member_id=member.id,
            issued_on=today - timedelta(days=issued_days_ago),
            due_on=today - timedelta(days=due_days_ago),
            status=LibraryLoanStatus.ISSUED,
        )
        copy.status = LibraryCopyStatus.ISSUED
        self.db.add(loan)
        await self.db.flush()
        return loan


@pytest.fixture
def lib(db: AsyncSession, factory: Factory) -> LibFactory:
    return LibFactory(db, factory)
