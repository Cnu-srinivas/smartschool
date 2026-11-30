"""Public functions for other modules (the CMS services live in ``*_service.py``)."""

from __future__ import annotations

from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.cms import site_service


async def is_site_live(db: AsyncSession) -> bool:
    """True when the ``front_cms`` module is on and the public website is enabled."""
    return await site_service.is_site_live(db)
