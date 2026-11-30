"""Audit trail helper. Every mutation calls :func:`record` inside its transaction.

Example (in a service)::

    before = audit.snapshot(student, ["first_name", "is_active"])
    student.first_name = data.first_name
    await audit.record(db, actor, "update", "student", student.id,
                       audit.diff(before, audit.snapshot(student, before)))
    await db.commit()
"""

from __future__ import annotations

import enum
from collections.abc import Iterable, Mapping
from datetime import date, datetime, time
from decimal import Decimal
from typing import Any, Protocol

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.logging import get_request_context
from app.modules.audit.models import AuditLog

_SENSITIVE = ("password", "secret", "token", "api_key", "private_key")
REDACTED = "***"


class AuditActor(Protocol):
    @property
    def id(self) -> int: ...

    @property
    def username(self) -> str: ...


def _jsonable(value: Any) -> Any:
    if isinstance(value, enum.Enum):
        return value.value
    if isinstance(value, datetime | date | time):
        return value.isoformat()
    if isinstance(value, Decimal):
        return str(value)
    if isinstance(value, Mapping):
        return {str(k): _jsonable(v) for k, v in value.items()}
    if isinstance(value, list | tuple | set | frozenset):
        return [_jsonable(v) for v in value]
    return value


def redact(changes: Mapping[str, Any]) -> dict[str, Any]:
    return {
        key: REDACTED if any(s in key.lower() for s in _SENSITIVE) else _jsonable(value)
        for key, value in changes.items()
    }


def snapshot(obj: object, fields: Iterable[str]) -> dict[str, Any]:
    return {name: _jsonable(getattr(obj, name, None)) for name in fields}


def diff(before: Mapping[str, Any], after: Mapping[str, Any]) -> dict[str, Any]:
    """``{field: {"from": old, "to": new}}`` for changed fields only."""
    return {
        key: {"from": before.get(key), "to": after.get(key)}
        for key in sorted(set(before) | set(after))
        if before.get(key) != after.get(key)
    }


async def record(
    db: AsyncSession,
    actor: AuditActor | None,
    action: str,
    entity: str,
    entity_id: object | None = None,
    changes: Mapping[str, Any] | None = None,
) -> AuditLog:
    """Add an audit row to the current transaction (the caller commits)."""
    ctx = get_request_context()
    entry = AuditLog(
        actor_user_id=actor.id if actor is not None else None,
        actor_label=actor.username if actor is not None else None,
        action=action,
        entity_type=entity,
        entity_id=None if entity_id is None else str(entity_id),
        changes=redact(changes) if changes else None,
        ip_address=ctx.client_ip,
        user_agent=ctx.user_agent,
        request_id=ctx.request_id,
    )
    db.add(entry)
    return entry
