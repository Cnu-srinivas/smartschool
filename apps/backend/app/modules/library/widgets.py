"""Library dashboard widget (registered in ``app.modules.dashboard.registry``)."""

from __future__ import annotations

from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.dashboard.registry import WidgetContext, register_widget
from app.modules.library.models import (
    LibraryBook,
    LibraryBookCopy,
    LibraryCopyStatus,
    LibraryLoan,
    LibraryLoanStatus,
)


@register_widget(
    "library_overview_widget",
    title="Library overview",
    kind="bar",
    module="library",
    order=70,
    size="md",
)
async def library_overview(db: AsyncSession, ctx: WidgetContext) -> dict[str, Any]:
    """Copies in circulation (available / on loan), overdue loans and copies out of
    circulation (lost or damaged); ``value`` is the number of copies in circulation."""
    copies = (
        await db.execute(
            select(LibraryBookCopy.status, func.count())
            .join(LibraryBook, LibraryBook.id == LibraryBookCopy.book_id)
            .where(LibraryBook.deleted_at.is_(None))
            .group_by(LibraryBookCopy.status)
        )
    ).all()
    by_status = {status: int(n) for status, n in copies}
    overdue = int(
        (
            await db.execute(
                select(func.count()).where(
                    LibraryLoan.status == LibraryLoanStatus.ISSUED,
                    LibraryLoan.due_on < ctx.today,
                )
            )
        ).scalar_one()
    )
    available = by_status.get(LibraryCopyStatus.AVAILABLE, 0)
    issued = by_status.get(LibraryCopyStatus.ISSUED, 0)
    series = [
        {"label": "available", "value": available},
        {"label": "issued", "value": issued},
        {"label": "overdue", "value": overdue},
        {
            "label": "lost_or_damaged",
            "value": by_status.get(LibraryCopyStatus.LOST, 0)
            + by_status.get(LibraryCopyStatus.DAMAGED, 0),
        },
    ]
    return {"series": series, "value": available + issued, "format": "number"}
