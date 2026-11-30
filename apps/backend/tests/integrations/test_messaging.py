from __future__ import annotations

import httpx
import pytest
from pydantic import SecretStr

from app.core.config import get_settings
from app.integrations.email import EmailMessage, render_email
from app.integrations.sms import SmsMessage, SmsSendError, TwilioSmsSender
from app.workers.queue import InlineQueue
from app.workers.registry import collect_functions


def test_render_email_escapes_html() -> None:
    message = render_email(
        "password_reset",
        ["a@example.com"],
        {
            "name": "<b>Eve</b>",
            "username": "eve",
            "school_name": "S",
            "reset_url": "https://x/reset?token=t",
            "expires_minutes": 60,
        },
    )
    assert message.subject == "Reset your S password"
    assert "<b>Eve</b>" in message.text_body
    assert message.html_body is not None
    assert "&lt;b&gt;Eve&lt;/b&gt;" in message.html_body


async def test_inline_queue_runs_registered_jobs(email_outbox: list[EmailMessage]) -> None:
    queue = InlineQueue()
    await queue.enqueue(
        "send_email",
        to=["a@example.com"],
        template="password_changed",
        context={"name": "A", "username": "a", "school_name": "S"},
    )
    assert len(email_outbox) == 1
    assert queue.executed[0][0] == "send_email"
    with pytest.raises(LookupError):
        await queue.enqueue("does_not_exist")


def test_core_jobs_registered() -> None:
    names = {fn.__name__ for fn in collect_functions()}
    assert {"send_email", "send_sms"} <= names


async def test_twilio_sender() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path == "/2010-04-01/Accounts/AC1/Messages.json"
        assert b"To=%2B15550001111" in request.content
        return httpx.Response(201, json={"sid": "SM1"})

    config = get_settings().model_copy(
        update={
            "twilio_account_sid": "AC1",
            "twilio_auth_token": SecretStr("t"),
            "twilio_from_number": "+15550000000",
        }
    )
    sender = TwilioSmsSender(
        config, client=httpx.AsyncClient(transport=httpx.MockTransport(handler))
    )
    assert await sender.send(SmsMessage(to="+15550001111", body="hi")) == "SM1"

    failing = TwilioSmsSender(
        config,
        client=httpx.AsyncClient(transport=httpx.MockTransport(lambda r: httpx.Response(400))),
    )
    with pytest.raises(SmsSendError):
        await failing.send(SmsMessage(to="+1", body="x"))
