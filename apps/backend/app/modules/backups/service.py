"""Backups: create (``pg_dump`` in the worker), list, download, delete, retention, schedule.

Rules (fixing docs/02 section 7, docs/62 section 3.13 and fix P28):
- Super admin only, on every endpoint (the ``backup`` permission is required as well).
- Backups live in the app storage under ``backups/`` with random names; they are never
  served by path, only through the authenticated download endpoint.
- One backup at a time; a pending/running backup older than :data:`STALE_AFTER` counts as
  interrupted (worker crash) and is marked failed.
- After each successful backup only the newest ``retention_count`` completed backups are
  kept; failed rows are pruned after :data:`FAILED_KEEP`.
- Restore is CLI-only (``python -m app.modules.backups.restore``).
"""

from __future__ import annotations

import hashlib
import secrets
import tempfile
from datetime import timedelta
from pathlib import Path

import anyio
import structlog
from fastapi.responses import Response
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import audit
from app.core.config import Settings, get_settings
from app.core.db import utcnow
from app.core.deps import CurrentUser
from app.core.errors import Conflict, NotFound
from app.core.pagination import Page, PageParams, apply_sort, paginate
from app.core.storage import Storage
from app.modules.backups import dump
from app.modules.backups import repository as repo
from app.modules.backups.models import BackupArchive, BackupSettings, BackupStatus, BackupTrigger
from app.modules.backups.schemas import (
    BackupRead,
    BackupSettingsRead,
    BackupSettingsUpdate,
    RestoreCommand,
)
from app.workers.queue import InlineQueue, JobQueue

logger = structlog.get_logger(__name__)

JOB_NAME = "run_backup"
STALE_AFTER = timedelta(hours=2)
FAILED_KEEP = timedelta(days=30)
SORTABLE = {
    "created_at": BackupArchive.created_at,
    "size_bytes": BackupArchive.size_bytes,
    "status": BackupArchive.status,
}

# Replaced in tests (no real pg_dump there).
runner: dump.CommandRunner = dump.run_command


# --- Settings ----------------------------------------------------------------------------------


async def get_or_create_settings(db: AsyncSession) -> BackupSettings:
    row = await repo.get_settings_row(db)
    if row is None:
        row = BackupSettings(retention_count=7, schedule_enabled=False, schedule_hour=1)
        db.add(row)
        await db.flush()
    return row


def _settings_read(row: BackupSettings) -> BackupSettingsRead:
    return BackupSettingsRead(
        retention_count=row.retention_count,
        schedule_enabled=row.schedule_enabled,
        schedule_hour=row.schedule_hour,
        pg_dump_available=dump.tool_available("pg_dump"),
        updated_at=row.updated_at,
    )


async def read_settings(db: AsyncSession) -> BackupSettingsRead:
    row = await get_or_create_settings(db)
    await db.commit()
    return _settings_read(row)


async def update_settings(
    db: AsyncSession, actor: CurrentUser, data: BackupSettingsUpdate
) -> BackupSettingsRead:
    row = await get_or_create_settings(db)
    fields = ("retention_count", "schedule_enabled", "schedule_hour")
    before = audit.snapshot(row, fields)
    for field, value in data.model_dump().items():
        setattr(row, field, value)
    await audit.record(
        db,
        actor,
        "update",
        "backup_settings",
        row.id,
        audit.diff(before, audit.snapshot(row, fields)),
    )
    await db.commit()
    return _settings_read(row)


# --- List / read -------------------------------------------------------------------------------


async def list_backups(
    db: AsyncSession, params: PageParams, *, status: BackupStatus | None
) -> Page[BackupRead]:
    stmt = apply_sort(
        repo.list_stmt(status),
        params.sort,
        SORTABLE,
        [BackupArchive.created_at.desc(), BackupArchive.id.desc()],
    )
    rows, total = await paginate(db, stmt, params)
    return Page[BackupRead](
        items=[BackupRead.model_validate(r) for r in rows],
        total=total,
        page=params.page,
        size=params.size,
    )


async def _backup_or_404(db: AsyncSession, backup_id: int) -> BackupArchive:
    row = await repo.get(db, backup_id)
    if row is None:
        raise NotFound("Backup not found")
    return row


# --- Create --------------------------------------------------------------------------------------


def _new_names(settings: Settings) -> tuple[str, str]:
    now = utcnow()
    database = dump.DbTarget.from_url(settings.database_url).database
    filename = f"{database}-{now:%Y%m%d-%H%M%S}.dump"
    key = f"backups/{now:%Y/%m}/{now:%Y%m%d-%H%M%S}-{secrets.token_hex(8)}.dump"
    return filename, key.lower()


async def _expire_stale(db: AsyncSession) -> list[BackupArchive]:
    """Mark interrupted backups failed; return the ones still genuinely in progress."""
    active: list[BackupArchive] = []
    cutoff = utcnow() - STALE_AFTER
    for row in await repo.in_progress(db):
        if (row.started_at or row.created_at) < cutoff:
            row.status = BackupStatus.FAILED
            row.error = "Interrupted (the worker stopped before the backup finished)"
            row.finished_at = utcnow()
        else:
            active.append(row)
    return active


async def new_backup(
    db: AsyncSession, actor_id: int | None, trigger: BackupTrigger
) -> BackupArchive:
    if await _expire_stale(db):
        raise Conflict("A backup is already in progress")
    filename, key = _new_names(get_settings())
    row = BackupArchive(
        filename=filename,
        storage_key=key,
        status=BackupStatus.PENDING,
        trigger=trigger,
        created_by_id=actor_id,
    )
    db.add(row)
    await db.flush()
    return row


async def create_backup(
    db: AsyncSession, storage: Storage, queue: JobQueue, actor: CurrentUser
) -> BackupRead:
    row = await new_backup(db, actor.id, BackupTrigger.MANUAL)
    await audit.record(db, actor, "create", "backup", row.id, {"filename": row.filename})
    await db.commit()
    if isinstance(queue, InlineQueue):  # tests / tiny setups: run in this request
        await perform_backup(db, storage, row.id)
    else:
        try:
            await queue.enqueue(JOB_NAME, backup_id=row.id)
        except Exception as exc:  # Redis down
            logger.exception("backup_enqueue_failed", backup_id=row.id)
            row.status = BackupStatus.FAILED
            row.error = f"Could not queue the backup job: {str(exc)[:200]}"
            row.finished_at = utcnow()
            await db.commit()
    await db.refresh(row)
    return BackupRead.model_validate(row)


async def perform_backup(
    db: AsyncSession, storage: Storage, backup_id: int, *, settings: Settings | None = None
) -> BackupArchive | None:
    """Run ``pg_dump`` for a pending backup and store the archive (idempotent: a backup that
    is no longer pending is left alone)."""
    settings = settings or get_settings()
    row = await repo.get(db, backup_id, for_update=True)
    if row is None or row.status is not BackupStatus.PENDING:
        await db.commit()  # release the row lock; nothing changed
        return row
    row.status = BackupStatus.RUNNING
    row.started_at = utcnow()
    await db.commit()

    target = dump.DbTarget.from_url(settings.database_url)
    error: str | None = None
    data = b""
    with tempfile.TemporaryDirectory(prefix="smartschool-backup-") as tmp:
        out_file = Path(tmp) / "backup.dump"
        try:
            result = await runner(
                dump.pg_dump_args(target, out_file), target.env(), dump.DUMP_TIMEOUT_SECONDS
            )
            if result.returncode != 0:
                error = f"pg_dump failed: {dump.clean_stderr(result.stderr, target)}"
            else:
                data = await anyio.Path(out_file).read_bytes()
                if not data:
                    error = "pg_dump produced an empty file"
        except FileNotFoundError:
            error = "pg_dump is not installed on this server (install postgresql-client)"
        except TimeoutError:
            error = f"pg_dump took longer than {dump.DUMP_TIMEOUT_SECONDS // 60} minutes"
        except OSError as exc:
            error = f"pg_dump could not run: {str(exc)[:300]}"

    if error is None and row.storage_key:
        try:
            await storage.save(row.storage_key, data, "application/octet-stream")
        except Exception as exc:
            error = f"Could not store the backup: {str(exc)[:300]}"

    row.finished_at = utcnow()
    if error is not None:
        logger.warning("backup_failed", backup_id=row.id, error=error)
        row.status, row.error = BackupStatus.FAILED, error
        await db.commit()
        return row
    row.status = BackupStatus.COMPLETED
    row.size_bytes = len(data)
    row.sha256 = hashlib.sha256(data).hexdigest()
    row.error = None
    await db.commit()
    logger.info("backup_completed", backup_id=row.id, size=row.size_bytes)
    await apply_retention(db, storage)
    return row


async def apply_retention(db: AsyncSession, storage: Storage) -> int:
    """Delete completed backups beyond ``retention_count`` and old failed rows."""
    config = await get_or_create_settings(db)
    removed = 0
    for row in (await repo.completed_newest_first(db))[config.retention_count :]:
        if row.storage_key:
            try:
                await storage.delete(row.storage_key)
            except Exception:
                logger.exception("backup_retention_delete_failed", backup_id=row.id)
                continue
        await db.delete(row)
        removed += 1
    for row in await repo.failed_before(db, utcnow() - FAILED_KEEP):
        await db.delete(row)
    if removed:
        await audit.record(db, None, "retention", "backup", None, {"removed": removed})
    await db.commit()
    return removed


# --- Download / delete ---------------------------------------------------------------------------


async def download(
    db: AsyncSession, storage: Storage, actor: CurrentUser, backup_id: int
) -> Response:
    row = await _backup_or_404(db, backup_id)
    if row.status is not BackupStatus.COMPLETED or not row.storage_key:
        raise Conflict("Only completed backups can be downloaded")
    try:
        content = await storage.read(row.storage_key)
    except FileNotFoundError as exc:
        raise NotFound("The backup file is missing from storage") from exc
    await audit.record(db, actor, "download", "backup", row.id, {"filename": row.filename})
    await db.commit()
    return Response(
        content=content,
        media_type="application/octet-stream",
        headers={
            "Content-Disposition": f'attachment; filename="{row.filename}"',
            "Cache-Control": "private, no-store",
            "X-Content-Type-Options": "nosniff",
        },
    )


async def delete_backup(
    db: AsyncSession, storage: Storage, actor: CurrentUser, backup_id: int
) -> None:
    row = await _backup_or_404(db, backup_id)
    if row.status in (BackupStatus.PENDING, BackupStatus.RUNNING):
        raise Conflict("This backup is still in progress")
    key, filename = row.storage_key, row.filename
    await db.delete(row)
    await audit.record(db, actor, "delete", "backup", backup_id, {"filename": filename})
    await db.commit()
    if key:
        try:
            await storage.delete(key)
        except Exception:
            logger.exception("backup_file_delete_failed", backup_id=backup_id)


def restore_command(row: BackupArchive) -> RestoreCommand:
    command = f"uv run python -m app.modules.backups.restore --backup-id {row.id}"
    return RestoreCommand(
        command=command,
        steps=[
            "Stop the API and the worker so nothing writes to the database.",
            "On the server, from apps/backend (or `docker compose run --rm backend ...`), run "
            "the command above; it asks you to type the database name to confirm.",
            "The restore replaces every table in the database and runs in one transaction: "
            "on error nothing is changed.",
            "Start the API and the worker again, then sign in and check the data.",
        ],
    )


async def read_restore_command(db: AsyncSession, backup_id: int) -> RestoreCommand:
    row = await _backup_or_404(db, backup_id)
    if row.status is not BackupStatus.COMPLETED:
        raise Conflict("Only completed backups can be restored")
    return restore_command(row)
