"""Import every ``app.modules.<name>.models`` so ``Base.metadata`` knows all tables.

Alembic's ``env.py`` and the test suite call :func:`load_all_models` before touching the
metadata. Module authors never need to register their models anywhere else.
"""

from __future__ import annotations

import importlib
import pkgutil
from functools import lru_cache

import app.modules as modules_pkg
from app.core.db import Base


def iter_module_names() -> list[str]:
    """Names of all packages directly under ``app.modules`` (sorted for determinism)."""
    return sorted(info.name for info in pkgutil.iter_modules(modules_pkg.__path__) if info.ispkg)


@lru_cache
def load_all_models() -> type[Base]:
    for name in iter_module_names():
        dotted = f"{modules_pkg.__name__}.{name}.models"
        try:
            importlib.import_module(dotted)
        except ModuleNotFoundError as exc:
            if exc.name != dotted:
                raise
    return Base
