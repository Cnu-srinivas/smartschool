"""``migrate report``: skipped/invalid rows and the set-password list, as Markdown + CSV.

Files (in the report directory; it holds personal identifiers, keep it out of git):

- ``issues.csv`` / ``issues.md``: every stored issue (step, entity, legacy table/id, severity,
  code, message) and a summary. Messages never contain row contents or passwords.
- ``set_password_users.csv``: migrated accounts that must set a password (``user_id``,
  ``username``, ``user_type``, whether an email/phone is on file). No passwords, no hashes.
- ``set_password_batches/batch_NNN.json``: request bodies for
  ``POST /api/v1/communications/login-credentials`` (max 500 users each).
"""

from __future__ import annotations

import csv
import json
from collections import Counter
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from smartschool_migration.config import MigrationSettings
from smartschool_migration.target import make_engine

BATCH = 500


@dataclass
class ReportResult:
    directory: Path
    issues: int
    set_password_users: int
    batches: int


async def write_report(
    settings: MigrationSettings, directory: Path, channels: list[str]
) -> ReportResult:
    engine = make_engine(settings.target_database_url.get_secret_value())
    try:
        async with AsyncSession(engine) as session:
            issues = (
                await session.execute(
                    text(
                        "SELECT step, entity, legacy_table, legacy_id, severity, code, message"
                        " FROM legacy_migration_issues ORDER BY step, severity, entity, id"
                    )
                )
            ).all()
            run = (
                await session.execute(
                    text(
                        "SELECT id, started_at, finished_at, status, options"
                        " FROM legacy_migration_runs ORDER BY id DESC LIMIT 1"
                    )
                )
            ).first()
            users = (
                await session.execute(
                    text(
                        "SELECT u.id, u.username, u.user_type,"
                        " (COALESCE(u.email, st.email, s.email, g.guardian_email) IS NOT NULL),"
                        " (COALESCE(st.phone, s.mobile_no, g.guardian_phone, g.father_phone,"
                        "  g.mother_phone) IS NOT NULL)"
                        " FROM users u"
                        " JOIN legacy_id_map m ON m.new_id = u.id"
                        "  AND m.entity IN ('user', 'user_staff')"
                        " LEFT JOIN staff st ON st.id = u.staff_id"
                        " LEFT JOIN students s ON s.id = u.student_id"
                        " LEFT JOIN guardians g ON g.id = u.guardian_id"
                        " WHERE u.must_change_password AND u.is_active AND u.deleted_at IS NULL"
                        " ORDER BY u.user_type, u.id"
                    )
                )
            ).all()
    finally:
        await engine.dispose()

    return _write_files(directory, issues, run, users, channels)


def _write_files(
    directory: Path, issues: list[Any], run: Any, users: list[Any], channels: list[str]
) -> ReportResult:
    directory.mkdir(parents=True, exist_ok=True)
    with (directory / "issues.csv").open("w", newline="", encoding="utf-8") as fh:
        writer = csv.writer(fh)
        writer.writerow(
            ["step", "entity", "legacy_table", "legacy_id", "severity", "code", "message"]
        )
        writer.writerows([tuple(r) for r in issues])

    summary = Counter((r[0], r[1], r[4], r[5]) for r in issues)
    lines = ["# Legacy migration report", ""]
    if run:
        lines += [
            f"Last run #{run[0]}: status **{run[3]}**, started {run[1]:%Y-%m-%d %H:%M} UTC,"
            f" options `{json.dumps(run[4], default=str)}`.",
            "",
        ]
    lines += [
        "Severity: **error** = row not migrated, **warning** = migrated with a change,"
        " **info** = nothing to do or not in scope.",
        "",
        "| Step | Entity | Severity | Code | Rows |",
        "|---|---|---|---|---|",
    ]
    lines += [f"| {s} | {e} | {sev} | {c} | {n} |" for (s, e, sev, c), n in sorted(summary.items())]
    lines += ["", f"Details: `issues.csv` ({len(issues)} rows).", ""]
    lines += [
        "## Accounts that need a set-password link",
        "",
        f"{len(users)} migrated accounts have no usable password (see `set_password_users.csv`).",
        "Send each a username + single-use set-password link (72 h) with the backend's",
        "login-credentials endpoint, one request per file in `set_password_batches/`:",
        "",
        "```bash",
        "for f in set_password_batches/*.json; do",
        '  curl -fsS -X POST "$API/api/v1/communications/login-credentials" \\',
        '    -H "Authorization: Bearer $TOKEN" -H "Content-Type: application/json" \\',
        '    --data @"$f"',
        "done",
        "```",
        "",
        "`$TOKEN` must belong to a staff user with `login_credentials_send:add`",
        "(a super admin for super-admin accounts).",
        "Accounts without email/phone cannot receive a link: reset them from the admin UI.",
    ]
    (directory / "issues.md").write_text("\n".join(lines) + "\n", encoding="utf-8")

    with (directory / "set_password_users.csv").open("w", newline="", encoding="utf-8") as fh:
        writer = csv.writer(fh)
        writer.writerow(["user_id", "username", "user_type", "has_email", "has_phone"])
        writer.writerows([(u[0], u[1], u[2], bool(u[3]), bool(u[4])) for u in users])

    batch_dir = directory / "set_password_batches"
    batch_dir.mkdir(exist_ok=True)
    for old in batch_dir.glob("batch_*.json"):
        old.unlink()
    reachable = [u[0] for u in users if u[3] or u[4]]
    batches = 0
    for start in range(0, len(reachable), BATCH):
        batches += 1
        body = {"user_ids": reachable[start : start + BATCH], "channels": channels}
        (batch_dir / f"batch_{batches:03d}.json").write_text(json.dumps(body), encoding="utf-8")
    return ReportResult(directory, len(issues), len(users), batches)
