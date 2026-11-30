"""SMS sending interface: Twilio (via httpx) and a console sender for dev/tests.

**Adding a provider.** Write a class with ``async send(SmsMessage) -> str | None`` and
register an :class:`SmsProvider` describing its configuration fields::

    register_sms_provider(SmsProvider(
        key="acme", label="Acme SMS",
        fields=(SmsProviderField("api_key", "API key", secret=True, env_var="ACME_API_KEY"),
                SmsProviderField("sender_id", "Sender ID")),
        build=lambda values, client: AcmeSmsSender(values["api_key"], values["sender_id"], client),
    ))

System Settings -> SMS Setting lists the registered providers and their fields; secret fields
are write-only there (and fall back to ``env_var`` when nothing is stored).

Configuration precedence for the default sender (``get_sms_sender()``):

1. ``APP_ENV=test``: the env sender (the console outbox in tests), never the saved settings;
2. the provider an admin saved and enabled in System Settings (read through a loader
   registered by ``app.modules.system_config``, cached for :data:`CONFIG_TTL_SECONDS`);
3. otherwise ``SMS_PROVIDER`` from the environment (``console`` by default).
"""

from __future__ import annotations

import time
from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass
from functools import lru_cache
from typing import Protocol

import httpx
import structlog

from app.core.config import Settings, get_settings
from app.integrations.http import http_client

logger = structlog.get_logger(__name__)

CONFIG_TTL_SECONDS = 30.0


@dataclass(frozen=True, slots=True)
class SmsMessage:
    to: str
    body: str


class SmsSendError(Exception):
    pass


class SmsSender(Protocol):
    async def send(self, message: SmsMessage) -> str | None:
        """Send and return the provider message id (if any)."""
        ...


class ConsoleSmsSender:
    def __init__(self) -> None:
        self.outbox: list[SmsMessage] = []

    async def send(self, message: SmsMessage) -> str | None:
        self.outbox.append(message)
        logger.info("sms_console", to=message.to, body=message.body)
        return None


@dataclass(frozen=True, slots=True)
class TwilioCredentials:
    account_sid: str
    auth_token: str
    from_number: str = ""
    messaging_service_sid: str = ""

    @classmethod
    def from_settings(cls, settings: Settings) -> TwilioCredentials:
        return cls(
            account_sid=settings.twilio_account_sid,
            auth_token=settings.twilio_auth_token.get_secret_value(),
            from_number=settings.twilio_from_number,
            messaging_service_sid=settings.twilio_messaging_service_sid,
        )


class TwilioSmsSender:
    API_BASE = "https://api.twilio.com/2010-04-01"

    def __init__(
        self, settings: Settings | TwilioCredentials, client: httpx.AsyncClient | None = None
    ) -> None:
        creds = (
            settings
            if isinstance(settings, TwilioCredentials)
            else TwilioCredentials.from_settings(settings)
        )
        if not creds.account_sid or not creds.auth_token:
            raise RuntimeError("SMS_PROVIDER=twilio requires TWILIO_ACCOUNT_SID/AUTH_TOKEN")
        self.creds = creds
        self.client = client

    async def send(self, message: SmsMessage) -> str | None:
        c = self.creds
        data = {"To": message.to, "Body": message.body}
        if c.messaging_service_sid:
            data["MessagingServiceSid"] = c.messaging_service_sid
        else:
            data["From"] = c.from_number
        url = f"{self.API_BASE}/Accounts/{c.account_sid}/Messages.json"
        async with http_client(self.client) as client:
            response = await client.post(
                url, data=data, auth=(c.account_sid, c.auth_token), timeout=15
            )
        if response.status_code >= 400:
            raise SmsSendError(f"Twilio error {response.status_code}: {response.text[:300]}")
        sid: str | None = response.json().get("sid")
        logger.info("sms_sent", to=message.to, sid=sid)
        return sid


# --- Provider registry (System Settings -> SMS Setting) ----------------------------------------


@dataclass(frozen=True, slots=True)
class SmsProviderField:
    name: str
    label: str
    secret: bool = False
    required: bool = True
    # Secret fields only: environment variable used when no value is stored (secrets stay
    # env-only when the server cannot encrypt them at rest).
    env_var: str | None = None


type SmsSenderFactory = Callable[[Mapping[str, str], httpx.AsyncClient | None], SmsSender]


@dataclass(frozen=True, slots=True)
class SmsProvider:
    key: str
    label: str
    fields: tuple[SmsProviderField, ...]
    build: SmsSenderFactory

    def validate(self, values: Mapping[str, str]) -> list[str]:
        """Names of required fields that have no value."""
        return [f.name for f in self.fields if f.required and not values.get(f.name)]


def _build_twilio(values: Mapping[str, str], client: httpx.AsyncClient | None) -> SmsSender:
    creds = TwilioCredentials(
        account_sid=values.get("account_sid", ""),
        auth_token=values.get("auth_token", ""),
        from_number=values.get("from_number", ""),
        messaging_service_sid=values.get("messaging_service_sid", ""),
    )
    if not creds.from_number and not creds.messaging_service_sid:
        raise SmsSendError("Twilio needs a sender number or a messaging service SID")
    return TwilioSmsSender(creds, client)


def _build_console(values: Mapping[str, str], client: httpx.AsyncClient | None) -> SmsSender:
    return _console_sender()


@lru_cache
def _console_sender() -> ConsoleSmsSender:
    return ConsoleSmsSender()


_PROVIDERS: dict[str, SmsProvider] = {}


def register_sms_provider(provider: SmsProvider) -> None:
    _PROVIDERS[provider.key] = provider


def sms_providers() -> list[SmsProvider]:
    return list(_PROVIDERS.values())


def get_sms_provider(key: str) -> SmsProvider | None:
    return _PROVIDERS.get(key)


def build_sms_sender(
    key: str, values: Mapping[str, str], client: httpx.AsyncClient | None = None
) -> SmsSender:
    provider = get_sms_provider(key)
    if provider is None:
        raise SmsSendError(f"Unknown SMS provider '{key}'")
    missing = provider.validate(values)
    if missing:
        raise SmsSendError(f"{provider.label} is missing: {', '.join(missing)}")
    return provider.build(values, client)


register_sms_provider(
    SmsProvider(
        key="twilio",
        label="Twilio",
        fields=(
            SmsProviderField("account_sid", "Account SID"),
            SmsProviderField("auth_token", "Auth token", secret=True, env_var="TWILIO_AUTH_TOKEN"),
            SmsProviderField("from_number", "Sender phone number", required=False),
            SmsProviderField("messaging_service_sid", "Messaging service SID", required=False),
        ),
        build=_build_twilio,
    )
)
register_sms_provider(
    SmsProvider(key="console", label="Console (log only)", fields=(), build=_build_console)
)


# --- Admin-saved configuration -----------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class SmsProviderConfig:
    provider: str
    values: Mapping[str, str]


type SmsConfigLoader = Callable[[], Awaitable[SmsProviderConfig | None]]


@dataclass(slots=True)
class _ConfigCache:
    loader: SmsConfigLoader | None = None
    value: SmsProviderConfig | None = None
    expires_at: float = 0.0


_cache = _ConfigCache()


def set_sms_config_loader(loader: SmsConfigLoader | None) -> None:
    _cache.loader = loader
    invalidate_sms_config()


def invalidate_sms_config() -> None:
    _cache.value = None
    _cache.expires_at = 0.0


async def load_sms_config() -> SmsProviderConfig | None:
    """The enabled admin-saved provider, or ``None`` (cached; errors fall back to env)."""
    if _cache.loader is None:
        return None
    now = time.monotonic()
    if now < _cache.expires_at:
        return _cache.value
    try:
        value = await _cache.loader()
    except Exception as exc:
        logger.warning("sms_config_load_failed", error=str(exc)[:200])
        value = None
    _cache.value, _cache.expires_at = value, now + CONFIG_TTL_SECONDS
    return value


class ConfiguredSmsSender:
    """The admin-saved provider when one is enabled, else ``fallback`` (the env provider)."""

    def __init__(self, fallback: SmsSender) -> None:
        self.fallback = fallback

    async def send(self, message: SmsMessage) -> str | None:
        config = await load_sms_config()
        if config is None:
            return await self.fallback.send(message)
        return await build_sms_sender(config.provider, config.values).send(message)


def env_sms_sender(settings: Settings) -> SmsSender:
    if settings.sms_provider == "twilio":
        return TwilioSmsSender(settings)
    return _console_sender()


@lru_cache
def get_sms_sender() -> SmsSender:
    settings = get_settings()
    fallback = env_sms_sender(settings)
    if settings.is_test:  # hermetic tests: always the console outbox
        return fallback
    return ConfiguredSmsSender(fallback)
