"""Email / SMS settings endpoints, secret handling, test sends and the sender factories."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

import httpx
import pytest
from httpx import AsyncClient
from pydantic import SecretStr
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.integrations import email as email_integration
from app.integrations import sms as sms_integration
from app.integrations.email import ConfiguredEmailSender, EmailMessage, SmtpConfig
from app.integrations.email import base as email_base
from app.integrations.sms import ConfiguredSmsSender, ConsoleSmsSender, SmsMessage
from app.modules.system_config import hooks, messaging
from app.modules.system_config.schemas import EmailTestRequest, SmsTestRequest
from tests.factories import Factory
from tests.modules.system_config.conftest import API

EMAIL = {
    "enabled": True,
    "host": "smtp.example.com",
    "port": 587,
    "security": "starttls",
    "username": "mailer@example.com",
    "from_name": "Green Valley School",
    "from_address": "office@example.com",
    "reply_to": "reply@example.com",
    "timeout_seconds": 20,
}
TWILIO = {"account_sid": "AC123", "from_number": "+15550000000"}


@pytest.fixture
def smtp_calls(monkeypatch: pytest.MonkeyPatch) -> list[dict[str, Any]]:
    calls: list[dict[str, Any]] = []

    async def fake_send(message: Any, **kwargs: Any) -> None:
        calls.append({"message": message, **kwargs})

    monkeypatch.setattr(email_base.aiosmtplib, "send", fake_send)
    return calls


@pytest.fixture
def restore_loaders() -> Any:
    yield
    hooks.register()


# --- Email: endpoints ---------------------------------------------------------------------------


async def test_email_settings_defaults_come_from_env(
    client: AsyncClient, superadmin_headers: dict[str, str]
) -> None:
    response = await client.get(f"{API}/email-settings", headers=superadmin_headers)
    assert response.status_code == 200
    body = response.json()
    assert body["enabled"] is False
    assert body["password_set"] is False
    assert body["password_source"] is None
    assert body["secret_storage"] == "environment"
    assert body["effective_source"] == "console"  # EMAIL_BACKEND=console in tests
    assert body["env"]["backend"] == "console"
    assert "password" not in body


async def test_email_settings_permissions(
    client: AsyncClient, headers_for: Callable[..., Any]
) -> None:
    nobody = await headers_for()
    assert (await client.get(f"{API}/email-settings", headers=nobody)).status_code == 403
    viewer = await headers_for("email_setting:view")
    assert (await client.get(f"{API}/email-settings", headers=viewer)).status_code == 200
    response = await client.put(f"{API}/email-settings", headers=viewer, json=EMAIL)
    assert response.status_code == 403
    assert response.json()["error"]["code"] == "permission_denied"
    test = await client.post(f"{API}/email-settings/test", headers=viewer, json={"to": "a@b.co"})
    assert test.status_code == 403


async def test_save_email_settings_is_audited(
    client: AsyncClient, headers_for: Callable[..., Any], superadmin_headers: dict[str, str]
) -> None:
    editor = await headers_for("email_setting:view", "email_setting:edit")
    response = await client.put(f"{API}/email-settings", headers=editor, json=EMAIL)
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["host"] == "smtp.example.com"
    assert body["security"] == "starttls"
    assert body["enabled"] is True
    assert body["effective_source"] == "console"  # console backend still wins in tests
    again = await client.get(f"{API}/email-settings", headers=editor)
    assert again.json()["from_name"] == "Green Valley School"
    logs = await client.get(
        f"{API}/audit-logs", headers=superadmin_headers, params={"entity_type": "email_settings"}
    )
    assert logs.json()["total"] >= 1


@pytest.mark.parametrize(
    ("patch", "field"),
    [({"port": 0}, "port"), ({"host": "bad host!"}, "host"), ({"from_address": "nope"}, "from")],
)
async def test_email_settings_validation(
    client: AsyncClient, superadmin_headers: dict[str, str], patch: dict[str, Any], field: str
) -> None:
    response = await client.put(
        f"{API}/email-settings", headers=superadmin_headers, json={**EMAIL, **patch}
    )
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "validation_error"


async def test_password_needs_secret_storage(
    client: AsyncClient, superadmin_headers: dict[str, str]
) -> None:
    response = await client.put(
        f"{API}/email-settings", headers=superadmin_headers, json={**EMAIL, "password": "s3cret"}
    )
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "secret_storage_unavailable"


async def test_password_is_write_only(
    client: AsyncClient, superadmin_headers: dict[str, str], fake_fernet: None, db: AsyncSession
) -> None:
    response = await client.put(
        f"{API}/email-settings",
        headers=superadmin_headers,
        json={**EMAIL, "password": "Sup3r-Secret-Value"},
    )
    assert response.status_code == 200, response.text
    assert "Sup3r-Secret-Value" not in response.text
    body = response.json()
    assert body["password_set"] is True
    assert body["password_source"] == "database"
    assert body["secret_storage"] == "database"
    # Stored encrypted, decrypted only for sending.
    config = await messaging.saved_email_config(db)
    assert config is not None
    assert config.password == "Sup3r-Secret-Value"
    # Omitting the password keeps it; "" removes it.
    kept = await client.put(f"{API}/email-settings", headers=superadmin_headers, json=EMAIL)
    assert kept.json()["password_set"] is True
    removed = await client.put(
        f"{API}/email-settings", headers=superadmin_headers, json={**EMAIL, "password": ""}
    )
    assert removed.json()["password_set"] is False
    logs = await client.get(
        f"{API}/audit-logs", headers=superadmin_headers, params={"entity_type": "email_settings"}
    )
    assert "Sup3r-Secret-Value" not in logs.text


async def test_test_email_uses_console_backend_in_tests(
    client: AsyncClient, superadmin_headers: dict[str, str], email_outbox: list[EmailMessage]
) -> None:
    response = await client.post(
        f"{API}/email-settings/test", headers=superadmin_headers, json={"to": "admin@example.com"}
    )
    assert response.status_code == 200
    assert response.json()["via"] == "console"
    assert [m.to for m in email_outbox] == [["admin@example.com"]]


async def test_test_email_validation(
    client: AsyncClient, superadmin_headers: dict[str, str]
) -> None:
    response = await client.post(
        f"{API}/email-settings/test", headers=superadmin_headers, json={"to": "not-an-email"}
    )
    assert response.status_code == 422


# --- Email: delivery through the saved account ----------------------------------------------------


async def test_test_email_uses_saved_account(
    db: AsyncSession,
    factory: Factory,
    clean_env_secrets: Settings,
    smtp_calls: list[dict[str, Any]],
    client: AsyncClient,
    superadmin_headers: dict[str, str],
) -> None:
    await client.put(f"{API}/email-settings", headers=superadmin_headers, json=EMAIL)
    smtp_settings = clean_env_secrets.model_copy(
        update={"email_backend": "smtp", "smtp_password": SecretStr("env-pass")}
    )
    actor = await _actor(factory)
    result = await messaging.send_test_email(
        db, actor, EmailTestRequest(to="x@example.com"), settings=smtp_settings
    )
    assert result.via == "database"
    call = smtp_calls[0]
    assert call["hostname"] == "smtp.example.com"
    assert call["start_tls"] is True
    assert call["use_tls"] is False
    assert call["password"] == "env-pass"  # no stored password: env fallback
    assert call["message"]["From"] == "Green Valley School <office@example.com>"
    assert call["message"]["Reply-To"] == "reply@example.com"


async def test_test_email_reports_provider_errors(
    db: AsyncSession,
    factory: Factory,
    clean_env_secrets: Settings,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async def boom(message: Any, **kwargs: Any) -> None:
        raise ConnectionRefusedError("Connection refused")

    monkeypatch.setattr(email_base.aiosmtplib, "send", boom)
    smtp_settings = clean_env_secrets.model_copy(update={"email_backend": "smtp"})
    from app.core.errors import BadRequest

    with pytest.raises(BadRequest) as exc:
        await messaging.send_test_email(
            db, await _actor(factory), EmailTestRequest(to="x@example.com"), settings=smtp_settings
        )
    assert exc.value.code == "email_test_failed"
    assert "Connection refused" in exc.value.message


async def test_configured_sender_prefers_saved_account(
    smtp_calls: list[dict[str, Any]], clean_env_secrets: Settings, restore_loaders: None
) -> None:
    saved = SmtpConfig(host="saved.example.com", port=465, use_tls=True, from_address="a@b.co")

    async def loader() -> SmtpConfig | None:
        return saved

    sender = ConfiguredEmailSender(clean_env_secrets)
    email_integration.set_email_config_loader(loader)
    await sender.send(EmailMessage(to=["t@example.com"], subject="s", text_body="b"))
    assert smtp_calls[-1]["hostname"] == "saved.example.com"

    async def nothing() -> SmtpConfig | None:
        return None

    email_integration.set_email_config_loader(nothing)
    await sender.send(EmailMessage(to=["t@example.com"], subject="s", text_body="b"))
    assert smtp_calls[-1]["hostname"] == clean_env_secrets.smtp_host

    async def broken() -> SmtpConfig | None:
        raise RuntimeError("db down")

    email_integration.set_email_config_loader(broken)
    await sender.send(EmailMessage(to=["t@example.com"], subject="s", text_body="b"))
    assert smtp_calls[-1]["hostname"] == clean_env_secrets.smtp_host  # falls back to env


async def test_saved_email_config_only_when_enabled(
    db: AsyncSession, client: AsyncClient, superadmin_headers: dict[str, str]
) -> None:
    assert await messaging.saved_email_config(db) is None
    await client.put(
        f"{API}/email-settings", headers=superadmin_headers, json={**EMAIL, "enabled": False}
    )
    assert await messaging.saved_email_config(db) is None
    await client.put(f"{API}/email-settings", headers=superadmin_headers, json=EMAIL)
    config = await messaging.saved_email_config(db)
    assert config is not None
    assert config.host == "smtp.example.com"


# --- SMS ----------------------------------------------------------------------------------------


async def test_sms_settings_lists_providers(
    client: AsyncClient, superadmin_headers: dict[str, str]
) -> None:
    response = await client.get(f"{API}/sms-settings", headers=superadmin_headers)
    assert response.status_code == 200
    body = response.json()
    assert {p["key"] for p in body["providers"]} >= {"twilio", "console"}
    twilio = next(p for p in body["providers"] if p["key"] == "twilio")
    token = next(f for f in twilio["fields"] if f["name"] == "auth_token")
    assert token["secret"] is True
    assert token["env_var"] == "TWILIO_AUTH_TOKEN"
    assert body["secrets"]["twilio"]["auth_token"] == {"is_set": False, "source": None}
    assert body["enabled"] is False
    assert body["env_provider"] == "console"


async def test_sms_settings_permissions(
    client: AsyncClient, headers_for: Callable[..., Any]
) -> None:
    nobody = await headers_for()
    assert (await client.get(f"{API}/sms-settings", headers=nobody)).status_code == 403
    viewer = await headers_for("sms_setting:view")
    body = {"enabled": False, "provider": "console", "values": {}}
    assert (await client.put(f"{API}/sms-settings", headers=viewer, json=body)).status_code == 403
    test = await client.post(f"{API}/sms-settings/test", headers=viewer, json={"to": "+15551234"})
    assert test.status_code == 403


async def test_sms_settings_validation(
    client: AsyncClient, superadmin_headers: dict[str, str]
) -> None:
    unknown_provider = await client.put(
        f"{API}/sms-settings",
        headers=superadmin_headers,
        json={"enabled": True, "provider": "pigeon", "values": {}},
    )
    assert unknown_provider.status_code == 422
    unknown_field = await client.put(
        f"{API}/sms-settings",
        headers=superadmin_headers,
        json={"enabled": False, "provider": "twilio", "values": {"api_key": "x"}},
    )
    assert unknown_field.status_code == 422
    # Enabled Twilio without a token (none stored, none in env).
    incomplete = await client.put(
        f"{API}/sms-settings",
        headers=superadmin_headers,
        json={"enabled": True, "provider": "twilio", "values": TWILIO},
    )
    assert incomplete.status_code == 422
    assert incomplete.json()["error"]["code"] == "sms_settings_incomplete"
    assert incomplete.json()["error"]["details"]["missing"] == ["auth_token"]
    secret = await client.put(
        f"{API}/sms-settings",
        headers=superadmin_headers,
        json={"enabled": True, "provider": "twilio", "values": {**TWILIO, "auth_token": "t"}},
    )
    assert secret.json()["error"]["code"] == "secret_storage_unavailable"


async def test_sms_settings_save_keeps_secrets_write_only(
    client: AsyncClient, superadmin_headers: dict[str, str], fake_fernet: None, db: AsyncSession
) -> None:
    response = await client.put(
        f"{API}/sms-settings",
        headers=superadmin_headers,
        json={
            "enabled": True,
            "provider": "twilio",
            "values": {**TWILIO, "auth_token": "Twilio-Token-XYZ"},
        },
    )
    assert response.status_code == 200, response.text
    assert "Twilio-Token-XYZ" not in response.text
    body = response.json()
    assert body["options"]["twilio"] == TWILIO
    assert body["secrets"]["twilio"]["auth_token"] == {"is_set": True, "source": "database"}
    assert body["effective_source"] == "database"
    config = await messaging.saved_sms_config(db)
    assert config is not None
    assert config.provider == "twilio"
    assert config.values["auth_token"] == "Twilio-Token-XYZ"
    # Switching provider keeps the Twilio values for later.
    switched = await client.put(
        f"{API}/sms-settings",
        headers=superadmin_headers,
        json={"enabled": True, "provider": "console", "values": {}},
    )
    assert switched.json()["options"]["twilio"] == TWILIO
    logs = await client.get(
        f"{API}/audit-logs", headers=superadmin_headers, params={"entity_type": "sms_settings"}
    )
    assert logs.json()["total"] >= 2
    assert "Twilio-Token-XYZ" not in logs.text


async def test_test_sms_uses_env_provider_in_tests(
    client: AsyncClient, superadmin_headers: dict[str, str], sms_outbox: list[SmsMessage]
) -> None:
    response = await client.post(
        f"{API}/sms-settings/test",
        headers=superadmin_headers,
        json={"to": "+1 (555) 123-4567", "message": "Hello"},
    )
    assert response.status_code == 200, response.text
    assert response.json()["provider"] == "console"
    assert [(m.to, m.body) for m in sms_outbox] == [("+15551234567", "Hello")]
    bad = await client.post(
        f"{API}/sms-settings/test", headers=superadmin_headers, json={"to": "call me"}
    )
    assert bad.status_code == 422


async def test_test_sms_through_saved_twilio(
    db: AsyncSession,
    factory: Factory,
    client: AsyncClient,
    superadmin_headers: dict[str, str],
    fake_fernet: None,
    clean_env_secrets: Settings,
) -> None:
    await client.put(
        f"{API}/sms-settings",
        headers=superadmin_headers,
        json={"enabled": True, "provider": "twilio", "values": {**TWILIO, "auth_token": "tok"}},
    )
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(201, json={"sid": "SM42"})

    live = clean_env_secrets.model_copy(update={"app_env": "development"})
    result = await messaging.send_test_sms(
        db,
        await _actor(factory),
        SmsTestRequest(to="+15551230000"),
        settings=live,
        client=httpx.AsyncClient(transport=httpx.MockTransport(handler)),
    )
    assert result.via == "database"
    assert result.provider == "twilio"
    assert "SM42" in result.detail
    assert seen[0].url.path == "/2010-04-01/Accounts/AC123/Messages.json"

    failing = httpx.AsyncClient(transport=httpx.MockTransport(lambda r: httpx.Response(401)))
    from app.core.errors import BadRequest

    with pytest.raises(BadRequest) as exc:
        await messaging.send_test_sms(
            db, await _actor(factory), SmsTestRequest(to="+15551230000"), settings=live,
            client=failing,
        )  # fmt: skip
    assert exc.value.code == "sms_test_failed"


async def test_configured_sms_sender(restore_loaders: None) -> None:
    fallback = ConsoleSmsSender()
    sender = ConfiguredSmsSender(fallback)

    async def none() -> sms_integration.SmsProviderConfig | None:
        return None

    sms_integration.set_sms_config_loader(none)
    await sender.send(SmsMessage(to="+1555", body="env"))
    assert [m.body for m in fallback.outbox] == ["env"]

    async def console() -> sms_integration.SmsProviderConfig | None:
        return sms_integration.SmsProviderConfig(provider="console", values={})

    sms_integration.set_sms_config_loader(console)
    await sender.send(SmsMessage(to="+1555", body="saved"))
    assert fallback.outbox[-1].body == "env"  # went to the saved provider, not the fallback


async def _actor(factory: Factory) -> Any:
    from app.core.deps import CurrentUser

    user = await factory.user(superadmin=True)
    return CurrentUser(user, frozenset())
