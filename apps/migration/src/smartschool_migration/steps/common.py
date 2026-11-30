"""Helpers shared by the step modules."""

from __future__ import annotations

import re
from collections.abc import Callable, Iterable
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert as pg_insert

from smartschool_migration.context import Context


def dedupe(
    ctx: Context,
    entity: str,
    table: str,
    rows: Iterable[tuple[Any, dict[str, Any]]],
    key: Callable[[dict[str, Any]], str | None],
    what: str,
) -> tuple[list[tuple[Any, dict[str, Any]]], dict[str, str]]:
    """Drop rows whose natural key repeats an earlier row.

    Returns the unique rows plus ``{duplicate legacy id: kept legacy id}`` so callers can map
    the duplicate onto the kept row (references to it then land on the merged record).
    """
    seen: dict[str, Any] = {}
    unique: list[tuple[Any, dict[str, Any]]] = []
    aliases: dict[str, str] = {}
    for legacy_id, values in rows:
        k = key(values)
        if k is not None and k in seen:
            aliases[str(legacy_id)] = str(seen[k])
            ctx.warn(
                entity,
                table,
                legacy_id,
                "duplicate_merged",
                f"Duplicate {what}; merged into legacy id {seen[k]}",
            )
            continue
        if k is not None:
            seen[k] = legacy_id
        unique.append((legacy_id, values))
    return unique, aliases


async def map_aliases(ctx: Context, entity: str, aliases: dict[str, str]) -> None:
    mapping = await ctx.idmap.load(entity)
    pairs = [(dup, mapping[kept]) for dup, kept in aliases.items() if kept in mapping]
    await ctx.idmap.put_many(entity, pairs)


async def existing_by_lower(
    ctx: Context, model: Any, column: str = "name", only_live: bool = True
) -> dict[str, int]:
    """``{lower(column): id}`` of target rows (live rows only when the model soft-deletes)."""
    col = getattr(model, column)
    stmt = select(func.lower(col), model.id).where(col.is_not(None))
    if only_live and hasattr(model, "deleted_at"):
        stmt = stmt.where(model.deleted_at.is_(None))
    rows = await ctx.session.execute(stmt)
    return {str(k): int(v) for k, v in rows}


def lower_key(field: str) -> Callable[[dict[str, Any]], str | None]:
    def key(values: dict[str, Any]) -> str | None:
        value = values.get(field)
        return value.lower() if isinstance(value, str) else None

    return key


def custom_field_values(
    ctx: Context, belong_to: str, owner_ids: list[int]
) -> dict[int, dict[str, str]]:
    """Legacy ``custom_field_values`` of ``belong_to`` rows -> ``{owner id: {key: value}}``.

    Keys are snake_case field names; at most 50 keys (the rewrite's limit).
    """
    if not owner_ids or not ctx.legacy.has_table("custom_field_values"):
        return {}
    if f"custom_fields:{belong_to}" not in ctx.cache:
        fields = ctx.legacy.query(
            "SELECT id, name FROM custom_fields WHERE belong_to = :b", {"b": belong_to}
        )
        ctx.cache[f"custom_fields:{belong_to}"] = {
            int(f["id"]): re.sub(r"[^a-z0-9]+", "_", (f["name"] or "").lower()).strip("_")[:64]
            for f in fields
            if f.get("name")
        }
    fields = ctx.cache[f"custom_fields:{belong_to}"]
    if not fields:
        return {}
    rows = ctx.legacy.query(
        "SELECT belong_table_id, custom_field_id, field_value FROM custom_field_values"
        " WHERE belong_table_id IN :ids AND custom_field_id IN :fids",
        {"ids": tuple(owner_ids), "fids": tuple(fields)},
    )
    out: dict[int, dict[str, str]] = {}
    for r in rows:
        key = fields.get(int(r["custom_field_id"]))
        value = r.get("field_value")
        if not key or value is None or str(value).strip() == "":
            continue
        bucket = out.setdefault(int(r["belong_table_id"]), {})
        if len(bucket) < 50:
            bucket[key] = str(value).strip()[:500]
    return out


def unique_name(base: str, taken: set[str], max_len: int) -> str:
    """``base`` or ``base (2)``, ``base (3)``... not in ``taken`` (case-insensitive)."""
    candidate = base[:max_len]
    n = 2
    while candidate.lower() in taken:
        suffix = f" ({n})"
        candidate = base[: max_len - len(suffix)] + suffix
        n += 1
    taken.add(candidate.lower())
    return candidate


async def upsert_rows(
    ctx: Context, table: Any, rows: list[dict[str, Any]], key: list[str], update: list[str]
) -> None:
    """``INSERT ... ON CONFLICT (key) DO UPDATE`` in chunks (bind-parameter limit)."""
    for start in range(0, len(rows), 1000):
        stmt = pg_insert(table).values(rows[start : start + 1000])
        stmt = stmt.on_conflict_do_update(
            index_elements=key,
            set_={**{c: stmt.excluded[c] for c in update}, "updated_at": func.now()},
        )
        await ctx.session.execute(stmt)


async def pairs(ctx: Context, stmt: Any) -> dict[Any, Any]:
    """``{first column: second column}`` of a two-column select."""
    return {row[0]: row[1] for row in await ctx.session.execute(stmt)}
