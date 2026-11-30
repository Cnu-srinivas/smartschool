"""Command line: ``migrate plan | prepare-target | run | verify | report``."""

from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Annotated

import typer
from rich.console import Console
from rich.table import Table

from smartschool_migration.config import MigrationSettings, get_settings
from smartschool_migration.runner import MigrationError, prepare_target, run_migration
from smartschool_migration.steps import STEP_NAMES

app = typer.Typer(
    add_completion=False,
    no_args_is_help=True,
    help="Migrate a legacy Smart School (MySQL) database into the rewrite (PostgreSQL).",
)
console = Console()


def _settings(need_legacy: bool = True) -> MigrationSettings:
    settings = get_settings()
    if need_legacy and not settings.legacy_mysql_url.get_secret_value():
        raise typer.BadParameter("LEGACY_MYSQL_URL is not set (apps/migration/.env)")
    if not settings.target_database_url.get_secret_value():
        raise typer.BadParameter("TARGET_DATABASE_URL is not set (apps/migration/.env)")
    return settings


@app.command()
def plan() -> None:
    """Connect to both databases; show row counts and where each legacy table goes."""
    from smartschool_migration.plan import build_plan

    result = asyncio.run(build_plan(_settings()))
    table = Table(title="Migration plan")
    for col in ("step", "legacy", "rows", "target", "note"):
        table.add_column(col)
    for r in result.rows:
        table.add_row(r.step, r.legacy, "" if r.rows is None else str(r.rows), r.target, r.note)
    console.print(table)
    if result.unmapped:
        extra = Table(title="Legacy tables with rows that no step migrates")
        extra.add_column("table")
        extra.add_column("rows", justify="right")
        extra.add_column("kind")
        for name, n, kind in sorted(result.unmapped, key=lambda r: (r[2], r[0])):
            extra.add_row(name, str(n), "[yellow]data[/yellow]" if kind == "data" else kind)
        console.print(extra)
    console.print(
        f"Target: {'ready' if result.target_ok else result.target_note or 'not ready'}; "
        f"already mapped: {sum(result.mapped.values())} rows in {len(result.mapped)} entities"
    )


@app.command("prepare-target")
def prepare_target_cmd(
    create_schema: Annotated[
        bool, typer.Option(help="Create missing tables with metadata.create_all (dev/test only)")
    ] = False,
) -> None:
    """Run the backend's idempotent seeds (permissions, roles, settings) on the target."""
    summary = asyncio.run(
        prepare_target(
            _settings(need_legacy=False).target_database_url.get_secret_value(), create_schema
        )
    )
    console.print(f"Target prepared: {summary}")


@app.command()
def run(
    only: Annotated[
        str | None,
        typer.Option(help=f"Comma-separated steps ({', '.join(STEP_NAMES)})"),
    ] = None,
    dry_run: Annotated[
        bool, typer.Option("--dry-run", help="Run everything in one transaction, then roll back")
    ] = False,
    batch_size: Annotated[int | None, typer.Option(min=1, max=20000)] = None,
    timezone: Annotated[
        str | None, typer.Option(help="School timezone (IANA); overrides SCHOOL_TIMEZONE")
    ] = None,
) -> None:
    """Migrate (idempotent: reruns update mapped rows, never duplicate them)."""
    settings = _settings()
    steps = [s for s in (only or "").split(",") if s.strip()] or None
    try:
        with console.status("migrating...") as status:
            result = asyncio.run(
                run_migration(
                    settings,
                    only=steps,
                    dry_run=dry_run,
                    batch_size=batch_size,
                    timezone=timezone,
                    progress=lambda msg: status.update(msg),
                )
            )
    except MigrationError as exc:
        console.print(f"[red]{exc}[/red]")
        raise typer.Exit(2) from exc
    for w in result.warnings:
        console.print(f"[yellow]warning:[/yellow] {w}")
    table = Table(
        title=f"Run #{result.run_id}{' (dry run, rolled back)' if dry_run else ''}"
        f" - timezone {result.timezone}"
    )
    for col in ("step", "entity", "inserted", "updated", "upserted", "skipped"):
        table.add_column(col)
    for step, entities in result.stats.items():
        for entity, c in entities.items():
            table.add_row(
                step,
                entity,
                *(str(c.get(k, "")) for k in ("inserted", "updated", "upserted", "skipped")),
            )
    console.print(table)
    for step, sev in result.issues.items():
        console.print(f"issues in {step}: {sev}")
    console.print("Next: `migrate verify`, then `migrate report`.")


@app.command()
def verify() -> None:
    """Compare legacy and migrated row counts and money totals."""
    from smartschool_migration.verify import verify as do_verify

    result = asyncio.run(do_verify(_settings()))
    table = Table(title="Verification")
    for col in ("group", "check", "legacy", "new", "ok", "note"):
        table.add_column(col)
    for c in result.checks:
        mark = "[green]ok[/green]" if c.ok else "[red]DIFF[/red]"
        table.add_row(c.group, c.name, str(c.legacy), str(c.new), mark, c.note if not c.ok else "")
    console.print(table)
    if not result.ok:
        console.print("[red]Differences found[/red]: check `migrate report` for skipped rows.")
        raise typer.Exit(1)
    console.print("[green]All checks passed.[/green]")


@app.command()
def report(
    out: Annotated[Path | None, typer.Option(help="Output directory")] = None,
    channels: Annotated[str, typer.Option(help="Channels for set-password links")] = "email,sms",
) -> None:
    """Write issues (Markdown + CSV) and the set-password list/batches."""
    from smartschool_migration.report import write_report

    settings = _settings(need_legacy=False)
    chosen = [c.strip() for c in channels.split(",") if c.strip() in {"email", "sms"}]
    if not chosen:
        raise typer.BadParameter("channels must include email and/or sms")
    result = asyncio.run(write_report(settings, out or settings.resolved_report_dir(), chosen))
    console.print(
        f"Wrote {result.directory}: {result.issues} issues, {result.set_password_users} accounts"
        f" needing a password ({result.batches} request batches)."
    )


if __name__ == "__main__":  # pragma: no cover
    app()
