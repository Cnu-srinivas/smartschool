"""Dashboard widget and the due-reminder job logic."""

from __future__ import annotations

from datetime import timedelta
from typing import Any

import pytest
from httpx import AsyncClient
from sqlalchemy import select

from app.modules.communications import events
from app.modules.communications.models import MessageLog
from app.modules.library.reminders import EVENT_KEY, run_due_reminders
from app.workers.queue import InlineQueue
from tests.factories import Factory
from tests.modules.library.conftest import API, LibFactory


async def test_library_overview_widget(
    client: AsyncClient, headers_for: Any, lib: LibFactory
) -> None:
    _, copies = await lib.book(copies=3)
    member = await lib.student_member()
    await lib.loan(member, copies[0], due_days_ago=2)
    headers = await headers_for("library_overview_widget:view")
    r = await client.get(f"{API}/dashboard/widgets", headers=headers)
    assert r.status_code == 200
    widget = next(w for w in r.json()["widgets"] if w["key"] == "library_overview_widget")
    series = {s["label"]: s["value"] for s in widget["data"]["series"]}
    assert series["issued"] >= 1
    assert series["overdue"] >= 1
    assert series["available"] >= 2
    hidden = await client.get(f"{API}/dashboard/widgets", headers=await headers_for("book:view"))
    assert all(w["key"] != "library_overview_widget" for w in hidden.json()["widgets"])


async def _due_loans(lib: LibFactory, factory: Factory) -> dict[str, Any]:
    kid = await factory.student(first_name="Due", email="due.kid@example.com")
    staff = await factory.staff(first_name="Teach", email="teach@example.com")
    student = await lib.student_member(kid)
    teacher = await lib.staff_member(staff)
    _, copies = await lib.book(copies=4)
    return {
        # due tomorrow -> due soon
        "soon": await lib.loan(student, copies[0], issued_days_ago=5, due_days_ago=-1),
        # 1 day late -> overdue reminder
        "late": await lib.loan(teacher, copies[1], issued_days_ago=10, due_days_ago=1),
        # 3 days late -> no reminder today
        "quiet": await lib.loan(student, copies[2], issued_days_ago=10, due_days_ago=3),
        # due in 5 days -> nothing
        "later": await lib.loan(teacher, copies[3], issued_days_ago=1, due_days_ago=-5),
    }


async def test_reminders_without_registered_event_only_count(
    db: Any, lib: LibFactory, factory: Factory, monkeypatch: pytest.MonkeyPatch
) -> None:
    # The event is registered; simulate a deployment where it was removed.
    monkeypatch.delitem(events.EVENTS_BY_KEY, EVENT_KEY)
    await _due_loans(lib, factory)
    assert events.get_event(EVENT_KEY) is None
    result = await run_due_reminders(db, InlineQueue(), await lib.today())
    assert result.event_registered is False
    assert (result.due_soon, result.overdue, result.notified) == (1, 1, 0)
    assert result.skipped == 2


async def test_reminders_notify_once(
    db: Any, lib: LibFactory, factory: Factory, monkeypatch: pytest.MonkeyPatch, email_outbox: Any
) -> None:
    event = events.EventDef(
        key=EVENT_KEY,
        label="Library due",
        description="test",
        variables={"member_name": "A", "book_title": "B", "due_date": "2026-01-01"},
        default_subject="{{ book_title }} due {{ due_date }}",
        default_email_body="<p>{{ member_name }}: {{ book_title }}</p>",
        default_sms_body="{{ book_title }}",
        audiences=("student", "guardian", "staff"),
    )
    monkeypatch.setitem(events.EVENTS_BY_KEY, EVENT_KEY, event)
    loans = await _due_loans(lib, factory)
    today = await lib.today()
    result = await run_due_reminders(db, InlineQueue(), today)
    assert result.event_registered is True
    assert (result.due_soon, result.overdue, result.notified) == (1, 1, 2)
    logs = (
        (await db.execute(select(MessageLog).where(MessageLog.event_key == EVENT_KEY)))
        .scalars()
        .all()
    )
    assert logs, "message logs were written"
    first_count = len(logs)
    # Same day again: dedupe keys prevent a second send.
    await run_due_reminders(db, InlineQueue(), today)
    again = (
        (await db.execute(select(MessageLog).where(MessageLog.event_key == EVENT_KEY)))
        .scalars()
        .all()
    )
    assert len(again) == first_count
    # A week after the due date the overdue loan is reminded again.
    later = await run_due_reminders(db, InlineQueue(), today + timedelta(days=6))
    assert later.overdue >= 1
    _ = loans
