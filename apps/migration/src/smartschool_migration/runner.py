"""Orchestration: prepare the target, run the selected steps, record the run."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from smartschool_migration.backend import load_models
from smartschool_migration.config import MigrationSettings
from smartschool_migration.context import Context, ProgressFn
from smartschool_migration.legacy import LegacyDB
from smartschool_migration.steps import MARKER, REQUIRES, STEP_NAMES, STEPS
from smartschool_migration.target import (
    IdMap,
    Issue,
    ensure_bookkeeping,
    finish_run,
    make_engine,
    start_run,
)


class MigrationError(RuntimeError):
    pass


@dataclass
class RunResult:
    run_id: int
    steps: list[str]
    dry_run: bool
    timezone: str
    stats: dict[str, dict[str, dict[str, int]]] = field(default_factory=dict)
    issues: dict[str, dict[str, int]] = field(default_factory=dict)
    warnings: list[str] = field(default_factory=list)
    issue_list: list[Issue] = field(default_factory=list)


def select_steps(only: Sequence[str] | None) -> list[str]:
    if not only:
        return list(STEP_NAMES)
    wanted = {s.strip().lower() for s in only if s.strip()}
    unknown = wanted - set(STEP_NAMES)
    if unknown:
        raise MigrationError(
            f"Unknown step(s): {', '.join(sorted(unknown))}. Steps: {', '.join(STEP_NAMES)}"
        )
    return [s for s in STEP_NAMES if s in wanted]


def resolve_timezone(configured: str, legacy: LegacyDB) -> tuple[ZoneInfo, str | None]:
    """Explicit setting first, then legacy ``sch_settings.timezone``, then UTC (warned)."""
    if configured:
        return ZoneInfo(configured), None
    name = None
    if legacy.has_table("sch_settings"):
        name = legacy.scalar("SELECT timezone FROM sch_settings ORDER BY id LIMIT 1")
    if name:
        try:
            return ZoneInfo(str(name).strip()), None
        except (ZoneInfoNotFoundError, ValueError):
            pass
    return ZoneInfo("UTC"), "No valid school timezone configured or in legacy settings; using UTC"


async def prepare_target(url: str, create_schema: bool) -> dict[str, Any]:
    """Create the rewrite's tables (dev/test only) and run the backend's idempotent seeds.

    In production the schema comes from the backend's Alembic migrations
    (``uv run alembic upgrade head`` in apps/backend); ``create_schema`` is for local runs.
    """
    base = load_models()
    engine = make_engine(url)
    try:
        if create_schema:
            async with engine.begin() as conn:
                await conn.run_sync(base.metadata.create_all)
        from app.seeds import run_all

        async with AsyncSession(engine, expire_on_commit=False) as session:
            summary = await run_all(session, with_superadmin=False)
            await ensure_bookkeeping(session)
            await session.commit()
        return summary
    finally:
        await engine.dispose()


async def _check_target(session: AsyncSession) -> None:
    try:
        roles = await session.scalar(text("SELECT count(*) FROM roles"))
        settings = await session.scalar(text("SELECT count(*) FROM school_settings"))
    except Exception as exc:
        raise MigrationError(
            "Target schema not found. Run the backend's Alembic migrations (or"
            " `migrate prepare-target --create-schema` for a local database)."
        ) from exc
    if not roles or not settings:
        raise MigrationError("Target is not seeded. Run `migrate prepare-target` first.")


async def run_migration(
    settings: MigrationSettings,
    *,
    only: Sequence[str] | None = None,
    dry_run: bool = False,
    batch_size: int | None = None,
    timezone: str | None = None,
    progress: ProgressFn | None = None,
) -> RunResult:
    steps = select_steps(only)
    legacy = LegacyDB(settings.legacy_mysql_url.get_secret_value())
    engine = make_engine(settings.target_database_url.get_secret_value())
    load_models()
    tz, tz_warning = resolve_timezone(timezone or settings.school_timezone, legacy)
    result = RunResult(run_id=0, steps=steps, dry_run=dry_run, timezone=tz.key)
    if tz_warning:
        result.warnings.append(tz_warning)
    options = {
        "steps": steps,
        "dry_run": dry_run,
        "batch_size": batch_size or settings.batch_size,
        "timezone": tz.key,
    }
    try:
        async with AsyncSession(engine, expire_on_commit=False, autoflush=False) as session:
            await _check_target(session)
            await ensure_bookkeeping(session)
            run_id = await start_run(session, options)
            if not dry_run:
                await session.commit()
            result.run_id = run_id
            ctx = Context(
                legacy=legacy,
                session=session,
                tz=tz,
                batch_size=batch_size or settings.batch_size,
                dry_run=dry_run,
                idmap=IdMap(session),
                progress=progress,
            )
            for name in steps:
                for need in REQUIRES.get(name, ()):
                    marker = MARKER.get(need)
                    if need not in steps and marker and not await ctx.idmap.count(marker):
                        result.warnings.append(
                            f"Step '{name}' needs '{need}', which has never run: its rows"
                            " will be skipped as missing_parent."
                        )
            done: list[str] = []
            status = "failed"
            try:
                for module in STEPS:
                    if module.STEP not in steps:
                        continue
                    ctx.step = module.STEP
                    ctx.say(f"step {module.STEP}")
                    await module.run(ctx)
                    done.append(module.STEP)
                status = "dry_run" if dry_run else "completed"
            finally:
                result.stats = {
                    s: {e: dict(c) for e, c in ents.items()} for s, ents in ctx.stats.items()
                }
                result.issues = ctx.issues.summary()
                if dry_run or status == "failed":
                    await session.rollback()
                if not dry_run:
                    # Issues of completed steps are kept even when a later step failed.
                    await ctx.issues.persist(session, done, run_id)
                    from app.core import audit

                    await audit.record(
                        session,
                        None,
                        "legacy_migration",
                        "legacy_migration_run",
                        run_id,
                        {"status": status, "steps": done, "issues": result.issues},
                    )
                    await finish_run(
                        session, run_id, status, {"stats": result.stats, "issues": result.issues}
                    )
                    await session.commit()
            result.issue_list = ctx.issues.issues
            return result
    finally:
        legacy.close()
        await engine.dispose()
