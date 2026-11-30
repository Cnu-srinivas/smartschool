"""Async Alembic environment. Target metadata = every model found by db_registry."""

from __future__ import annotations

import asyncio
from logging.config import fileConfig

from sqlalchemy import pool
from sqlalchemy.engine import Connection
from sqlalchemy.ext.asyncio import async_engine_from_config

from alembic import context
from app.core.config import get_settings
from app.core.db_registry import load_all_models

config = context.config
if config.config_file_name is not None:
    fileConfig(config.config_file_name)

# -x db_url=... overrides DATABASE_URL (e.g. to migrate a test database)
db_url = context.get_x_argument(as_dictionary=True).get("db_url") or get_settings().database_url
config.set_main_option("sqlalchemy.url", db_url.replace("%", "%%"))
target_metadata = load_all_models().metadata


def render_item(type_: str, obj: object, autogen_context: object) -> str | bool | None:
    """Work around Alembic rendering enum CHECK constraints twice with SQLAlchemy 2.1.

    Non-native enums are rendered as ``sa.Enum(..., create_constraint=True)`` (default
    rendering) and their type-bound CHECK constraint is skipped here; the enum re-creates it
    under the naming convention (``ck_<table>_<enum name>``).
    """
    if type_ == "check" and getattr(obj, "_type_bound", False):
        return None
    return False


# Tables owned by apps/migration (legacy import bookkeeping); never managed by these revisions.
EXTERNAL_TABLES = frozenset({"legacy_id_map", "legacy_migration_issues", "legacy_migration_runs"})


def include_object(
    obj: object, name: str | None, type_: str, reflected: bool, compare_to: object
) -> bool:
    return not (type_ == "table" and name in EXTERNAL_TABLES)


def run_migrations_offline() -> None:
    context.configure(
        url=db_url,
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
        compare_type=True,
        render_item=render_item,
        include_object=include_object,
    )
    with context.begin_transaction():
        context.run_migrations()


def do_run_migrations(connection: Connection) -> None:
    context.configure(
        connection=connection,
        target_metadata=target_metadata,
        compare_type=True,
        render_item=render_item,
        include_object=include_object,
    )
    with context.begin_transaction():
        context.run_migrations()


async def run_async_migrations() -> None:
    connectable = async_engine_from_config(
        config.get_section(config.config_ini_section, {}),
        prefix="sqlalchemy.",
        poolclass=pool.NullPool,
    )
    async with connectable.connect() as connection:
        await connection.run_sync(do_run_migrations)
    await connectable.dispose()


if context.is_offline_mode():
    run_migrations_offline()
else:
    asyncio.run(run_async_migrations())
