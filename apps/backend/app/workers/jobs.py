"""Core background jobs. Enqueue with ``await queue.enqueue("send_email", ...)``."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

import structlog

from app.integrations.email import get_email_sender, render_email
from app.integrations.sms import SmsMessage, get_sms_sender

logger = structlog.get_logger(__name__)


async def send_email(
    ctx: dict[str, Any], *, to: list[str], template: str, context: dict[str, Any]
) -> None:
    """Render ``app/integrations/email/templates/<template>.*`` and send it."""
    message = render_email(template, to, context)
    await get_email_sender().send(message)


async def send_sms(ctx: dict[str, Any], *, to: str, body: str) -> str | None:
    return await get_sms_sender().send(SmsMessage(to=to, body=body))


CORE_FUNCTIONS: list[Callable[..., Any]] = [send_email, send_sms]
