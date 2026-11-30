"""Shared test fixtures. See tests/README.md for how module agents use them.

Isolation model:
- once per session the schema of TEST_DATABASE_URL is recreated with ``metadata.create_all``
  and the permission catalog, system roles and default settings are seeded (committed);
- every test runs inside an outer transaction that is rolled back afterwards; services may
  call ``commit()`` freely (it only releases a SAVEPOINT);
- each test gets a fresh app, fakeredis, inline job queue, console email/SMS and a temp
  storage directory.
"""

from __future__ import annotations

import os
import tempfile
from collections.abc import AsyncIterator, Awaitable, Callable, Iterator
from pathlib import Path
from typing import Any

# --- Environment: must be set before any app module is imported ----------------------------
_DEFAULT_TEST_DB = (
    "postgresql+asyncpg://smartschool:smartschool_dev@localhost:55439/test_be_foundation"
)
TEST_DATABASE_URL = os.environ.get("TEST_DATABASE_URL", _DEFAULT_TEST_DB)
if not TEST_DATABASE_URL.rsplit("/", 1)[-1].startswith("test"):
    raise RuntimeError(f"Refusing to run tests against a non-test database: {TEST_DATABASE_URL}")

_TMP_STORAGE = tempfile.mkdtemp(prefix="smartschool-test-storage-")
os.environ.update(
    {
        "APP_ENV": "test",
        "DATABASE_URL": TEST_DATABASE_URL,
        "TEST_DATABASE_URL": TEST_DATABASE_URL,
        "TASK_QUEUE_BACKEND": "inline",
        "EMAIL_BACKEND": "console",
        "SMS_PROVIDER": "console",
        "STORAGE_BACKEND": "local",
        "STORAGE_LOCAL_ROOT": _TMP_STORAGE,
        "COOKIE_SECURE": "false",
        "RATE_LIMIT_ENABLED": "true",
        "JWT_SECRET_KEY": "test-jwt-secret-key-0123456789-abcdefghijklmnop",
        "SECRET_KEY": "test-signing-secret-key-0123456789-abcdefghijk",
        "FIRST_SUPERADMIN_PASSWORD": "Superadmin-Test-123",
        "APP_BASE_URL": "http://testserver",
        "FRONTEND_URL": "http://frontend.test",
        "CORS_ORIGINS": "http://frontend.test",
        "LOG_LEVEL": "WARNING",
        "LOG_FORMAT": "console",
    }
)

import asyncio  # noqa: E402

import httpx  # noqa: E402
import pytest  # noqa: E402
from fakeredis import FakeAsyncRedis  # noqa: E402
from fastapi import FastAPI  # noqa: E402
from sqlalchemy import text  # noqa: E402
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine  # noqa: E402
from sqlalchemy.pool import NullPool  # noqa: E402

from app.core.db import get_db  # noqa: E402
from app.core.db_registry import load_all_models  # noqa: E402
from app.core.storage import LocalStorage  # noqa: E402
from app.integrations.email import ConsoleEmailSender, EmailMessage, get_email_sender  # noqa: E402
from app.integrations.sms import ConsoleSmsSender, SmsMessage, get_sms_sender  # noqa: E402
from app.main import create_app  # noqa: E402
from app.modules.users.models import User  # noqa: E402
from app.workers.queue import InlineQueue  # noqa: E402
from tests.factories import Factory, auth_headers  # noqa: E402


async def _prepare_database() -> None:
    admin_url, db_name = TEST_DATABASE_URL.rsplit("/", 1)
    admin = create_async_engine(f"{admin_url}/postgres", poolclass=NullPool,
                                isolation_level="AUTOCOMMIT")  # fmt: skip
    async with admin.connect() as conn:
        exists = await conn.scalar(
            text("SELECT 1 FROM pg_database WHERE datname = :name"), {"name": db_name}
        )
        if not exists:
            await conn.execute(text(f'CREATE DATABASE "{db_name}"'))
    await admin.dispose()

    engine = create_async_engine(TEST_DATABASE_URL, poolclass=NullPool)
    metadata = load_all_models().metadata
    async with engine.begin() as conn:
        await conn.execute(text("DROP SCHEMA public CASCADE"))
        await conn.execute(text("CREATE SCHEMA public"))
        await conn.run_sync(metadata.create_all)
    from app.seeds import run_all

    async with AsyncSession(engine, expire_on_commit=False) as session:
        await run_all(session, with_superadmin=False)
    await engine.dispose()


@pytest.fixture(scope="session", autouse=True)
def _database() -> None:
    asyncio.run(_prepare_database())


@pytest.fixture
async def db() -> AsyncIterator[AsyncSession]:
    """A session inside a transaction that is rolled back after the test."""
    engine = create_async_engine(TEST_DATABASE_URL, poolclass=NullPool)
    async with engine.connect() as conn:
        outer = await conn.begin()
        session = AsyncSession(
            bind=conn, expire_on_commit=False, join_transaction_mode="create_savepoint"
        )
        try:
            yield session
        finally:
            await session.close()
            if outer.is_active:
                await outer.rollback()
    await engine.dispose()


@pytest.fixture
def fake_redis() -> FakeAsyncRedis:
    return FakeAsyncRedis()


@pytest.fixture
def storage_dir(tmp_path: Path) -> Path:
    return tmp_path / "uploads"


@pytest.fixture
def app(db: AsyncSession, fake_redis: FakeAsyncRedis, storage_dir: Path) -> FastAPI:
    application = create_app()

    async def _get_db() -> AsyncIterator[AsyncSession]:
        yield db

    application.dependency_overrides[get_db] = _get_db
    application.state.redis = fake_redis
    application.state.queue = InlineQueue()
    application.state.storage = LocalStorage(storage_dir)
    return application


@pytest.fixture
async def client(app: FastAPI) -> AsyncIterator[httpx.AsyncClient]:
    transport = httpx.ASGITransport(app=app, client=("203.0.113.10", 50000))
    async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as c:
        yield c


@pytest.fixture
def email_outbox() -> Iterator[list[EmailMessage]]:
    sender = get_email_sender()
    assert isinstance(sender, ConsoleEmailSender)
    sender.outbox.clear()
    yield sender.outbox
    sender.outbox.clear()


@pytest.fixture
def sms_outbox() -> Iterator[list[SmsMessage]]:
    sender = get_sms_sender()
    assert isinstance(sender, ConsoleSmsSender)
    sender.outbox.clear()
    yield sender.outbox
    sender.outbox.clear()


@pytest.fixture
def factory(db: AsyncSession) -> Factory:
    """Builders for users/roles/students/... bound to the test session."""
    return Factory(db)


@pytest.fixture
async def superadmin(factory: Factory) -> User:
    return await factory.user(superadmin=True, username="root")


@pytest.fixture
def superadmin_headers(superadmin: User) -> dict[str, str]:
    return auth_headers(superadmin)


@pytest.fixture
def headers_for(
    factory: Factory,
) -> Callable[..., Awaitable[dict[str, str]]]:
    """``await headers_for("student:view", "student:add")`` -> auth headers of a new staff
    user whose role has exactly those permissions."""

    async def _make(*permissions: str, **kwargs: Any) -> dict[str, str]:
        user = await factory.user(permissions=permissions, **kwargs)
        return auth_headers(user)

    return _make
