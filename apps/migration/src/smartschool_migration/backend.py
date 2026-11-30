"""Access to the rewrite's backend package (``apps/backend/app``).

The backend is a uv *virtual* project, so it is not installed as a distribution: its
dependencies are (through the path dependency in ``pyproject.toml``), and this module puts
``apps/backend`` on ``sys.path``. Everything that defines the target schema or its rules
(models, password hashing, permission catalog, seeders) is imported from there, never copied.

``SMARTSCHOOL_BACKEND_DIR`` overrides the location (e.g. when the tool is run from a copy).
"""

from __future__ import annotations

import os
import sys
from functools import cache
from pathlib import Path

_DEFAULT_BACKEND_DIR = Path(__file__).resolve().parents[3] / "backend"


def backend_dir() -> Path:
    return Path(os.environ.get("SMARTSCHOOL_BACKEND_DIR", _DEFAULT_BACKEND_DIR)).resolve()


def ensure_backend_on_path() -> Path:
    path = backend_dir()
    if not (path / "app" / "core" / "db.py").is_file():
        raise RuntimeError(
            f"Backend package not found at {path}. Set SMARTSCHOOL_BACKEND_DIR to apps/backend."
        )
    if str(path) not in sys.path:
        sys.path.insert(0, str(path))
    return path


ensure_backend_on_path()


@cache
def load_models() -> type:
    """Import every backend ``models.py`` (so relationships resolve) and return ``Base``."""
    from app.core.db_registry import load_all_models

    return load_all_models()


def legacy_bcrypt_supported() -> bool:
    """True when the backend's password hasher can verify PHP ``password_hash`` (bcrypt) hashes.

    The backend verifies with ``verify_and_update`` at login, so once a bcrypt hasher is
    configured there a migrated bcrypt hash keeps working and is re-hashed to Argon2 on the
    first successful login. Without it, copying the hash would only lock the account out.
    """
    from app.core.security import _password_hasher

    sample = "$2y$10$" + "a" * 22 + "b" * 31
    return any(h.identify(sample) for h in _password_hasher().hashers)


def unusable_password_hash() -> str:
    """An Argon2 hash of a random secret nobody knows: login is impossible until reset."""
    import secrets

    from app.core.security import hash_password

    return hash_password(secrets.token_urlsafe(32))
