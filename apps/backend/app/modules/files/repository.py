from __future__ import annotations

from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.files.models import StoredFile


async def get(db: AsyncSession, file_id: int) -> StoredFile | None:
    file = await db.get(StoredFile, file_id)
    return None if file is None or file.deleted_at is not None else file
