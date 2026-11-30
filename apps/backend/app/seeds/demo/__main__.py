"""``uv run python -m app.seeds.demo [--reset --yes] [--today YYYY-MM-DD] [--core-only]``."""

from __future__ import annotations

import argparse
import asyncio
import os
import sys
from datetime import date

# Never deliver real email/SMS from the demo seeder: set before any app module reads settings.
os.environ.update(
    {"EMAIL_BACKEND": "console", "SMS_PROVIDER": "console", "TASK_QUEUE_BACKEND": "inline"}
)


def _parse(argv: list[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="python -m app.seeds.demo",
        description="Fill the dev database with the Green Valley Public School demo data.",
    )
    parser.add_argument(
        "--reset", action="store_true", help="wipe the WHOLE database first (needs --yes)"
    )
    parser.add_argument("--yes", action="store_true", help="confirm --reset")
    parser.add_argument(
        "--today",
        type=date.fromisoformat,
        default=None,
        help="date the demo is relative to (default: today; must not be in the future)",
    )
    parser.add_argument("--core-only", action="store_true", help="skip the extended seeders")
    parser.add_argument("--no-docs", action="store_true", help="do not rewrite DEMO_DATA.md")
    return parser.parse_args(argv)


async def _main(args: argparse.Namespace) -> int:
    from app.core.config import get_settings
    from app.core.db import get_engine
    from app.core.logging import configure_logging
    from app.seeds.demo import DemoRefused, SeederFailed, run_demo

    configure_logging(get_settings())
    try:
        await run_demo(
            reset=args.reset,
            yes=args.yes,
            today=args.today,
            include_extended=not args.core_only,
            write_docs=not args.no_docs,
        )
    except DemoRefused as exc:
        print(f"error: {exc}", file=sys.stderr)  # noqa: T201
        return 2
    except SeederFailed as exc:
        print(f"error: {exc}", file=sys.stderr)  # noqa: T201
        print(  # noqa: T201
            "The database is partially seeded; fix the seeder and re-run with --reset --yes.",
            file=sys.stderr,
        )
        return 1
    finally:
        await get_engine().dispose()
    return 0


def main(argv: list[str] | None = None) -> int:
    args = _parse(argv)
    if args.today is not None and args.today > date.today():
        print(  # noqa: T201
            "error: --today must not be in the future (services refuse future dates)",
            file=sys.stderr,
        )
        return 2
    return asyncio.run(_main(args))


if __name__ == "__main__":
    sys.exit(main())
