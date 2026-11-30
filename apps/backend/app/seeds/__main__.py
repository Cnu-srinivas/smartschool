"""Run all seeders against DATABASE_URL."""

from __future__ import annotations

import asyncio
import json

from app.core.config import get_settings
from app.core.db import get_engine, get_sessionmaker
from app.core.db_registry import load_all_models
from app.core.logging import configure_logging
from app.seeds import run_all


async def main() -> None:
    configure_logging(get_settings())
    load_all_models()
    async with get_sessionmaker()() as session:
        summary = await run_all(session)
    await get_engine().dispose()
    print(json.dumps(summary, indent=2, default=str))  # noqa: T201


if __name__ == "__main__":
    asyncio.run(main())
