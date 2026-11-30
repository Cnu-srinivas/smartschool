"""Shared state of one migration run and the generic idempotent upsert."""

from __future__ import annotations

from collections import Counter, defaultdict
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass, field
from typing import Any
from zoneinfo import ZoneInfo

from sqlalchemy import insert, update
from sqlalchemy.ext.asyncio import AsyncSession

from smartschool_migration.legacy import LegacyDB
from smartschool_migration.target import IdMap, IssueLog

ProgressFn = Callable[[str], None]


@dataclass
class Context:
    legacy: LegacyDB
    session: AsyncSession
    tz: ZoneInfo
    batch_size: int
    dry_run: bool
    idmap: IdMap
    issues: IssueLog = field(default_factory=IssueLog)
    # step -> entity -> {"inserted": n, "updated": n, "skipped": n}
    stats: dict[str, dict[str, Counter[str]]] = field(
        default_factory=lambda: defaultdict(lambda: defaultdict(Counter))
    )
    step: str = ""
    progress: ProgressFn | None = None
    cache: dict[str, Any] = field(default_factory=dict)

    # --- reporting ---------------------------------------------------------------------

    def issue(
        self,
        entity: str,
        legacy_table: str | None,
        legacy_id: Any,
        code: str,
        message: str,
        severity: str = "error",
    ) -> None:
        self.issues.add(self.step, entity, legacy_table, legacy_id, severity, code, message)
        if severity == "error":
            self.stats[self.step][entity]["skipped"] += 1

    def skip(self, entity: str, legacy_table: str, legacy_id: Any, code: str, message: str) -> None:
        self.issue(entity, legacy_table, legacy_id, code, message, "error")

    def warn(self, entity: str, legacy_table: str, legacy_id: Any, code: str, message: str) -> None:
        self.issue(entity, legacy_table, legacy_id, code, message, "warning")

    def count(self, entity: str, key: str, n: int = 1) -> None:
        self.stats[self.step][entity][key] += n

    def say(self, message: str) -> None:
        if self.progress:
            self.progress(message)

    # --- writing -----------------------------------------------------------------------

    async def commit(self) -> None:
        """Commit between batches, or only flush in a dry run (rolled back at the end)."""
        if self.dry_run:
            await self.session.flush()
        else:
            await self.session.commit()

    async def upsert(
        self,
        entity: str,
        model: Any,
        items: Sequence[tuple[Any, dict[str, Any]]],
        *,
        adopt: dict[str, int] | None = None,
        adopt_key: Callable[[dict[str, Any]], str | None] | None = None,
    ) -> dict[str, int]:
        """Insert or update ``model`` rows for ``(legacy_id, values)`` pairs.

        Already-mapped legacy ids are updated in place (same new id); unmapped ones are
        inserted and mapped. With ``adopt``/``adopt_key`` (natural key -> existing new id), an
        unmapped row whose natural key already exists in the target is mapped to that row
        and updated instead of inserted (the target may have been seeded or pre-filled).
        Returns ``{legacy_id: new_id}`` for the given items.
        """
        mapping = await self.idmap.load(entity)
        updates: list[dict[str, Any]] = []
        inserts: list[tuple[str, dict[str, Any]]] = []
        adopted: list[tuple[str, int]] = []
        result: dict[str, int] = {}
        for legacy_id, values in items:
            lid = str(legacy_id)
            new_id = mapping.get(lid)
            if new_id is None and adopt is not None and adopt_key is not None:
                key = adopt_key(values)
                if key is not None and key in adopt:
                    new_id = adopt[key]
                    adopted.append((lid, new_id))
            if new_id is not None:
                updates.append({"id": new_id, **values})
                result[lid] = new_id
            else:
                inserts.append((lid, values))
        if adopted:
            await self.idmap.put_many(entity, adopted)
        if updates:
            for group in _group_by_keys(updates):
                await self.session.execute(update(model), group)
            self.count(entity, "updated", len(updates))
        if inserts:
            new_ids: list[int] = []
            for group in _chunks([v for _, v in inserts], 1000):
                res = await self.session.execute(
                    insert(model).returning(model.id, sort_by_parameter_order=True), group
                )
                new_ids.extend(int(i) for i in res.scalars().all())
            pairs = list(zip((lid for lid, _ in inserts), new_ids, strict=True))
            await self.idmap.put_many(entity, pairs)
            result.update(dict(pairs))
            self.count(entity, "inserted", len(inserts))
            if adopt is not None and adopt_key is not None:
                for (_, values), new_id in zip(inserts, new_ids, strict=True):
                    key = adopt_key(values)
                    if key is not None:
                        adopt[key] = new_id
        return result


def _chunks[T](items: Sequence[T], size: int) -> Iterable[Sequence[T]]:
    for start in range(0, len(items), size):
        yield items[start : start + size]


def _group_by_keys(rows: list[dict[str, Any]]) -> list[list[dict[str, Any]]]:
    groups: dict[tuple[str, ...], list[dict[str, Any]]] = defaultdict(list)
    for row in rows:
        groups[tuple(sorted(row))].append(row)
    return list(groups.values())
