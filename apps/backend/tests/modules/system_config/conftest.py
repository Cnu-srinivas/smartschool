"""Fixtures for system_config tests."""

from __future__ import annotations

import base64
from types import SimpleNamespace

import pytest
from pydantic import SecretStr

from app.core.config import Settings, get_settings
from app.modules.system_config import messaging, secret_box

API = "/api/v1"


class FakeInvalidToken(Exception):
    pass


class FakeFernet:
    """Reversible stand-in for cryptography's Fernet (the package is optional)."""

    def __init__(self, key: bytes) -> None:
        self.key = key

    def encrypt(self, data: bytes) -> bytes:
        return b"fake:" + base64.urlsafe_b64encode(self.key[:4] + data)

    def decrypt(self, token: bytes) -> bytes:
        if not token.startswith(b"fake:"):
            raise FakeInvalidToken
        raw = base64.urlsafe_b64decode(token[5:])
        if raw[:4] != self.key[:4]:
            raise FakeInvalidToken
        return raw[4:]


@pytest.fixture
def fake_fernet(monkeypatch: pytest.MonkeyPatch) -> None:
    """Pretend ``cryptography`` is installed so secrets can be stored."""
    module = SimpleNamespace(Fernet=FakeFernet, InvalidToken=FakeInvalidToken)
    monkeypatch.setattr(secret_box, "_fernet_module", lambda: module)


@pytest.fixture(autouse=True)
def clean_env_secrets(monkeypatch: pytest.MonkeyPatch) -> Settings:
    """Deterministic env fallback: no SMTP password / Twilio token in the environment."""
    settings = get_settings().model_copy(
        update={"smtp_password": SecretStr(""), "twilio_auth_token": SecretStr("")}
    )
    monkeypatch.setattr(messaging, "get_settings", lambda: settings)
    return settings
