"""Test fixtures: a legacy MySQL fixture database and a fresh Postgres target.

Requirements (see README): the MySQL 8 container ``smartschool-legacy-mysql`` on port 53306
and the dev Postgres on 55439. Override with ``LEGACY_TEST_MYSQL_URL`` / ``TEST_DATABASE_URL``.
Both database names must start with ``test``/``legacy_test`` - they are dropped and recreated.
"""

from __future__ import annotations

import os
from collections.abc import AsyncIterator
from typing import Any

os.environ.setdefault("APP_ENV", "test")  # backend settings used by its seeders

import pytest
from sqlalchemy import make_url, text
from sqlalchemy.ext.asyncio import create_async_engine
from sqlalchemy.pool import NullPool

from smartschool_migration.config import MigrationSettings
from smartschool_migration.runner import RunResult, prepare_target, run_migration
from tests.fixtures import legacy_fixture

LEGACY_URL = os.environ.get(
    "LEGACY_TEST_MYSQL_URL", "mysql+pymysql://root:legacy_dev@localhost:53306/legacy_test"
)
TARGET_URL = os.environ.get(
    "TEST_DATABASE_URL",
    "postgresql+asyncpg://smartschool:smartschool_dev@localhost:55439/test_m_migration",
)
if not make_url(TARGET_URL).database.startswith("test"):  # type: ignore[union-attr]
    raise RuntimeError("Refusing to run against a non-test Postgres database")
if not make_url(LEGACY_URL).database.startswith("legacy_test"):  # type: ignore[union-attr]
    raise RuntimeError("Refusing to run against a non-test MySQL database")


def migration_settings(**overrides: Any) -> MigrationSettings:
    values: dict[str, Any] = {
        "legacy_mysql_url": LEGACY_URL,
        "target_database_url": TARGET_URL,
        "school_timezone": "",  # taken from legacy sch_settings (Asia/Kolkata)
        "batch_size": 7,  # small: exercises keyset pagination and per-batch commits
    }
    values.update(overrides)
    return MigrationSettings(_env_file=None, **values)  # type: ignore[call-arg]


@pytest.fixture(scope="session")
def facts() -> legacy_fixture.Facts:
    url = make_url(LEGACY_URL)
    args = (url.host or "localhost", url.port or 3306, url.username or "root", url.password or "")
    legacy_fixture.load_schema(*args, url.database or "legacy_test")
    conn = legacy_fixture.connect(*args, url.database)
    try:
        return legacy_fixture.generate(conn, seed=42)
    finally:
        conn.close()


async def _fresh_target() -> None:
    url = make_url(TARGET_URL)
    admin = create_async_engine(
        url.set(database="postgres"), poolclass=NullPool, isolation_level="AUTOCOMMIT"
    )
    async with admin.connect() as conn:
        exists = await conn.scalar(
            text("SELECT 1 FROM pg_database WHERE datname = :n"), {"n": url.database}
        )
        if not exists:
            await conn.execute(text(f'CREATE DATABASE "{url.database}"'))
    await admin.dispose()
    engine = create_async_engine(TARGET_URL, poolclass=NullPool)
    async with engine.begin() as conn:
        await conn.execute(text("SET lock_timeout = '60s'"))  # fail fast, never hang
        await conn.execute(text("DROP SCHEMA public CASCADE"))
        await conn.execute(text("CREATE SCHEMA public"))
    await engine.dispose()
    await prepare_target(TARGET_URL, create_schema=True)


@pytest.fixture(scope="session")
async def first_run(facts: legacy_fixture.Facts) -> RunResult:
    await _fresh_target()
    return await run_migration(migration_settings())


@pytest.fixture(scope="session")
async def db() -> AsyncIterator[Any]:
    engine = create_async_engine(TARGET_URL, poolclass=NullPool)

    class Q:
        async def all(self, sql: str, **params: Any) -> list[Any]:
            async with engine.connect() as conn:
                return list((await conn.execute(text(sql), params)).all())

        async def execute(self, sql: str, **params: Any) -> None:
            async with engine.begin() as conn:
                await conn.execute(text(sql), params)

        async def one(self, sql: str, **params: Any) -> Any:
            async with engine.connect() as conn:
                return await conn.scalar(text(sql), params)

    yield Q()
    await engine.dispose()
