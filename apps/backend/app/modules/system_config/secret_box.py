"""Encryption at rest for settings secrets (SMTP password, SMS provider tokens).

Secrets are encrypted with Fernet (AES-128-CBC + HMAC-SHA256) using a key derived from
``SECRET_KEY`` (HMAC-SHA256 with a fixed context label). Fernet comes from the optional
``cryptography`` package. **When it is not installed, secrets are environment-only**:
:func:`secret_storage_available` returns ``False``, the API refuses to store a secret
(``secret_storage_unavailable``) and senders use ``SMTP_PASSWORD`` / ``TWILIO_AUTH_TOKEN``.

Rotating ``SECRET_KEY`` makes stored secrets unreadable: they then count as "not set" (a
warning is logged) and must be entered again.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import importlib
from types import ModuleType
from typing import Any, Literal

import structlog

from app.core.config import get_settings
from app.core.errors import ValidationFailed

logger = structlog.get_logger(__name__)

_KEY_CONTEXT = b"smartschool/system-config/secrets/v1"


def _fernet_module() -> ModuleType | None:
    try:
        return importlib.import_module("cryptography.fernet")
    except ImportError:
        return None


def secret_storage_available() -> bool:
    return _fernet_module() is not None


def secret_storage_mode() -> Literal["database", "environment"]:
    """``"database"`` (encrypted at rest) or ``"environment"`` (env-only secrets)."""
    return "database" if secret_storage_available() else "environment"


def _fernet() -> Any:
    module = _fernet_module()
    if module is None:
        raise ValidationFailed(
            "This server cannot store secrets: set them in the environment instead",
            code="secret_storage_unavailable",
        )
    digest = hmac.new(get_settings().signing_secret, _KEY_CONTEXT, hashlib.sha256).digest()
    return module.Fernet(base64.urlsafe_b64encode(digest))


def encrypt_secret(value: str) -> str:
    token: bytes = _fernet().encrypt(value.encode("utf-8"))
    return token.decode("ascii")


def decrypt_secret(token: str | None) -> str | None:
    """The plain secret, or ``None`` when unset/undecryptable (never raises)."""
    if not token:
        return None
    module = _fernet_module()
    if module is None:
        logger.warning("settings_secret_unreadable", reason="cryptography_not_installed")
        return None
    try:
        plain: bytes = _fernet().decrypt(token.encode("ascii"))
    except Exception:  # InvalidToken (e.g. SECRET_KEY rotated) or a corrupt value
        logger.warning("settings_secret_unreadable", reason="invalid_token")
        return None
    return plain.decode("utf-8")
