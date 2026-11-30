"""Restore a database backup from the command line (never over HTTP).

    uv run python -m app.modules.backups.restore --backup-id 12
    uv run python -m app.modules.backups.restore /path/to/smartschool-20261010-010500.dump
    uv run python -m app.modules.backups.restore --backup-id 12 --confirm smartschool   # no prompt

What it does:
1. takes the archive from a local file or from a completed backup (read from the app storage);
2. shows the target database (``DATABASE_URL`` or ``--database-url``) and asks you to type
   its name; ``--confirm <name>`` answers that non-interactively (it must match exactly);
3. runs ``pg_restore --clean --if-exists --single-transaction --exit-on-error``: every table
   is replaced, and on any error nothing is changed.

Stop the API and the worker first, and take a fresh backup if the current data matters.
"""

from __future__ import annotations

import argparse
import asyncio
import sys
import tempfile
from collections.abc import Callable, Sequence
from pathlib import Path

from app.core.config import get_settings
from app.modules.backups import dump

RESTORE_TIMEOUT_SECONDS = 2 * 60 * 60


class RestoreAborted(Exception):
    pass


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m app.modules.backups.restore",
        description="Restore a pg_dump backup into the database (replaces all data).",
    )
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("file", nargs="?", type=Path, help="a .dump archive on this machine")
    source.add_argument("--backup-id", type=int, help="id of a completed backup in the app")
    parser.add_argument("--database-url", help="target database (default: DATABASE_URL)")
    parser.add_argument(
        "--confirm",
        metavar="DATABASE_NAME",
        help="type the target database name to skip the prompt",
    )
    return parser


def confirm(target: dump.DbTarget, answer: str | None, ask: Callable[[str], str]) -> None:
    """Require the exact database name (from ``--confirm`` or typed at the prompt)."""
    if answer is None:
        if not sys.stdin.isatty():
            raise RestoreAborted("No terminal to confirm: pass --confirm <database name>")
        print(  # noqa: T201 - CLI output
            f"\nThis REPLACES every table of database '{target.database}' on "
            f"{target.host}:{target.port} with the backup's contents.\n"
        )
        answer = ask(f"Type the database name ({target.database}) to continue: ")
    if answer.strip() != target.database:
        raise RestoreAborted("Confirmation did not match the database name; nothing was changed")


async def _archive_from_backup(backup_id: int, workdir: Path) -> Path:
    from app.core.db import get_engine, get_sessionmaker
    from app.core.db_registry import load_all_models
    from app.core.storage import create_storage
    from app.modules.backups import repository as repo
    from app.modules.backups.models import BackupStatus

    load_all_models()
    try:
        async with get_sessionmaker()() as session:
            row = await repo.get(session, backup_id)
        if row is None or row.status is not BackupStatus.COMPLETED or not row.storage_key:
            raise RestoreAborted(f"Backup {backup_id} not found or not completed")
        data = await create_storage(get_settings()).read(row.storage_key)
    finally:
        await get_engine().dispose()
    path = workdir / row.filename
    path.write_bytes(data)
    return path


async def restore(
    args: argparse.Namespace,
    *,
    runner: dump.CommandRunner = dump.run_command,
    ask: Callable[[str], str] = input,
) -> int:
    target = dump.DbTarget.from_url(args.database_url or get_settings().database_url)
    with tempfile.TemporaryDirectory(prefix="smartschool-restore-") as tmp:
        if args.backup_id is not None:
            archive = await _archive_from_backup(args.backup_id, Path(tmp))
        else:
            archive = Path(args.file)
            if not archive.is_file():
                raise RestoreAborted(f"File not found: {archive}")
        confirm(target, args.confirm, ask)
        print(f"Restoring {archive.name} into {target.database} ...")  # noqa: T201
        result = await runner(
            dump.pg_restore_args(target, archive), target.env(), RESTORE_TIMEOUT_SECONDS
        )
    if result.returncode != 0:
        print(  # noqa: T201
            f"pg_restore failed (nothing was changed):\n{dump.clean_stderr(result.stderr, target)}",
            file=sys.stderr,
        )
        return result.returncode
    print("Restore completed.")  # noqa: T201
    return 0


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        return asyncio.run(restore(args))
    except RestoreAborted as exc:
        print(f"Aborted: {exc}", file=sys.stderr)  # noqa: T201
        return 2
    except FileNotFoundError:
        print("pg_restore is not installed (install postgresql-client)", file=sys.stderr)  # noqa: T201
        return 3


if __name__ == "__main__":
    raise SystemExit(main())
