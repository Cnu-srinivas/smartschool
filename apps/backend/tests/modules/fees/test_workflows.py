from __future__ import annotations

import json
from datetime import date, timedelta

from app.modules.fees.reminders import run_reminders
from app.modules.users.models import UserType
from app.workers.queue import InlineQueue
from tests.factories import auth_headers
from tests.modules.fees.helpers import API, build, collect, line_ids

PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 64


# --- Carry forward -----------------------------------------------------------------------------


async def test_carry_forward_is_idempotent(client, factory, headers_for) -> None:
    s = await build(client, factory)
    await collect(
        client, s.headers, s.student.id, [{"line_id": line_ids(s.invoice)[0], "amount": "400.00"}]
    )
    nxt = await factory.academic_year(
        "N" + str(s.year.id),
        start_date=s.year.end_date + timedelta(days=1),
        end_date=s.year.end_date + timedelta(days=365),
    )
    await factory.enrollment(s.student, year=nxt, class_section=await factory.class_section())
    body = {
        "from_academic_year_id": s.year.id,
        "to_academic_year_id": nxt.id,
        "class_section_id": s.cs.id,
    }
    viewer = await headers_for("fees_carry_forward:view")
    preview = await client.post(f"{API}/fee-carry-forward/preview", json=body, headers=viewer)
    assert preview.status_code == 200
    row = preview.json()["rows"][0]
    assert row["balance"] == "1100.00"
    assert row["can_carry"] is True
    assert (
        await client.post(f"{API}/fee-carry-forward", json=body, headers=viewer)
    ).status_code == 403
    r = await client.post(f"{API}/fee-carry-forward", json=body, headers=s.headers)
    assert r.json()["created"] == 1
    again = await client.post(f"{API}/fee-carry-forward", json=body, headers=s.headers)
    assert again.json()["created"] == 0
    assert again.json()["skipped"] == 1
    preview = await client.post(f"{API}/fee-carry-forward/preview", json=body, headers=viewer)
    assert preview.json()["rows"][0]["reason"] == "already_carried"
    old = (await client.get(f"{API}/fee-invoices/{s.invoice['id']}", headers=s.headers)).json()
    assert old["total_balance"] == "0.00"
    new = (
        await client.get(f"{API}/fee-invoices/{r.json()['invoice_ids'][0]}", headers=s.headers)
    ).json()
    assert new["kind"] == "opening_balance"
    assert new["total_balance"] == "1100.00"
    assert new["academic_year_id"] == nxt.id
    backwards = {**body, "from_academic_year_id": nxt.id, "to_academic_year_id": s.year.id}
    r = await client.post(f"{API}/fee-carry-forward/preview", json=backwards, headers=viewer)
    assert r.json()["error"]["code"] == "invalid_year_order"
    same = {**body, "to_academic_year_id": s.year.id}
    assert (
        await client.post(f"{API}/fee-carry-forward/preview", json=same, headers=viewer)
    ).status_code == 422


# --- Offline submissions -----------------------------------------------------------------------


async def _portal(factory, student, kind: str = "parent"):  # type: ignore[no-untyped-def]
    if kind == "parent":
        guardian = await factory.guardian(children=[student])
        user = await factory.user(user_type=UserType.PARENT, guardian=guardian)
    else:
        user = await factory.user(user_type=UserType.STUDENT, student=student)
    return auth_headers(user)


async def _submit(client, headers, student_id: int, line_id: int, amount: str = "200.00"):  # type: ignore[no-untyped-def]
    return await client.post(
        f"{API}/portal/fees/students/{student_id}/offline-payments",
        headers=headers,
        data={
            "amount": amount,
            "paid_on": date.today().isoformat(),
            "reference": "NEFT-1",
            "bank_from": "Bank A",
            "lines": json.dumps([{"line_id": line_id, "amount": amount}]),
        },
        files={"file": ("slip.png", PNG, "image/png")},
    )


async def test_offline_submission_and_single_approval(client, factory, headers_for) -> None:
    s = await build(client, factory)
    parent = await _portal(factory, s.student)
    line = line_ids(s.invoice)[0]
    bad = await _submit(client, parent, s.student.id, line, "5000.00")
    assert bad.json()["error"]["code"] == "over_allocation"
    r = await _submit(client, parent, s.student.id, line)
    assert r.status_code == 201, r.text
    sub = r.json()
    assert sub["status"] == "pending"
    mine = await client.get(
        f"{API}/portal/fees/students/{s.student.id}/offline-payments", headers=parent
    )
    assert mine.json()["total"] == 1
    reviewer = await headers_for("offline_bank_payment:view", "offline_bank_payment:edit")
    queue = await client.get(
        f"{API}/offline-payments", params={"status": "pending"}, headers=reviewer
    )
    assert sub["id"] in [x["id"] for x in queue.json()["items"]]
    signed = await client.get(f"{API}/offline-payments/{sub['id']}/slip-url", headers=reviewer)
    assert signed.status_code == 200
    via_url = await client.get(signed.json()["url"].replace("http://testserver", ""))
    assert via_url.content.startswith(b"\x89PNG")
    no_perm = await client.get(
        f"{API}/offline-payments/{sub['id']}/slip-url", headers=await headers_for()
    )
    assert no_perm.status_code == 403
    slip = await client.get(f"{API}/offline-payments/{sub['id']}/slip", headers=reviewer)
    assert slip.status_code == 200
    assert slip.content.startswith(b"\x89PNG")
    viewer = await headers_for("offline_bank_payment:view")
    assert (
        await client.post(f"{API}/offline-payments/{sub['id']}/approve", json={}, headers=viewer)
    ).status_code == 403
    r = await client.post(f"{API}/offline-payments/{sub['id']}/approve", json={}, headers=reviewer)
    assert r.status_code == 200, r.text
    assert r.json()["status"] == "approved"
    assert r.json()["receipt_no"]
    again = await client.post(
        f"{API}/offline-payments/{sub['id']}/approve", json={}, headers=reviewer
    )
    assert again.status_code == 409
    assert again.json()["error"]["code"] == "already_reviewed"
    payments = await client.get(
        f"{API}/fee-payments",
        params={"student_id": s.student.id, "source": "offline"},
        headers=s.headers,
    )
    assert payments.json()["total"] == 1
    reject = await client.post(
        f"{API}/offline-payments/{sub['id']}/reject", json={"note": "dup"}, headers=reviewer
    )
    assert reject.status_code == 409


async def test_offline_reject_and_amount_mismatch(client, factory, headers_for) -> None:
    s = await build(client, factory)
    parent = await _portal(factory, s.student)
    sub = (await _submit(client, parent, s.student.id, line_ids(s.invoice)[0])).json()
    reviewer = await headers_for("offline_bank_payment:view", "offline_bank_payment:edit")
    r = await client.post(
        f"{API}/offline-payments/{sub['id']}/approve",
        json={"allocations": [{"line_id": line_ids(s.invoice)[0], "amount": "100.00"}]},
        headers=reviewer,
    )
    assert r.json()["error"]["code"] == "amount_mismatch"
    r = await client.post(
        f"{API}/offline-payments/{sub['id']}/reject", json={"note": "Blurry slip"}, headers=reviewer
    )
    assert r.json()["status"] == "rejected"
    assert (
        await client.post(
            f"{API}/offline-payments/{sub['id']}/reject", json={"note": "x"}, headers=reviewer
        )
    ).status_code == 422


async def test_offline_ownership(client, factory) -> None:
    s = await build(client, factory)
    other_student = await factory.student()
    stranger = await _portal(factory, other_student)
    r = await _submit(client, stranger, s.student.id, line_ids(s.invoice)[0])
    assert r.status_code == 404
    r = await client.get(
        f"{API}/portal/fees/students/{s.student.id}/offline-payments", headers=stranger
    )
    assert r.status_code == 404
    parent = await _portal(factory, s.student)
    sub = (await _submit(client, parent, s.student.id, line_ids(s.invoice)[0])).json()
    r = await client.get(f"{API}/portal/fees/offline-payments/{sub['id']}/slip", headers=stranger)
    assert r.status_code == 404
    r = await client.get(f"{API}/portal/fees/offline-payments/{sub['id']}/slip", headers=parent)
    assert r.status_code == 200


# --- Portal reads ------------------------------------------------------------------------------


async def test_portal_account_payments_receipt_ownership(client, factory, headers_for) -> None:
    s = await build(client, factory)
    p = (
        await collect(
            client,
            s.headers,
            s.student.id,
            [{"line_id": line_ids(s.invoice)[0], "amount": "10.00"}],
        )
    ).json()
    pupil = await _portal(factory, s.student, "student")
    r = await client.get(f"{API}/portal/fees/students/{s.student.id}/account", headers=pupil)
    assert r.status_code == 200
    assert r.json()["total_balance"] == "1490.00"
    r = await client.get(f"{API}/portal/fees/students/{s.student.id}/payments", headers=pupil)
    assert r.json()["items"][0]["receipt_no"] == p["receipt_no"]
    r = await client.get(
        f"{API}/portal/fees/payments/{p['id']}/receipt", params={"format": "html"}, headers=pupil
    )
    assert r.status_code == 200
    other = await factory.student()
    intruder = await _portal(factory, other, "student")
    assert (
        await client.get(f"{API}/portal/fees/students/{s.student.id}/account", headers=intruder)
    ).status_code == 404
    assert (
        await client.get(f"{API}/portal/fees/students/{s.student.id}/payments", headers=intruder)
    ).status_code == 404
    r = await client.get(
        f"{API}/portal/fees/payments/{p['id']}/receipt", params={"format": "html"}, headers=intruder
    )
    assert r.status_code == 404
    other_parent = await _portal(factory, other)
    assert (
        await client.get(f"{API}/portal/fees/students/{s.student.id}/account", headers=other_parent)
    ).status_code == 404
    staff = await headers_for("collect_fees:view")
    assert (
        await client.get(f"{API}/portal/fees/students/{s.student.id}/account", headers=staff)
    ).status_code == 403


# --- Reminders ---------------------------------------------------------------------------------


async def test_reminder_rules_and_run(
    client, factory, db, headers_for, email_outbox, sms_outbox
) -> None:
    due = date.today() + timedelta(days=3)
    s = await build(client, factory, due=due)
    await factory.guardian(
        children=[s.student], guardian_email="mum@example.com", guardian_phone="+15550001"
    )
    viewer = await headers_for("fees_reminder:view")
    rules = {
        "rules": [
            {"kind": "before", "days": 3, "send_email": True, "send_sms": True},
            {"kind": "after", "days": 2},
        ]
    }
    assert (
        await client.put(f"{API}/fee-reminders/rules", json=rules, headers=viewer)
    ).status_code == 403
    r = await client.put(f"{API}/fee-reminders/rules", json=rules, headers=s.headers)
    assert r.status_code == 200
    assert len(r.json()) == 2
    dup = {"rules": [rules["rules"][0], rules["rules"][0]]}
    assert (
        await client.put(f"{API}/fee-reminders/rules", json=dup, headers=s.headers)
    ).status_code == 422
    assert len((await client.get(f"{API}/fee-reminders/rules", headers=viewer)).json()) == 2
    # reminders go through notify("fee_due_reminder"): SMS is off by default for this event
    admin = auth_headers(await factory.user(superadmin=True))
    r = await client.put(
        f"{API}/communications/events/fee_due_reminder/settings",
        json={"sms_enabled": True},
        headers=admin,
    )
    assert r.status_code == 200, r.text
    r = await client.post(f"{API}/fee-reminders/run", headers=s.headers)
    assert r.status_code == 200, r.text
    assert r.json()["lines"] == 2
    assert r.json()["emails"] >= 1
    assert r.json()["sms"] >= 1
    assert any("mum@example.com" in m.to for m in email_outbox)
    assert any("1500.00" in m.body and "Fee reminder" in m.body for m in sms_outbox)
    assert any(m.subject.startswith("Fee reminder") for m in email_outbox)
    # idempotent: a second run the same day (or an ARQ retry) sends nothing
    queue = InlineQueue()
    result = await run_reminders(db, queue, date.today())
    assert result.lines == 0
    assert queue.executed == []
