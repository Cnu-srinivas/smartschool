"""F4: audit-log date filters are ISO datetimes; date_from inclusive, date_to exclusive,
naive values are UTC."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import httpx

from app.core import audit

URL = "/api/v1/audit-logs"


async def test_date_filters(client: httpx.AsyncClient, superadmin_headers, db):
    entry = await audit.record(db, None, "create", "f4_probe", "1")
    await db.flush()
    await db.refresh(entry)
    created = entry.created_at.astimezone(UTC)
    params = {"entity_type": "f4_probe"}

    def fmt(value: datetime) -> str:
        return value.isoformat()

    inclusive = await client.get(URL, headers=superadmin_headers,
                                 params={**params, "date_from": fmt(created)})  # fmt: skip
    assert inclusive.json()["total"] == 1
    exclusive = await client.get(URL, headers=superadmin_headers,
                                 params={**params, "date_to": fmt(created)})  # fmt: skip
    assert exclusive.json()["total"] == 0
    naive = created.replace(tzinfo=None) - timedelta(seconds=1)
    as_utc = await client.get(URL, headers=superadmin_headers,
                              params={**params, "date_from": naive.isoformat()})  # fmt: skip
    assert as_utc.json()["total"] == 1
    offset = created.astimezone(__import__("zoneinfo").ZoneInfo("Asia/Kolkata"))
    window = await client.get(
        URL, headers=superadmin_headers,
        params={**params, "date_from": fmt(offset), "date_to": fmt(offset + timedelta(days=1))},
    )  # fmt: skip
    assert window.json()["total"] == 1
