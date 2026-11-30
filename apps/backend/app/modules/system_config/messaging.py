"""Email and SMS delivery settings (System Settings -> Email Setting / SMS Setting).

- One saved SMTP account and one saved SMS provider (singleton rows). When saved *and
  enabled* they take precedence over the environment for all mail/SMS the app sends; see
  ``app.integrations.email.base`` / ``app.integrations.sms.base`` for the precedence rules.
- Secrets are write-only: the API reports "set / not set" and where the value comes from,
  never the value. They are stored encrypted (``secret_box``) or, when the server cannot
  encrypt, taken from the environment only.
- "Send test" uses exactly the account real messages would use now, and reports the
  provider's error to the admin.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any, Literal

import httpx
import structlog
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import audit
from app.core.config import Settings, get_settings
from app.core.db import get_sessionmaker
from app.core.deps import CurrentUser
from app.core.errors import BadRequest, ValidationFailed
from app.integrations.email import (
    EmailMessage,
    SmtpConfig,
    SmtpEmailSender,
    get_email_sender,
    invalidate_email_config,
)
from app.integrations.sms import (
    SmsMessage,
    SmsProvider,
    SmsProviderConfig,
    SmsSender,
    build_sms_sender,
    env_sms_sender,
    get_sms_provider,
    invalidate_sms_config,
    sms_providers,
)
from app.modules.system_config import repository as repo
from app.modules.system_config.models import SmtpSecurity, SystemConfigEmail, SystemConfigSms
from app.modules.system_config.schemas import (
    EmailEnvSummary,
    EmailSettingsRead,
    EmailSettingsUpdate,
    EmailTestRequest,
    MessagingTestResult,
    SmsProviderFieldRead,
    SmsProviderRead,
    SmsSecretState,
    SmsSettingsRead,
    SmsSettingsUpdate,
    SmsTestRequest,
)
from app.modules.system_config.secret_box import (
    decrypt_secret,
    encrypt_secret,
    secret_storage_mode,
)

logger = structlog.get_logger(__name__)

Source = Literal["database", "environment", "console"]
EMAIL_FIELDS = (
    "enabled", "host", "port", "security", "username", "from_name", "from_address",
    "reply_to", "timeout_seconds",
)  # fmt: skip


def _error_text(exc: Exception) -> str:
    return (str(exc) or type(exc).__name__)[:300]


# --- Email -------------------------------------------------------------------------------------


def smtp_config_from_row(row: SystemConfigEmail, settings: Settings) -> SmtpConfig:
    """The saved account; the password falls back to ``SMTP_PASSWORD`` when none is stored."""
    password = decrypt_secret(row.password_encrypted)
    if password is None:
        password = settings.smtp_password.get_secret_value()
    return SmtpConfig(
        host=row.host,
        port=row.port,
        username=row.username,
        password=password,
        use_tls=row.security is SmtpSecurity.SSL,
        start_tls=row.security is SmtpSecurity.STARTTLS,
        timeout_seconds=row.timeout_seconds,
        from_name=row.from_name,
        from_address=row.from_address,
        reply_to=row.reply_to,
    )


async def saved_email_config(db: AsyncSession) -> SmtpConfig | None:
    row = await repo.get_email(db)
    if row is None or not row.enabled:
        return None
    return smtp_config_from_row(row, get_settings())


async def load_saved_email_config() -> SmtpConfig | None:
    """Loader registered with ``app.integrations.email`` (own short session)."""
    async with get_sessionmaker()() as session:
        return await saved_email_config(session)


def _email_source(row: SystemConfigEmail | None, settings: Settings) -> Source:
    if settings.email_backend == "console":
        return "console"
    return "database" if row is not None and row.enabled else "environment"


def _email_read(row: SystemConfigEmail | None, settings: Settings) -> EmailSettingsRead:
    env_password = bool(settings.smtp_password.get_secret_value())
    env = EmailEnvSummary(
        backend=settings.email_backend,
        host=settings.smtp_host,
        port=settings.smtp_port,
        from_address=settings.email_from_address,
        password_set=env_password,
    )
    stored = decrypt_secret(row.password_encrypted) if row else None
    password_source: Literal["database", "environment"] | None = (
        "database" if stored else "environment" if env_password else None
    )
    if row is None:
        security = (
            SmtpSecurity.SSL
            if settings.smtp_use_tls
            else SmtpSecurity.STARTTLS
            if settings.smtp_start_tls
            else SmtpSecurity.NONE
        )
        return EmailSettingsRead(
            enabled=False,
            host=settings.smtp_host,
            port=settings.smtp_port,
            security=security,
            username=settings.smtp_username,
            from_name=settings.email_from_name,
            from_address=settings.email_from_address,
            reply_to=None,
            timeout_seconds=min(max(settings.smtp_timeout_seconds, 5), 120),
            password_set=password_source is not None,
            password_source=password_source,
            secret_storage=secret_storage_mode(),
            effective_source=_email_source(None, settings),
            env=env,
            updated_at=None,
        )
    return EmailSettingsRead(
        **{f: getattr(row, f) for f in EMAIL_FIELDS},
        password_set=password_source is not None,
        password_source=password_source,
        secret_storage=secret_storage_mode(),
        effective_source=_email_source(row, settings),
        env=env,
        updated_at=row.updated_at,
    )


async def read_email_settings(db: AsyncSession) -> EmailSettingsRead:
    return _email_read(await repo.get_email(db), get_settings())


async def update_email_settings(
    db: AsyncSession, actor: CurrentUser, data: EmailSettingsUpdate
) -> EmailSettingsRead:
    row = await repo.get_email(db, for_update=True)
    created = row is None
    if row is None:
        row = SystemConfigEmail(
            host=data.host, port=data.port, from_name=data.from_name, from_address=""
        )
        db.add(row)
    before = audit.snapshot(row, EMAIL_FIELDS) if not created else {}
    values = data.model_dump(exclude={"password"})
    values["from_address"] = str(data.from_address)
    values["reply_to"] = str(data.reply_to) if data.reply_to else None
    for field, value in values.items():
        setattr(row, field, value)
    changes: dict[str, Any] = audit.diff(before, audit.snapshot(row, EMAIL_FIELDS))
    if data.password is not None:
        row.password_encrypted = encrypt_secret(data.password) if data.password else None
        changes["password"] = "changed" if data.password else "removed"
    row.updated_by_id = actor.id
    await db.flush()
    await audit.record(db, actor, "update", "email_settings", row.id, changes)
    await db.commit()
    invalidate_email_config()
    return _email_read(row, get_settings())


async def send_test_email(
    db: AsyncSession,
    actor: CurrentUser,
    data: EmailTestRequest,
    *,
    settings: Settings | None = None,
) -> MessagingTestResult:
    """Send a test message through the account real mail uses now."""
    settings = settings or get_settings()
    row = await repo.get_email(db)
    via = _email_source(row, settings)
    message = EmailMessage(
        to=[str(data.to)],
        subject=f"{settings.app_name}: test email",
        text_body=(
            "This is a test message from System Settings -> Email Setting.\n"
            "If you can read it, outgoing email works."
        ),
    )
    try:
        if via == "console":
            await get_email_sender().send(message)
        elif via == "database" and row is not None:
            await SmtpEmailSender(smtp_config_from_row(row, settings)).send(message)
        else:
            await SmtpEmailSender(settings).send(message)
    except Exception as exc:
        error = _error_text(exc)
        logger.warning("email_test_failed", via=via, error=error)
        await audit.record(
            db,
            actor,
            "test_failed",
            "email_settings",
            row.id if row else None,
            {"to": str(data.to), "via": via, "error": error},
        )
        await db.commit()
        raise BadRequest(f"The test email failed: {error}", code="email_test_failed") from exc
    await audit.record(
        db,
        actor,
        "test",
        "email_settings",
        row.id if row else None,
        {"to": str(data.to), "via": via},
    )
    await db.commit()
    detail = (
        "The console backend is active: the message was logged, not delivered."
        if via == "console"
        else f"Sent to {data.to}."
    )
    return MessagingTestResult(ok=True, via=via, provider="smtp", detail=detail)


# --- SMS ---------------------------------------------------------------------------------------


def provider_reads() -> list[SmsProviderRead]:
    return [
        SmsProviderRead(
            key=p.key,
            label=p.label,
            fields=[
                SmsProviderFieldRead(
                    name=f.name,
                    label=f.label,
                    secret=f.secret,
                    required=f.required,
                    env_var=f.env_var,
                )
                for f in p.fields
            ],
        )
        for p in sms_providers()
    ]


def _env_secret(env_var: str | None, settings: Settings) -> str:
    """Secret fallback from the environment (only the variables Settings knows about)."""
    if env_var is None:
        return ""
    value = getattr(settings, env_var.lower(), None)
    if value is None:
        return ""
    return value.get_secret_value() if hasattr(value, "get_secret_value") else str(value)


def resolve_provider_values(
    row: SystemConfigSms, provider: SmsProvider, settings: Settings
) -> dict[str, str]:
    """Effective field values: stored values, decrypted secrets, env fallback for secrets."""
    options = (row.options or {}).get(provider.key, {})
    secrets = (row.secrets_encrypted or {}).get(provider.key, {})
    values: dict[str, str] = {}
    for field in provider.fields:
        if field.secret:
            value = decrypt_secret(secrets.get(field.name)) or _env_secret(field.env_var, settings)
        else:
            value = options.get(field.name, "")
        if value:
            values[field.name] = value
    return values


async def saved_sms_config(db: AsyncSession) -> SmsProviderConfig | None:
    row = await repo.get_sms(db)
    if row is None or not row.enabled:
        return None
    provider = get_sms_provider(row.provider)
    if provider is None:
        logger.warning("sms_provider_unknown", provider=row.provider)
        return None
    return SmsProviderConfig(
        provider=provider.key, values=resolve_provider_values(row, provider, get_settings())
    )


async def load_saved_sms_config() -> SmsProviderConfig | None:
    """Loader registered with ``app.integrations.sms`` (own short session)."""
    async with get_sessionmaker()() as session:
        return await saved_sms_config(session)


def _secret_states(
    row: SystemConfigSms | None, settings: Settings
) -> dict[str, dict[str, SmsSecretState]]:
    states: dict[str, dict[str, SmsSecretState]] = {}
    stored_all = (row.secrets_encrypted or {}) if row else {}
    for provider in sms_providers():
        stored = stored_all.get(provider.key, {})
        per: dict[str, SmsSecretState] = {}
        for field in provider.fields:
            if not field.secret:
                continue
            if decrypt_secret(stored.get(field.name)):
                per[field.name] = SmsSecretState(is_set=True, source="database")
            elif _env_secret(field.env_var, settings):
                per[field.name] = SmsSecretState(is_set=True, source="environment")
            else:
                per[field.name] = SmsSecretState(is_set=False, source=None)
        states[provider.key] = per
    return states


def _sms_read(row: SystemConfigSms | None, settings: Settings) -> SmsSettingsRead:
    return SmsSettingsRead(
        enabled=row.enabled if row else False,
        provider=row.provider if row else None,
        options={k: dict(v) for k, v in ((row.options or {}) if row else {}).items()},
        secrets=_secret_states(row, settings),
        providers=provider_reads(),
        secret_storage=secret_storage_mode(),
        env_provider=settings.sms_provider,
        effective_source="database" if row is not None and row.enabled else "environment",
        updated_at=row.updated_at if row else None,
    )


async def read_sms_settings(db: AsyncSession) -> SmsSettingsRead:
    return _sms_read(await repo.get_sms(db), get_settings())


def _validate_sms_values(
    provider: SmsProvider, values: Mapping[str, str]
) -> tuple[dict[str, str], dict[str, str]]:
    known = {f.name: f for f in provider.fields}
    unknown = sorted(set(values) - set(known))
    if unknown:
        raise ValidationFailed(
            f"Unknown fields for {provider.label}",
            details={"field": "values", "unknown": unknown},
        )
    options = {k: v for k, v in values.items() if not known[k].secret}
    secrets = {k: v for k, v in values.items() if known[k].secret}
    return options, secrets


async def update_sms_settings(
    db: AsyncSession, actor: CurrentUser, data: SmsSettingsUpdate
) -> SmsSettingsRead:
    provider = get_sms_provider(data.provider)
    if provider is None:
        raise ValidationFailed(
            "Unknown SMS provider", details={"field": "provider", "value": data.provider}
        )
    options, secrets = _validate_sms_values(provider, data.values)
    row = await repo.get_sms(db, for_update=True)
    if row is None:
        row = SystemConfigSms(provider=provider.key, options={}, secrets_encrypted={})
        db.add(row)
        before: dict[str, Any] = {}
    else:
        before = {
            "enabled": row.enabled,
            "provider": row.provider,
            "options": (row.options or {}).get(provider.key, {}),
        }

    all_options = dict(row.options or {})
    all_options[provider.key] = options
    all_secrets = {k: dict(v) for k, v in (row.secrets_encrypted or {}).items()}
    provider_secrets = all_secrets.setdefault(provider.key, {})
    secret_changes: dict[str, str] = {}
    for name, value in secrets.items():
        if value:
            provider_secrets[name] = encrypt_secret(value)
            secret_changes[name] = "changed"
        elif provider_secrets.pop(name, None) is not None:
            secret_changes[name] = "removed"

    row.enabled = data.enabled
    row.provider = provider.key
    row.options = all_options
    row.secrets_encrypted = all_secrets
    row.updated_by_id = actor.id
    if data.enabled:
        missing = provider.validate(resolve_provider_values(row, provider, get_settings()))
        if missing:
            raise ValidationFailed(
                f"{provider.label} needs: {', '.join(missing)}",
                code="sms_settings_incomplete",
                details={"field": "values", "missing": missing},
            )
    await db.flush()
    after = {"enabled": row.enabled, "provider": row.provider, "options": options}
    changes: dict[str, Any] = audit.diff(before, after)
    if secret_changes:
        changes["secrets"] = secret_changes
    await audit.record(db, actor, "update", "sms_settings", row.id, changes)
    await db.commit()
    invalidate_sms_config()
    return _sms_read(row, get_settings())


async def send_test_sms(
    db: AsyncSession,
    actor: CurrentUser,
    data: SmsTestRequest,
    *,
    settings: Settings | None = None,
    client: httpx.AsyncClient | None = None,
) -> MessagingTestResult:
    """Send a test SMS through the provider real messages use now (outside tests: the saved
    provider when enabled, else ``SMS_PROVIDER``)."""
    settings = settings or get_settings()
    row = await repo.get_sms(db)
    use_saved = row is not None and row.enabled and not settings.is_test
    via: Source = "database" if use_saved else "environment"
    provider_key = row.provider if use_saved and row is not None else settings.sms_provider
    body = data.message or f"{settings.app_name}: test SMS from System Settings."
    try:
        sender: SmsSender
        if use_saved and row is not None:
            provider = get_sms_provider(row.provider)
            if provider is None:
                raise ValidationFailed("Unknown SMS provider", details={"field": "provider"})
            sender = build_sms_sender(
                provider.key, resolve_provider_values(row, provider, settings), client
            )
        else:
            sender = env_sms_sender(settings)
        provider_id = await sender.send(SmsMessage(to=data.to, body=body))
    except ValidationFailed:
        raise
    except Exception as exc:
        error = _error_text(exc)
        logger.warning("sms_test_failed", via=via, provider=provider_key, error=error)
        await audit.record(
            db,
            actor,
            "test_failed",
            "sms_settings",
            row.id if row else None,
            {"to": data.to, "via": via, "error": error},
        )
        await db.commit()
        raise BadRequest(f"The test SMS failed: {error}", code="sms_test_failed") from exc
    await audit.record(
        db,
        actor,
        "test",
        "sms_settings",
        row.id if row else None,
        {"to": data.to, "via": via, "provider": provider_key},
    )
    await db.commit()
    detail = (
        "The console provider is active: the message was logged, not delivered."
        if provider_key == "console"
        else f"Sent to {data.to}" + (f" (id {provider_id})." if provider_id else ".")
    )
    return MessagingTestResult(ok=True, via=via, provider=provider_key, detail=detail)
