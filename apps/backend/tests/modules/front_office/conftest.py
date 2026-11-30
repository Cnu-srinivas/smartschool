"""Front office test helpers."""

from __future__ import annotations

from typing import Any

import httpx
import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.front_office.models import (
    FrontOfficeComplaintType,
    FrontOfficeReference,
    FrontOfficeSource,
    FrontOfficeVisitorPurpose,
)
from app.modules.settings.models import SchoolSettings
from tests.factories import Factory, next_id

API = "/api/v1/front-office"

PNG = (
    b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01\x08\x06\x00\x00\x00\x1f"
    b"\x15\xc4\x89\x00\x00\x00\rIDATx\x9cc\xf8\x0f\x00\x00\x01\x01\x00\x05\x18\xd8N\x00\x00\x00"
    b"\x00IEND\xaeB`\x82"
)
PDF = b"%PDF-1.4\n1 0 obj<<>>endobj\ntrailer<<>>\n%%EOF\n"


def code(res: httpx.Response) -> str:
    return str(res.json()["error"]["code"])


async def audit_actions(
    client: httpx.AsyncClient, headers: dict[str, str], entity: str, entity_id: Any
) -> list[str]:
    res = await client.get(
        "/api/v1/audit-logs",
        headers=headers,
        params={"entity_type": entity, "entity_id": str(entity_id)},
    )
    assert res.status_code == 200, res.text
    return [row["action"] for row in res.json()["items"]]


async def set_modules(db: AsyncSession, **flags: bool) -> None:
    row = (await db.execute(select(SchoolSettings))).scalar_one()
    row.modules = {**(row.modules or {}), **flags}
    await db.flush()


class FrontOfficeFactory:
    def __init__(self, db: AsyncSession, factory: Factory) -> None:
        self.db = db
        self.factory = factory

    async def _lookup(self, model: Any, name: str | None, **fields: Any) -> Any:
        row = model(name=name or f"Item {next_id()}", **fields)
        self.db.add(row)
        await self.db.flush()
        return row

    async def source(self, name: str | None = None, **fields: Any) -> FrontOfficeSource:
        return await self._lookup(FrontOfficeSource, name, **fields)

    async def reference(self, name: str | None = None, **fields: Any) -> FrontOfficeReference:
        return await self._lookup(FrontOfficeReference, name, **fields)

    async def purpose(self, name: str | None = None, **fields: Any) -> FrontOfficeVisitorPurpose:
        return await self._lookup(FrontOfficeVisitorPurpose, name, **fields)

    async def complaint_type(
        self, name: str | None = None, **fields: Any
    ) -> FrontOfficeComplaintType:
        return await self._lookup(FrontOfficeComplaintType, name, **fields)


@pytest.fixture
def fo(db: AsyncSession, factory: Factory) -> FrontOfficeFactory:
    return FrontOfficeFactory(db, factory)
