"""Public library API for other modules (portal dashboard, data migration, ...).

Implementation lives in ``catalog``, ``members``, ``loans``, ``reports`` and ``portal``;
other modules should only import from here.
"""

from __future__ import annotations

from datetime import date

from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.library import repository as repo
from app.modules.library.common import effective_policy, today
from app.modules.library.models import LibraryMemberType
from app.modules.library.schemas import LibraryPolicyRead


async def student_open_loans(db: AsyncSession, student_id: int) -> tuple[int, int]:
    """``(open loans, overdue loans)`` of a student (``(0, 0)`` when not a member)."""
    member = await repo.member_for_student(db, student_id)
    if member is None:
        return 0, 0
    open_count, overdue, _fines = (await repo.member_stats(db, [member.id], await today(db)))[
        member.id
    ]
    return open_count, overdue


async def policy(db: AsyncSession, member_type: LibraryMemberType) -> LibraryPolicyRead:
    return await effective_policy(db, member_type)


async def school_today(db: AsyncSession) -> date:
    return await today(db)
