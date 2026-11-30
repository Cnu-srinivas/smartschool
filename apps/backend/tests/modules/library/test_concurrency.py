"""Two desks issuing at the same moment: the row locks let exactly one of them win."""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator
from datetime import date
from typing import Any

import pytest
from sqlalchemy import delete, select, text
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, create_async_engine
from sqlalchemy.pool import NullPool

from app.core.db import utcnow
from app.core.errors import Conflict
from app.modules.core_students.models import Student
from app.modules.library import loans
from app.modules.library.models import (
    LibraryBook,
    LibraryBookCopy,
    LibraryLoan,
    LibraryMember,
    LibraryMemberType,
    LibraryPolicy,
)
from app.modules.library.schemas import LibraryIssueCreate
from tests.conftest import TEST_DATABASE_URL


@pytest.fixture
async def committed() -> AsyncIterator[tuple[AsyncEngine, dict[str, Any]]]:
    """Two members, two titles with one copy each, and a 1-book limit, all committed."""
    engine = create_async_engine(TEST_DATABASE_URL, poolclass=NullPool)
    tag = utcnow().strftime("%H%M%S%f")
    async with AsyncSession(engine, expire_on_commit=False) as db:
        assert (
            await db.execute(
                select(LibraryPolicy).where(LibraryPolicy.member_type == LibraryMemberType.STUDENT)
            )
        ).scalar_one_or_none() is None
        policy = LibraryPolicy(
            member_type=LibraryMemberType.STUDENT, max_books=1, loan_days=7, max_renewals=0,
            fine_per_day=0, max_fine=None, card_prefix="CC",
        )  # fmt: skip
        students = [Student(admission_no=f"LC{tag}{i}", first_name=f"Conc{i}") for i in range(2)]
        books = [LibraryBook(title=f"Concurrency {tag} {i}") for i in range(2)]
        db.add_all([policy, *students, *books])
        await db.flush()
        members = [
            LibraryMember(
                member_type=LibraryMemberType.STUDENT, student_id=s.id, card_no=f"LC{tag}{i}",
                joined_on=date.today(),
            )
            for i, s in enumerate(students)
        ]  # fmt: skip
        copies = [LibraryBookCopy(book_id=b.id, accession_no=f"LC{tag}-{i}") for i, b in
                  enumerate(books)]  # fmt: skip
        db.add_all([*members, *copies])
        await db.commit()
        ids = {
            "policy": policy.id,
            "students": [s.id for s in students],
            "books": [b.id for b in books],
            "members": [m.id for m in members],
            "copies": [c.id for c in copies],
        }
    yield engine, ids
    async with AsyncSession(engine) as db:
        await db.execute(delete(LibraryLoan).where(LibraryLoan.copy_id.in_(ids["copies"])))
        await db.execute(delete(LibraryBookCopy).where(LibraryBookCopy.id.in_(ids["copies"])))
        await db.execute(delete(LibraryMember).where(LibraryMember.id.in_(ids["members"])))
        await db.execute(delete(LibraryBook).where(LibraryBook.id.in_(ids["books"])))
        await db.execute(delete(Student).where(Student.id.in_(ids["students"])))
        await db.execute(delete(LibraryPolicy).where(LibraryPolicy.id == ids["policy"]))
        await db.execute(
            text(
                "DELETE FROM audit_logs"
                " WHERE entity_type = 'library_loan' AND actor_user_id IS NULL"
            )
        )
        await db.commit()
    await engine.dispose()


async def _race(
    engine: AsyncEngine, first: LibraryIssueCreate, second: LibraryIssueCreate
) -> list[str]:
    started = asyncio.Event()

    async def issue(data: LibraryIssueCreate, hold: bool) -> str:
        async with AsyncSession(engine, expire_on_commit=False) as db:
            try:
                await loans.issue_locked(db, None, data, date.today())
                if hold:  # keep the row locks while the other desk tries
                    started.set()
                    await asyncio.sleep(0.5)
                await db.commit()
                return "ok"
            except Conflict as exc:
                await db.rollback()
                return exc.code

    async def later() -> str:
        await started.wait()
        return await issue(second, False)

    return list(await asyncio.gather(issue(first, True), later()))


async def test_last_copy_cannot_be_issued_twice(committed: Any) -> None:
    engine, ids = committed
    copy_id = ids["copies"][0]
    results = await _race(
        engine,
        LibraryIssueCreate(member_id=ids["members"][0], copy_id=copy_id),
        LibraryIssueCreate(member_id=ids["members"][1], copy_id=copy_id),
    )
    assert sorted(results) == ["copy_not_available", "ok"]
    async with AsyncSession(engine) as db:
        open_loans = (
            (await db.execute(select(LibraryLoan).where(LibraryLoan.copy_id == copy_id)))
            .scalars()
            .all()
        )
        assert len(open_loans) == 1


async def test_borrowing_limit_holds_under_concurrency(committed: Any) -> None:
    engine, ids = committed
    member = ids["members"][0]
    results = await _race(
        engine,
        LibraryIssueCreate(member_id=member, copy_id=ids["copies"][0]),
        LibraryIssueCreate(member_id=member, copy_id=ids["copies"][1]),
    )
    assert sorted(results) == ["loan_limit_reached", "ok"]
    async with AsyncSession(engine) as db:
        count = len(
            (await db.execute(select(LibraryLoan).where(LibraryLoan.member_id == member)))
            .scalars()
            .all()
        )
        assert count == 1
