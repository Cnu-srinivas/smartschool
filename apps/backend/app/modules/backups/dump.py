"""``pg_dump`` / ``pg_restore`` command lines and a subprocess runner (tests replace it).

The database password is passed through ``PGPASSWORD`` in the child's environment, never
on the command line (where ``ps`` would show it). The tools come from ``postgresql-client``
(installed in the Docker image; its major version must be >= the server's).
"""

from __future__ import annotations

import asyncio
import os
import shutil
from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass
from pathlib import Path

from sqlalchemy.engine import make_url

DUMP_TIMEOUT_SECONDS = 60 * 60


@dataclass(frozen=True, slots=True)
class DbTarget:
    host: str
    port: int
    username: str
    password: str
    database: str

    @classmethod
    def from_url(cls, url: str) -> DbTarget:
        parsed = make_url(url)
        if not parsed.database:
            raise ValueError("The database URL has no database name")
        return cls(
            host=parsed.host or "localhost",
            port=parsed.port or 5432,
            username=parsed.username or "postgres",
            password=parsed.password or "",
            database=parsed.database,
        )

    def connection_args(self) -> list[str]:
        return [f"--host={self.host}", f"--port={self.port}", f"--username={self.username}"]

    def env(self) -> dict[str, str]:
        env = {k: v for k, v in os.environ.items() if not k.startswith("PG")}
        env["PGPASSWORD"] = self.password
        env["PGCONNECT_TIMEOUT"] = "15"
        return env


def pg_dump_args(target: DbTarget, out_file: Path) -> list[str]:
    return [
        "pg_dump",
        "--format=custom",
        "--no-owner",
        "--no-privileges",
        "--compress=6",
        f"--file={out_file}",
        *target.connection_args(),
        f"--dbname={target.database}",
    ]


def pg_restore_args(target: DbTarget, archive: Path) -> list[str]:
    return [
        "pg_restore",
        "--clean",
        "--if-exists",
        "--no-owner",
        "--no-privileges",
        "--single-transaction",
        "--exit-on-error",
        *target.connection_args(),
        f"--dbname={target.database}",
        str(archive),
    ]


def tool_available(name: str) -> bool:
    return shutil.which(name) is not None


@dataclass(frozen=True, slots=True)
class CommandResult:
    returncode: int
    stdout: bytes
    stderr: bytes


type CommandRunner = Callable[[Sequence[str], dict[str, str], float], Awaitable[CommandResult]]


async def run_command(
    args: Sequence[str], env: dict[str, str], limit_seconds: float
) -> CommandResult:
    """Run a command without a shell. Raises ``FileNotFoundError`` when it is not installed
    and ``TimeoutError`` (after killing it) when it takes longer than ``limit_seconds``."""
    process = await asyncio.create_subprocess_exec(
        *args, env=env, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE
    )
    try:
        stdout, stderr = await asyncio.wait_for(process.communicate(), limit_seconds)
    except TimeoutError:
        process.kill()
        await process.wait()
        raise
    return CommandResult(process.returncode or 0, stdout, stderr)


def clean_stderr(stderr: bytes, target: DbTarget) -> str:
    text = stderr.decode("utf-8", "replace").strip()
    if target.password:
        text = text.replace(target.password, "***")
    return text[-1500:] or "no output"
