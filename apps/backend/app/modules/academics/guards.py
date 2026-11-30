"""Reference guards shared by the students / admissions / academics modules.

Business records are soft deleted, so a RESTRICT foreign key never fires on "delete".
:func:`ensure_unreferenced` probes the database instead: it hard-deletes the row inside a
SAVEPOINT and always rolls it back. If any table (in any module, including ones written
later) still references the row, Postgres refuses the probe and we raise ``Conflict``.
"""

from __future__ import annotations

from typing import Any

from sqlalchemy import delete
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import Conflict


class _ProbeDone(Exception):
    """Raised inside the savepoint so it is always rolled back."""


async def ensure_unreferenced(
    db: AsyncSession, model: Any, row_id: int, message: str, *, details: Any = None
) -> None:
    table = model.__table__
    try:
        async with db.begin_nested():
            await db.execute(delete(table).where(table.c.id == row_id))
            raise _ProbeDone
    except _ProbeDone:
        return
    except IntegrityError as exc:
        raise Conflict(message, code="in_use", details=details) from exc


async def hard_delete_or_conflict(
    db: AsyncSession, model: Any, row_id: int, message: str, *, details: Any = None
) -> None:
    """Hard-delete a link row (no soft delete); ``Conflict`` if something references it."""
    table = model.__table__
    try:
        async with db.begin_nested():
            await db.execute(delete(table).where(table.c.id == row_id))
    except IntegrityError as exc:
        raise Conflict(message, code="in_use", details=details) from exc
