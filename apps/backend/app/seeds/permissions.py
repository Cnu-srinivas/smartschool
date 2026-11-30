"""Sync the ``permissions`` table with ``app.core.permissions.CATALOG``."""

from __future__ import annotations

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.permissions import iter_resources
from app.modules.roles.models import Permission


async def seed_permissions(db: AsyncSession) -> dict[str, int]:
    existing = {p.key: p for p in (await db.execute(select(Permission))).scalars()}
    wanted: set[str] = set()
    created = updated = 0
    for module, resource in iter_resources():
        for action in resource.actions:
            key = f"{resource.key}:{action.value}"
            wanted.add(key)
            row = existing.get(key)
            if row is None:
                db.add(
                    Permission(
                        module=module.key,
                        resource=resource.key,
                        action=action.value,
                        label=resource.label,
                    )
                )
                created += 1
            elif row.module != module.key or row.label != resource.label:
                row.module, row.label = module.key, resource.label
                updated += 1
    stale = [p.id for key, p in existing.items() if key not in wanted]
    if stale:
        await db.execute(delete(Permission).where(Permission.id.in_(stale)))
    await db.flush()
    return {"created": created, "updated": updated, "removed": len(stale)}
