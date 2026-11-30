"""Shared list pagination: ``Page[T]`` responses and ``?page=&size=&sort=&q=`` params."""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from fastapi import Query
from pydantic import BaseModel, ConfigDict, computed_field
from sqlalchemy import ColumnElement, Select, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import ValidationFailed

MAX_PAGE_SIZE = 200


class Page[T](BaseModel):
    model_config = ConfigDict(from_attributes=True)

    items: list[T]
    total: int
    page: int
    size: int

    @computed_field  # type: ignore[prop-decorator]
    @property
    def pages(self) -> int:
        return math.ceil(self.total / self.size) if self.size else 0


@dataclass(frozen=True, slots=True)
class PageParams:
    page: int = 1
    size: int = 20
    sort: str | None = None
    q: str | None = None

    @property
    def offset(self) -> int:
        return (self.page - 1) * self.size

    @property
    def search(self) -> str | None:
        """Trimmed search term, or ``None`` when empty."""
        term = (self.q or "").strip()
        return term or None


def page_params(
    page: int = Query(1, ge=1, description="1-based page number"),
    size: int = Query(20, ge=1, le=MAX_PAGE_SIZE, description="Items per page"),
    sort: str | None = Query(
        None,
        max_length=200,
        description="Comma-separated fields, '-' prefix = descending (e.g. '-created_at,name')",
    ),
    q: str | None = Query(None, max_length=200, description="Free-text search"),
) -> PageParams:
    return PageParams(page=page, size=size, sort=sort, q=q)


def apply_sort(
    stmt: Select[Any],
    sort: str | None,
    allowed: Mapping[str, ColumnElement[Any] | Any],
    default: Sequence[ColumnElement[Any] | Any] = (),
) -> Select[Any]:
    """Apply a client ``sort`` string, allowing only whitelisted keys.

    ``allowed`` maps public sort keys to SQL columns/expressions. Unknown keys raise
    ``ValidationFailed`` (never interpolated into SQL).
    """
    if not sort:
        return stmt.order_by(*default) if default else stmt
    clauses: list[Any] = []
    for raw in sort.split(","):
        key = raw.strip()
        if not key:
            continue
        descending = key.startswith("-")
        name = key.lstrip("-+")
        column = allowed.get(name)
        if column is None:
            raise ValidationFailed(
                f"Cannot sort by '{name}'",
                details={"sort": name, "allowed": sorted(allowed)},
            )
        clauses.append(column.desc() if descending else column.asc())
    return stmt.order_by(*clauses, *default)


async def paginate(
    session: AsyncSession, stmt: Select[Any], params: PageParams, *, scalars: bool = True
) -> tuple[list[Any], int]:
    """Run ``stmt`` with limit/offset and return ``(rows, total)``."""
    count_stmt = select(func.count()).select_from(stmt.order_by(None).subquery())
    total = int((await session.execute(count_stmt)).scalar_one())
    paged = stmt.limit(params.size).offset(params.offset)
    result = await session.execute(paged)
    rows: list[Any] = list(result.scalars().all()) if scalars else list(result.all())
    return rows, total


def like_pattern(term: str) -> str:
    """Escape LIKE wildcards in user input and wrap in ``%...%`` (use ``escape='\\\\'``)."""
    escaped = term.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    return f"%{escaped}%"
