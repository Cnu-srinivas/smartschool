"""Discovery of background jobs contributed by modules.

A module that needs background or scheduled work adds ``app/modules/<module>/jobs.py``::

    from arq import cron

    async def send_fee_reminders(ctx: dict) -> None:
        ...

    FUNCTIONS = [send_fee_reminders]              # enqueueable by name
    CRON_JOBS = [cron(send_fee_reminders, hour={7}, minute={0})]   # scheduled (replaces cron)

The worker picks both lists up automatically; nothing else needs registering. Job functions
take ``ctx`` first and keyword arguments after, must be idempotent (ARQ may retry), and open
their own DB session with ``get_sessionmaker()``.
"""

from __future__ import annotations

import importlib
from collections.abc import Callable
from typing import Any

from app.core.db_registry import iter_module_names
from app.workers.jobs import CORE_FUNCTIONS

JobFunction = Callable[..., Any]


def _module_jobs() -> list[Any]:
    found = []
    for name in iter_module_names():
        dotted = f"app.modules.{name}.jobs"
        try:
            found.append(importlib.import_module(dotted))
        except ModuleNotFoundError as exc:
            if exc.name != dotted:
                raise
    return found


def collect_functions() -> list[JobFunction]:
    functions: list[JobFunction] = list(CORE_FUNCTIONS)
    for module in _module_jobs():
        functions.extend(getattr(module, "FUNCTIONS", []))
    return functions


def collect_cron_jobs() -> list[Any]:
    jobs: list[Any] = []
    for module in _module_jobs():
        jobs.extend(getattr(module, "CRON_JOBS", []))
    return jobs


def function_map() -> dict[str, JobFunction]:
    return {fn.__name__: fn for fn in collect_functions()}
