"""Backups: super-admin-only endpoints, pg_dump (mocked), retention, schedule and restore CLI."""

from __future__ import annotations

import argparse
from collections.abc import Callable, Sequence
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.storage import LocalStorage
from app.modules.backups import dump, jobs, restore, service
from app.modules.backups.models import BackupArchive, BackupStatus, BackupTrigger
from tests.factories import Factory, auth_headers

API = "/api/v1"
DUMP_BYTES = b"PGDMP fake archive"


def _write_archive(path: str) -> None:
    Path(path).write_bytes(DUMP_BYTES)


def _stored(storage_dir: Path) -> list[Path]:
    return list(storage_dir.rglob("*.dump"))


class FakeRunner:
    def __init__(self, returncode: int = 0, stderr: bytes = b"", exc: Exception | None = None):
        self.returncode, self.stderr, self.exc = returncode, stderr, exc
        self.calls: list[tuple[list[str], dict[str, str]]] = []

    async def __call__(
        self, args: Sequence[str], env: dict[str, str], limit: float
    ) -> dump.CommandResult:
        self.calls.append((list(args), env))
        if self.exc is not None:
            raise self.exc
        out = next((a.split("=", 1)[1] for a in args if a.startswith("--file=")), None)
        if out and self.returncode == 0:
            _write_archive(out)
        return dump.CommandResult(self.returncode, b"", self.stderr)


@pytest.fixture
def runner(monkeypatch: pytest.MonkeyPatch) -> FakeRunner:
    fake = FakeRunner()
    monkeypatch.setattr(service, "runner", fake)
    return fake


async def _create(client: AsyncClient, headers: dict[str, str]) -> dict[str, Any]:
    response = await client.post(f"{API}/backups", headers=headers)
    assert response.status_code == 202, response.text
    return response.json()


async def test_only_superadmins(
    client: AsyncClient, headers_for: Callable[..., Any], runner: FakeRunner
) -> None:
    admin = await headers_for("backup:view", "backup:add", "backup:delete", "restore:view")
    for method, path in [
        ("get", "/backups"),
        ("post", "/backups"),
        ("get", "/backups/settings"),
        ("get", "/backups/1/download"),
        ("delete", "/backups/1"),
        ("get", "/backups/1/restore-command"),
    ]:
        response = await client.request(method.upper(), f"{API}{path}", headers=admin)
        assert response.status_code == 403, path
        assert response.json()["error"]["code"] == "permission_denied"
    nobody = await headers_for()
    assert (await client.get(f"{API}/backups", headers=nobody)).status_code == 403
    assert runner.calls == []


async def test_create_download_and_delete(
    client: AsyncClient, superadmin_headers: dict[str, str], runner: FakeRunner, storage_dir: Path
) -> None:
    backup = await _create(client, superadmin_headers)
    assert backup["status"] == "completed"
    assert backup["size_bytes"] == len(DUMP_BYTES)
    assert backup["filename"].endswith(".dump")
    args, env = runner.calls[0]
    assert args[0] == "pg_dump"
    assert "--format=custom" in args
    assert "PGPASSWORD" in env
    assert not any(env["PGPASSWORD"] and env["PGPASSWORD"] in a for a in args)

    listing = await client.get(f"{API}/backups", headers=superadmin_headers)
    assert listing.json()["total"] == 1
    download = await client.get(
        f"{API}/backups/{backup['id']}/download", headers=superadmin_headers
    )
    assert download.status_code == 200
    assert download.content == DUMP_BYTES
    assert download.headers["content-disposition"].startswith("attachment;")
    stored = _stored(storage_dir)
    assert len(stored) == 1

    command = await client.get(
        f"{API}/backups/{backup['id']}/restore-command", headers=superadmin_headers
    )
    assert command.json()["command"].endswith(f"--backup-id {backup['id']}")

    deleted = await client.delete(f"{API}/backups/{backup['id']}", headers=superadmin_headers)
    assert deleted.status_code == 204
    assert _stored(storage_dir) == []
    logs = await client.get(
        f"{API}/audit-logs", headers=superadmin_headers, params={"entity_type": "backup"}
    )
    assert {item["action"] for item in logs.json()["items"]} >= {"create", "download", "delete"}
    assert (
        await client.get(f"{API}/backups/{backup['id']}/download", headers=superadmin_headers)
    ).status_code == 404


async def test_failed_dump_is_recorded(
    client: AsyncClient, superadmin_headers: dict[str, str], monkeypatch: pytest.MonkeyPatch
) -> None:
    fake = FakeRunner(returncode=1, stderr=b"pg_dump: error: connection refused")
    monkeypatch.setattr(service, "runner", fake)
    failed = await _create(client, superadmin_headers)
    assert failed["status"] == "failed"
    assert "connection refused" in failed["error"]
    no_download = await client.get(
        f"{API}/backups/{failed['id']}/download", headers=superadmin_headers
    )
    assert no_download.status_code == 409
    no_restore = await client.get(
        f"{API}/backups/{failed['id']}/restore-command", headers=superadmin_headers
    )
    assert no_restore.status_code == 409

    monkeypatch.setattr(service, "runner", FakeRunner(exc=FileNotFoundError("pg_dump")))
    missing = await _create(client, superadmin_headers)
    assert "not installed" in missing["error"]


async def test_one_backup_at_a_time(
    client: AsyncClient, superadmin_headers: dict[str, str], db: AsyncSession, runner: FakeRunner
) -> None:
    running = BackupArchive(
        filename="x.dump",
        storage_key="backups/test/running.dump",
        status=BackupStatus.RUNNING,
        trigger=BackupTrigger.MANUAL,
        started_at=datetime.now(UTC),
    )
    db.add(running)
    await db.flush()
    conflict = await client.post(f"{API}/backups", headers=superadmin_headers)
    assert conflict.status_code == 409
    assert (
        await client.delete(f"{API}/backups/{running.id}", headers=superadmin_headers)
    ).status_code == 409
    # A backup stuck for hours is treated as interrupted.
    running.started_at = datetime.now(UTC) - timedelta(hours=3)
    await db.flush()
    backup = await _create(client, superadmin_headers)
    assert backup["status"] == "completed"
    await db.refresh(running)
    assert running.status is BackupStatus.FAILED


async def test_retention_keeps_the_newest(
    client: AsyncClient, superadmin_headers: dict[str, str], runner: FakeRunner, storage_dir: Path
) -> None:
    settings = await client.put(
        f"{API}/backups/settings",
        headers=superadmin_headers,
        json={"retention_count": 2, "schedule_enabled": False, "schedule_hour": 1},
    )
    assert settings.status_code == 200, settings.text
    ids = [(await _create(client, superadmin_headers))["id"] for _ in range(3)]
    listing = await client.get(f"{API}/backups", headers=superadmin_headers)
    assert [b["id"] for b in listing.json()["items"]] == ids[:0:-1]
    assert len(_stored(storage_dir)) == 2


async def test_settings_validation(client: AsyncClient, superadmin_headers: dict[str, str]) -> None:
    current = await client.get(f"{API}/backups/settings", headers=superadmin_headers)
    assert current.json()["retention_count"] == 7
    assert "pg_dump_available" in current.json()
    for body in (
        {"retention_count": 0, "schedule_enabled": False, "schedule_hour": 1},
        {"retention_count": 5, "schedule_enabled": True, "schedule_hour": 24},
    ):
        response = await client.put(
            f"{API}/backups/settings", headers=superadmin_headers, json=body
        )
        assert response.status_code == 422


async def test_scheduled_backup(
    db: AsyncSession, factory: Factory, runner: FakeRunner, storage_dir: Path
) -> None:
    storage = LocalStorage(storage_dir)
    noon = datetime(2026, 10, 10, 12, 5, tzinfo=UTC)
    assert await jobs.run_scheduled_backup(db, storage, now=noon) is None  # disabled
    config = await service.get_or_create_settings(db)
    config.schedule_enabled, config.schedule_hour = True, 12
    await db.flush()
    assert await jobs.run_scheduled_backup(db, storage, now=noon - timedelta(hours=1)) is None
    # The school timezone is UTC in the seeded settings.
    backup_id = await jobs.run_scheduled_backup(db, storage, now=noon)
    assert backup_id is not None
    row = await db.get(BackupArchive, backup_id)
    assert row is not None
    assert row.trigger is BackupTrigger.SCHEDULED
    assert row.status is BackupStatus.COMPLETED
    # Never twice for the same day, even if the cron fires again.
    assert await jobs.run_scheduled_backup(db, storage, now=noon) is None


def test_db_target_and_restore_args() -> None:
    target = dump.DbTarget.from_url("postgresql+asyncpg://app:p%40ss@db.internal:6543/school")
    assert (target.host, target.port, target.username, target.database) == (
        "db.internal",
        6543,
        "app",
        "school",
    )
    assert target.password == "p@ss"
    args = dump.pg_restore_args(target, Path("/tmp/x.dump"))  # noqa: S108
    assert "--single-transaction" in args
    assert "--clean" in args
    assert "p@ss" not in " ".join(args)
    assert target.env()["PGPASSWORD"] == "p@ss"
    assert (
        dump.clean_stderr(b"FATAL: password p@ss rejected", target)
        == "FATAL: password *** rejected"
    )


def _args(**values: Any) -> argparse.Namespace:
    base = {"file": None, "backup_id": None, "database_url": None, "confirm": None}
    return argparse.Namespace(**{**base, **values})


async def test_restore_cli_requires_matching_confirmation(tmp_path: Path) -> None:
    archive = tmp_path / "b.dump"
    archive.write_bytes(DUMP_BYTES)
    url = "postgresql+asyncpg://u:pw@localhost:5432/school"
    fake = FakeRunner()
    with pytest.raises(restore.RestoreAborted):
        await restore.restore(_args(file=archive, database_url=url, confirm="other"), runner=fake)
    with pytest.raises(restore.RestoreAborted):
        await restore.restore(
            _args(file=tmp_path / "missing.dump", database_url=url, confirm="school"), runner=fake
        )
    assert fake.calls == []

    code = await restore.restore(
        _args(file=archive, database_url=url, confirm="school"), runner=fake
    )
    assert code == 0
    args, env = fake.calls[0]
    assert args[0] == "pg_restore"
    assert args[-1] == str(archive)
    assert env["PGPASSWORD"] == "pw"

    failing = FakeRunner(returncode=1, stderr=b"pg_restore: error")
    code = await restore.restore(
        _args(file=archive, database_url=url, confirm="school"), runner=failing
    )
    assert code == 1


def test_restore_cli_parser_and_prompt(monkeypatch: pytest.MonkeyPatch) -> None:
    parser = restore.build_parser()
    parsed = parser.parse_args(["--backup-id", "4", "--confirm", "school"])
    assert parsed.backup_id == 4
    with pytest.raises(SystemExit):
        parser.parse_args([])  # a source is required
    target = dump.DbTarget.from_url("postgresql://u@h/school")
    monkeypatch.setattr(restore.sys.stdin, "isatty", lambda: True)
    restore.confirm(target, None, lambda prompt: "school")
    with pytest.raises(restore.RestoreAborted):
        restore.confirm(target, None, lambda prompt: "nope")
    monkeypatch.setattr(restore.sys.stdin, "isatty", lambda: False)
    with pytest.raises(restore.RestoreAborted):
        restore.confirm(target, None, lambda prompt: "school")


async def test_job_entry_point(
    db: AsyncSession, monkeypatch: pytest.MonkeyPatch, runner: FakeRunner, storage_dir: Path
) -> None:
    from contextlib import asynccontextmanager

    @asynccontextmanager
    async def session() -> Any:
        yield db

    monkeypatch.setattr(jobs, "open_session", session)
    row = await service.new_backup(db, None, BackupTrigger.MANUAL)
    await db.commit()
    result = await jobs.run_backup({"storage": LocalStorage(storage_dir)}, backup_id=row.id)
    assert result == "completed"
    again = await jobs.run_backup({"storage": LocalStorage(storage_dir)}, backup_id=row.id)
    assert again == "completed"  # idempotent: not dumped twice
    assert len(runner.calls) == 1
    assert await jobs.run_backup({}, backup_id=999999) == "missing"


async def test_portal_users_are_refused(client: AsyncClient, factory: Factory) -> None:
    from app.modules.users.models import UserType

    student = await factory.user(user_type=UserType.STUDENT, student=await factory.student())
    response = await client.get(f"{API}/backups", headers=auth_headers(student))
    assert response.status_code == 403
