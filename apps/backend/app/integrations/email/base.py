"""Email sending interface and implementations (SMTP via aiosmtplib, console for dev/tests).

Configuration precedence for the default sender (``get_email_sender()``):

1. ``EMAIL_BACKEND=console`` (dev, tests): the console sender, whatever the admin saved;
2. otherwise the SMTP account an admin saved in System Settings -> Email Setting, when it is
   enabled (read through a loader registered by ``app.modules.system_config``, cached for
   :data:`CONFIG_TTL_SECONDS`);
3. otherwise the ``SMTP_*`` / ``EMAIL_FROM_*`` environment settings.
"""

from __future__ import annotations

import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from email.message import EmailMessage as MimeMessage
from email.utils import formataddr, make_msgid
from functools import lru_cache
from typing import Protocol

import aiosmtplib
import structlog

from app.core.config import Settings, get_settings

logger = structlog.get_logger(__name__)

# How long a loaded admin configuration is reused before it is read again (seconds).
CONFIG_TTL_SECONDS = 30.0


@dataclass(frozen=True, slots=True)
class EmailMessage:
    to: list[str]
    subject: str
    text_body: str
    html_body: str | None = None
    reply_to: str | None = None
    cc: list[str] = field(default_factory=list)
    bcc: list[str] = field(default_factory=list)


class EmailSender(Protocol):
    async def send(self, message: EmailMessage) -> None: ...


@dataclass(frozen=True, slots=True)
class SmtpConfig:
    """One SMTP account (from the environment or from the admin's saved settings)."""

    host: str
    port: int
    username: str = ""
    password: str = ""
    use_tls: bool = False  # implicit TLS (465)
    start_tls: bool = False  # STARTTLS (587)
    timeout_seconds: int = 30
    from_name: str = "Smart School"
    from_address: str = "no-reply@smartschool.local"
    reply_to: str | None = None

    @classmethod
    def from_settings(cls, settings: Settings) -> SmtpConfig:
        return cls(
            host=settings.smtp_host,
            port=settings.smtp_port,
            username=settings.smtp_username,
            password=settings.smtp_password.get_secret_value(),
            use_tls=settings.smtp_use_tls,
            start_tls=settings.smtp_start_tls,
            timeout_seconds=settings.smtp_timeout_seconds,
            from_name=settings.email_from_name,
            from_address=settings.email_from_address,
        )


def _as_config(source: Settings | SmtpConfig) -> SmtpConfig:
    return source if isinstance(source, SmtpConfig) else SmtpConfig.from_settings(source)


def build_mime(message: EmailMessage, settings: Settings | SmtpConfig) -> MimeMessage:
    config = _as_config(settings)
    mime = MimeMessage()
    mime["From"] = formataddr((config.from_name, config.from_address))
    mime["To"] = ", ".join(message.to)
    if message.cc:
        mime["Cc"] = ", ".join(message.cc)
    reply_to = message.reply_to or config.reply_to
    if reply_to:
        mime["Reply-To"] = reply_to
    mime["Subject"] = message.subject
    mime["Message-ID"] = make_msgid(domain=config.from_address.rsplit("@", 1)[-1])
    mime.set_content(message.text_body)
    if message.html_body:
        mime.add_alternative(message.html_body, subtype="html")
    return mime


class SmtpEmailSender:
    def __init__(self, settings: Settings | SmtpConfig) -> None:
        self.config = _as_config(settings)

    async def send(self, message: EmailMessage) -> None:
        c = self.config
        await aiosmtplib.send(
            build_mime(message, c),
            recipients=[*message.to, *message.cc, *message.bcc],
            hostname=c.host,
            port=c.port,
            username=c.username or None,
            password=c.password or None,
            use_tls=c.use_tls,
            start_tls=c.start_tls,
            timeout=c.timeout_seconds,
        )
        logger.info("email_sent", to=message.to, subject=message.subject)


class ConsoleEmailSender:
    """Logs emails and keeps them in ``outbox`` (tests read it)."""

    def __init__(self) -> None:
        self.outbox: list[EmailMessage] = []

    async def send(self, message: EmailMessage) -> None:
        self.outbox.append(message)
        logger.info("email_console", to=message.to, subject=message.subject, body=message.text_body)


# --- Admin-saved configuration (System Settings -> Email Setting) ------------------------------

type EmailConfigLoader = Callable[[], Awaitable[SmtpConfig | None]]


@dataclass(slots=True)
class _ConfigCache:
    loader: EmailConfigLoader | None = None
    value: SmtpConfig | None = None
    expires_at: float = 0.0


_cache = _ConfigCache()


def set_email_config_loader(loader: EmailConfigLoader | None) -> None:
    """Register the loader of the admin-saved SMTP account (``None`` = env only)."""
    _cache.loader = loader
    invalidate_email_config()


def invalidate_email_config() -> None:
    """Forget the cached admin configuration (call after saving it)."""
    _cache.value = None
    _cache.expires_at = 0.0


async def load_email_config() -> SmtpConfig | None:
    """The enabled admin-saved SMTP account, or ``None`` (cached; errors fall back to env)."""
    if _cache.loader is None:
        return None
    now = time.monotonic()
    if now < _cache.expires_at:
        return _cache.value
    try:
        value = await _cache.loader()
    except Exception as exc:
        logger.warning("email_config_load_failed", error=str(exc)[:200])
        value = None
    _cache.value, _cache.expires_at = value, now + CONFIG_TTL_SECONDS
    return value


class ConfiguredEmailSender:
    """SMTP with the admin-saved account when one is enabled, else the env SMTP settings."""

    def __init__(self, settings: Settings) -> None:
        self.settings = settings

    async def send(self, message: EmailMessage) -> None:
        config = await load_email_config()
        await SmtpEmailSender(config or self.settings).send(message)


@lru_cache
def get_email_sender() -> EmailSender:
    settings = get_settings()
    if settings.email_backend == "console":
        return ConsoleEmailSender()
    return ConfiguredEmailSender(settings)
