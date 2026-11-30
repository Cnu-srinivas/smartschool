"""Login history: recorded by auth, listed/filtered/exported, retention and purge."""

from __future__ import annotations

import csv
import io
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.user_logs import service
from app.modules.user_logs.models import LoginResult, UserLogEntry
from tests.factories import DEFAULT_PASSWORD, Factory

API = "/api/v1"


async def _login(client: AsyncClient, username: str, password: str = DEFAULT_PASSWORD) -> int:
    response = await client.post(
        f"{API}/auth/login",
        json={"username": username, "password": password},
        headers={"User-Agent": "pytest-browser/1.0"},
    )
    return response.status_code


async def _entries(db: AsyncSession) -> list[UserLogEntry]:
    rows = await db.execute(select(UserLogEntry).order_by(UserLogEntry.id))
    return list(rows.scalars())


async def test_logins_are_recorded(client: AsyncClient, factory: Factory, db: AsyncSession) -> None:
    user = await factory.user(permissions=["student:view"])
    disabled = await factory.user(is_active=False)
    assert await _login(client, user.username) == 200
    assert await _login(client, user.username, "wrong-password") == 401
    assert await _login(client, "nobody-here", "x") == 401
    assert await _login(client, disabled.username) == 403

    entries = await _entries(db)
    assert [e.result for e in entries] == [
        LoginResult.SUCCESS,
        LoginResult.INVALID_CREDENTIALS,
        LoginResult.INVALID_CREDENTIALS,
        LoginResult.DISABLED,
    ]
    ok = entries[0]
    assert ok.user_id == user.id
    assert ok.username == user.username
    assert ok.ip_address == "203.0.113.10"
    assert ok.user_agent == "pytest-browser/1.0"
    assert ok.role_name is not None
    assert entries[2].user_id is None
    assert entries[2].username == "nobody-here"


async def test_lockout_is_recorded(client: AsyncClient, factory: Factory, db: AsyncSession) -> None:
    user = await factory.user()
    for _ in range(5):
        await _login(client, user.username, "bad")
    assert await _login(client, user.username) == 429
    entries = await _entries(db)
    assert entries[-1].result is LoginResult.LOCKED


async def test_list_filters_and_permissions(
    client: AsyncClient, factory: Factory, headers_for: Callable[..., Any]
) -> None:
    user = await factory.user()
    await _login(client, user.username)
    await _login(client, user.username, "bad")
    nobody = await headers_for()
    assert (await client.get(f"{API}/user-logs", headers=nobody)).status_code == 403
    viewer = await headers_for("user_log:view")
    everything = await client.get(f"{API}/user-logs", headers=viewer)
    assert everything.status_code == 200
    assert everything.json()["total"] >= 2
    failed = await client.get(
        f"{API}/user-logs", headers=viewer, params={"result": "invalid_credentials"}
    )
    assert {e["result"] for e in failed.json()["items"]} == {"invalid_credentials"}
    mine = await client.get(f"{API}/user-logs", headers=viewer, params={"q": user.username})
    assert mine.json()["total"] == 2
    staff = await client.get(f"{API}/user-logs", headers=viewer, params={"user_type": "student"})
    assert staff.json()["total"] == 0
    today = datetime.now(UTC).date()
    ranged = await client.get(
        f"{API}/user-logs",
        headers=viewer,
        params={"date_from": today.isoformat(), "date_to": today.isoformat(), "q": user.username},
    )
    assert ranged.json()["total"] == 2
    reversed_range = await client.get(
        f"{API}/user-logs",
        headers=viewer,
        params={"date_from": today.isoformat(), "date_to": (today - timedelta(days=1)).isoformat()},
    )
    assert reversed_range.status_code == 422
    bad_result = await client.get(f"{API}/user-logs", headers=viewer, params={"result": "maybe"})
    assert bad_result.status_code == 422


async def test_csv_export_neutralises_formulas(
    client: AsyncClient, headers_for: Callable[..., Any], superadmin_headers: dict[str, str]
) -> None:
    await _login(client, "=HYPERLINK(evil)", "x")
    viewer = await headers_for("user_log:view")
    response = await client.get(
        f"{API}/user-logs/export", headers=viewer, params={"result": "invalid_credentials"}
    )
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/csv")
    assert "attachment" in response.headers["content-disposition"]
    rows = list(csv.reader(io.StringIO(response.text.lstrip("﻿"))))
    assert rows[0][0] == "time_utc"
    assert rows[1][1] == "'=HYPERLINK(evil)"
    logs = await client.get(
        f"{API}/audit-logs", headers=superadmin_headers, params={"entity_type": "user_log"}
    )
    assert logs.json()["total"] == 1
    assert (
        await client.get(f"{API}/user-logs/export", headers=await headers_for())
    ).status_code == 403


async def test_settings_and_purge_are_superadmin_only(
    client: AsyncClient,
    headers_for: Callable[..., Any],
    superadmin_headers: dict[str, str],
    db: AsyncSession,
) -> None:
    viewer = await headers_for("user_log:view")
    settings = await client.get(f"{API}/user-logs/settings", headers=viewer)
    assert settings.json()["retention_days"] == 365
    denied = await client.put(
        f"{API}/user-logs/settings", headers=viewer, json={"retention_days": 90}
    )
    assert denied.status_code == 403
    assert (
        await client.post(f"{API}/user-logs/purge", headers=viewer, json={"older_than_days": 30})
    ).status_code == 403

    invalid = await client.put(
        f"{API}/user-logs/settings", headers=superadmin_headers, json={"retention_days": 5}
    )
    assert invalid.status_code == 422
    updated = await client.put(
        f"{API}/user-logs/settings", headers=superadmin_headers, json={"retention_days": 90}
    )
    assert updated.json()["retention_days"] == 90

    old = UserLogEntry(username="old", result=LoginResult.SUCCESS)
    db.add(old)
    await db.flush()
    old.created_at = datetime.now(UTC) - timedelta(days=40)
    db.add(UserLogEntry(username="recent", result=LoginResult.SUCCESS))
    await db.flush()
    purged = await client.post(
        f"{API}/user-logs/purge", headers=superadmin_headers, json={"older_than_days": 30}
    )
    assert purged.status_code == 200
    assert purged.json()["deleted"] == 1
    assert [e.username for e in await _entries(db)] == ["recent"]
    bad = await client.post(
        f"{API}/user-logs/purge", headers=superadmin_headers, json={"older_than_days": 0}
    )
    assert bad.status_code == 422


@pytest.mark.parametrize(("age_days", "kept"), [(10, True), (400, False)])
async def test_retention_job(db: AsyncSession, age_days: int, kept: bool) -> None:
    entry = UserLogEntry(username="someone", result=LoginResult.SUCCESS)
    db.add(entry)
    await db.flush()
    entry.created_at = datetime.now(UTC) - timedelta(days=age_days)
    await db.flush()
    deleted = await service.apply_retention(db)
    assert deleted == (0 if kept else 1)


def test_csv_cell() -> None:
    assert service.csv_cell("+1-555") == "'+1-555"
    assert service.csv_cell("@sum") == "'@sum"
    assert service.csv_cell("plain") == "plain"
    assert service.csv_cell(None) == ""
    assert service.csv_cell(LoginResult.LOCKED) == "locked"
