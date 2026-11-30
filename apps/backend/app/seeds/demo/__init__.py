"""Demo data for dev/staging: ``uv run python -m app.seeds.demo [--reset --yes] [--today D]``.

The runner:

1. refuses to run with ``APP_ENV=production``;
2. forces offline delivery (console email/SMS, inline job queue, no admin-saved provider) so
   nothing is ever emailed or texted;
3. refuses when demo data already exists (a user whose username starts with
   ``DEMO_PREFIX``) unless ``--reset --yes`` was given, which **wipes the whole database**
   (drop/recreate the ``public`` schema, then ``alembic upgrade head``);
4. runs the base seeds (``app.seeds.run_all``), then the core seeders
   (``app.seeds.demo.core.SEEDERS``) and the extended ones
   (``app.seeds.demo.extended.SEEDERS``, skipped with a warning when the package is
   missing), committing after each; a failing seeder stops the run and is named;
5. prints counts and the demo logins, and writes ``docs/rewrite/DEMO_DATA.md``.

Everything is deterministic: ``random.Random(20261020)`` and a fixed ``ctx.today``.
"""

from __future__ import annotations

import asyncio
import os
import random
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path
from typing import Any

from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from app.seeds.demo.context import DEMO_PASSWORD, DEMO_PREFIX, DemoContext
from app.seeds.demo.core import SEEDERS as CORE_SEEDERS
from app.seeds.demo.core import Seeder

SEED = 20261020
BACKEND_DIR = Path(__file__).resolve().parents[3]
REPO_ROOT = BACKEND_DIR.parents[1]
DOC_PATH = REPO_ROOT / "docs" / "rewrite" / "DEMO_DATA.md"

OFFLINE_ENV = {
    "EMAIL_BACKEND": "console",
    "SMS_PROVIDER": "console",
    "TASK_QUEUE_BACKEND": "inline",
}


class DemoRefused(RuntimeError):
    """The runner will not seed (production, or demo data exists without --reset)."""


class SeederFailed(RuntimeError):
    def __init__(self, name: str, error: BaseException) -> None:
        details = getattr(error, "details", None)
        extra = f" (details: {str(details)[:500]})" if details else ""
        super().__init__(f"Seeder {name} failed: {type(error).__name__}: {error}{extra}")
        self.seeder = name
        self.error = error


@dataclass(slots=True)
class SeederResult:
    name: str
    counts: dict[str, int]
    seconds: float


@dataclass(slots=True)
class DemoReport:
    ctx: DemoContext
    results: list[SeederResult] = field(default_factory=list)
    extended_loaded: bool = False
    seconds: float = 0.0


# --- Guards --------------------------------------------------------------------------------


def ensure_not_production() -> None:
    from app.core.config import get_settings

    if get_settings().is_production:
        raise DemoRefused("Refusing to seed demo data: APP_ENV=production")


def force_offline_delivery() -> None:
    """Console email/SMS and the inline queue, whatever ``.env`` says; admin-saved provider
    configurations are ignored. Safe to call more than once."""
    from app.core.config import get_settings
    from app.integrations.email import base as email_base
    from app.integrations.email import set_email_config_loader
    from app.integrations.sms import base as sms_base
    from app.integrations.sms import set_sms_config_loader
    from app.modules.communications import notify

    settings = get_settings()
    if (
        settings.email_backend != "console"
        or settings.sms_provider != "console"
        or settings.task_queue_backend != "inline"
    ):
        os.environ.update(OFFLINE_ENV)
        get_settings.cache_clear()
    email_base.get_email_sender.cache_clear()
    sms_base.get_sms_sender.cache_clear()
    notify._default_queue.cache_clear()
    set_email_config_loader(None)
    set_sms_config_loader(None)
    settings = get_settings()
    if settings.email_backend != "console" or settings.sms_provider != "console":
        raise RuntimeError("could not force the console email/SMS senders")


async def demo_data_exists(db: AsyncSession) -> bool:
    from app.modules.users.models import User

    pattern = DEMO_PREFIX.replace("_", r"\_").replace("%", r"\%") + "%"
    count = await db.scalar(
        select(func.count()).select_from(User).where(User.username.ilike(pattern))
    )
    return bool(count)


async def check_can_seed(db: AsyncSession, *, reset: bool, yes: bool) -> bool:
    """Returns True when the database must be wiped first. Raises :class:`DemoRefused`."""
    ensure_not_production()
    if reset and not yes:
        raise DemoRefused("--reset wipes the whole database; add --yes to confirm")
    if reset:
        return True
    if await demo_data_exists(db):
        raise DemoRefused(
            f"Demo data already exists (users named '{DEMO_PREFIX}*'). Re-run with "
            "--reset --yes to wipe the database and seed it again."
        )
    return False


# --- Reset ---------------------------------------------------------------------------------


def _alembic_upgrade_head() -> None:
    from alembic.config import Config

    from alembic import command

    config = Config(str(BACKEND_DIR / "alembic.ini"))
    config.set_main_option("script_location", str(BACKEND_DIR / "alembic"))
    command.upgrade(config, "head")


async def reset_database(engine: AsyncEngine) -> None:
    """Drop and recreate the ``public`` schema, then migrate to head (Alembic API)."""
    async with engine.begin() as conn:
        owner = await conn.scalar(text("SELECT current_user"))
        await conn.execute(text("DROP SCHEMA IF EXISTS public CASCADE"))
        await conn.execute(text(f'CREATE SCHEMA public AUTHORIZATION "{owner}"'))
    await engine.dispose()
    # env.py runs its own event loop (asyncio.run), so migrate from a worker thread.
    await asyncio.to_thread(_alembic_upgrade_head)


# --- Seeding -------------------------------------------------------------------------------


def load_extended(warn: Callable[[str], None] = print) -> list[Seeder] | None:
    try:
        from app.seeds.demo.extended import SEEDERS as EXTENDED
    except ImportError as exc:
        warn(f"warning: extended demo seeders not available ({exc}); seeding core only")
        return None
    return list(EXTENDED)


def new_context(today: date | None = None) -> DemoContext:
    from app.core.config import get_settings
    from app.core.storage import create_storage
    from app.workers.queue import InlineQueue

    ctx = DemoContext(today=today or date.today(), rng=random.Random(SEED))  # noqa: S311
    ctx.refs["queue"] = InlineQueue()
    ctx.refs["storage"] = create_storage(get_settings())
    return ctx


async def run_seeders(
    db: AsyncSession,
    ctx: DemoContext,
    seeders: Sequence[Seeder],
    log: Callable[[str], None] = print,
) -> list[SeederResult]:
    """Run each seeder in its own transaction (commit after each). Stops at the first
    failure with :class:`SeederFailed` naming the seeder."""
    results: list[SeederResult] = []
    for seeder in seeders:
        name = getattr(seeder, "__name__", repr(seeder))
        started = time.perf_counter()
        try:
            counts = await seeder(db, ctx)
            await db.commit()
        except Exception as exc:
            await db.rollback()
            raise SeederFailed(name, exc) from exc
        elapsed = time.perf_counter() - started
        results.append(SeederResult(name, dict(counts or {}), elapsed))
        log(f"  {name:<28} {elapsed:6.1f}s  {_fmt_counts(counts or {})}")
    return results


def _fmt_counts(counts: dict[str, Any]) -> str:
    return ", ".join(f"{k}={v}" for k, v in counts.items())


async def run_demo(
    *,
    reset: bool = False,
    yes: bool = False,
    today: date | None = None,
    include_extended: bool = True,
    write_docs: bool = True,
    log: Callable[[str], None] = print,
) -> DemoReport:
    from app.core.db import get_engine, get_sessionmaker
    from app.core.db_registry import load_all_models
    from app.seeds import run_all

    ensure_not_production()
    force_offline_delivery()
    load_all_models()
    started = time.perf_counter()
    engine = get_engine()
    async with get_sessionmaker()() as db:
        wipe = await check_can_seed(db, reset=reset, yes=yes)
    if wipe:
        log("Resetting the database (drop schema public + alembic upgrade head) ...")
        await reset_database(engine)
    async with get_sessionmaker()() as db:
        log("Base seeds (permissions, roles, settings, superadmin, module defaults) ...")
        await run_all(db)
        ctx = new_context(today)
        report = DemoReport(ctx=ctx)
        log(f"Core demo seeders (today = {ctx.today.isoformat()}):")
        report.results += await run_seeders(db, ctx, CORE_SEEDERS, log)
        extended = load_extended(log) if include_extended else None
        if extended is not None:
            report.extended_loaded = True
            log("Extended demo seeders:")
            report.results += await run_seeders(db, ctx, extended, log)
    report.seconds = time.perf_counter() - started
    if write_docs:
        from app.seeds.demo.core.report import write_demo_doc

        write_demo_doc(report, DOC_PATH)
    print_summary(report, log)
    return report


def print_summary(report: DemoReport, log: Callable[[str], None] = print) -> None:
    from app.seeds.demo.core.report import logins_table

    log("")
    log(
        f"Demo data ready in {report.seconds:.1f}s"
        + ("" if report.extended_loaded else " (core only: extended seeders not loaded)")
    )
    log(f"Every demo login uses the password: {DEMO_PASSWORD}")
    log("")
    for line in logins_table(report.ctx, markdown=False):
        log(line)
    log("")
    log(f"Details: {DOC_PATH.relative_to(REPO_ROOT)}")


__all__ = [
    "DEMO_PASSWORD",
    "DemoRefused",
    "DemoReport",
    "SeederFailed",
    "check_can_seed",
    "demo_data_exists",
    "ensure_not_production",
    "force_offline_delivery",
    "load_extended",
    "new_context",
    "reset_database",
    "run_demo",
    "run_seeders",
]
