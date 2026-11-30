from __future__ import annotations

from datetime import datetime
from typing import Any

from app.core.schemas import ORMModel


class AuditLogRead(ORMModel):
    id: int
    actor_user_id: int | None
    actor_label: str | None
    action: str
    entity_type: str
    entity_id: str | None
    changes: dict[str, Any] | None
    ip_address: str | None
    user_agent: str | None
    request_id: str | None
    created_at: datetime
