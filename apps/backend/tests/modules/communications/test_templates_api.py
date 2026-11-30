from __future__ import annotations

import httpx

from tests.factories import Factory

BASE = "/api/v1/communications"


async def _audit(client, headers, entity_type, entity_id):
    response = await client.get(
        "/api/v1/audit-logs",
        headers=headers,
        params={"entity_type": entity_type, "entity_id": str(entity_id)},
    )
    return response.json()["items"]


async def test_list_events_with_defaults(client: httpx.AsyncClient, headers_for):
    headers = await headers_for("notification_setting:view")
    response = await client.get(f"{BASE}/events", headers=headers)
    assert response.status_code == 200
    events = {e["key"]: e for e in response.json()}
    assert {
        "student_admission", "login_credential", "fee_due_reminder", "fee_payment_received",
        "exam_result_published", "absent_student", "leave_status", "password_reset",
        "homework_assigned", "notice_published", "birthday",
    } <= set(events)  # fmt: skip
    fee = events["fee_due_reminder"]
    assert "amount_due" in fee["variables"]
    assert "school_name" in fee["variables"]
    assert fee["sample"]["amount_due"] == "1250.00"
    assert fee["settings"]["email_enabled"] is True
    assert fee["settings"]["sms_enabled"] is False


async def test_events_permission_denied(client: httpx.AsyncClient, headers_for):
    response = await client.get(f"{BASE}/events", headers=await headers_for())
    assert response.status_code == 403
    assert response.json()["error"]["code"] == "permission_denied"


async def test_update_event_settings_audited(
    client: httpx.AsyncClient, headers_for, superadmin_headers
):
    view_only = await headers_for("notification_setting:view")
    body = {"sms_enabled": True, "send_to_student": False}
    denied = await client.put(f"{BASE}/events/fee_due_reminder/settings", json=body,
                              headers=view_only)  # fmt: skip
    assert denied.status_code == 403
    headers = await headers_for("notification_setting:view", "notification_setting:edit")
    response = await client.put(
        f"{BASE}/events/fee_due_reminder/settings", json=body, headers=headers
    )
    assert response.status_code == 200, response.text
    settings = response.json()["settings"]
    assert settings["sms_enabled"] is True
    assert settings["send_to_student"] is False
    assert settings["email_enabled"] is True  # untouched default kept
    logs = await _audit(client, superadmin_headers, "notification_setting", "fee_due_reminder")
    assert logs
    assert logs[0]["changes"]["sms_enabled"] == {"from": False, "to": True}

    unknown = await client.put(f"{BASE}/events/nope/settings", json=body, headers=headers)
    assert unknown.status_code == 404
    invalid = await client.put(
        f"{BASE}/events/fee_due_reminder/settings", json={"sms_enabled": "maybe"}, headers=headers
    )
    assert invalid.status_code == 422


async def test_event_templates_customise_and_reset(
    client: httpx.AsyncClient, headers_for, superadmin_headers
):
    headers = await headers_for("email_template:view", "email_template:edit")
    listing = await client.get(f"{BASE}/templates/events", params={"channel": "email"},
                               headers=headers)  # fmt: skip
    assert listing.status_code == 200
    fee = next(t for t in listing.json() if t["event_key"] == "fee_due_reminder")
    assert fee["is_default"] is True
    assert fee["id"] is None

    url = f"{BASE}/templates/events/fee_due_reminder/email"
    update = await client.put(
        url,
        json={"subject": "Due: {{ fee_name }}", "body": "<p>Pay {{ amount_due }}</p>"},
        headers=headers,
    )
    assert update.status_code == 200, update.text
    assert update.json()["is_default"] is False
    assert update.json()["subject"] == "Due: {{ fee_name }}"
    assert await _audit(client, superadmin_headers, "email_template", "fee_due_reminder")

    bad = await client.put(url, json={"subject": "x", "body": "{{ password }}"}, headers=headers)
    assert bad.status_code == 422
    assert bad.json()["error"]["code"] == "unknown_template_variables"
    syntax = await client.put(url, json={"subject": "x", "body": "{% if %}"}, headers=headers)
    assert syntax.json()["error"]["code"] == "template_syntax_error"
    no_subject = await client.put(url, json={"body": "hi"}, headers=headers)
    assert no_subject.status_code == 422

    reset = await client.delete(url, headers=headers)
    assert reset.status_code == 200
    assert reset.json()["is_default"] is True
    got = await client.get(url, headers=headers)
    assert got.json()["subject"] == "Fee reminder: {{ fee_name }}"


async def test_template_channel_permissions(client: httpx.AsyncClient, headers_for):
    email_only = await headers_for("email_template:view", "email_template:edit")
    sms = await client.get(f"{BASE}/templates/events", params={"channel": "sms"},
                           headers=email_only)  # fmt: skip
    assert sms.status_code == 403
    put = await client.put(
        f"{BASE}/templates/events/birthday/sms", json={"body": "Hi"}, headers=email_only
    )
    assert put.status_code == 403
    view_only = await headers_for("sms_template:view")
    put = await client.put(
        f"{BASE}/templates/events/birthday/sms", json={"body": "Hi"}, headers=view_only
    )
    assert put.status_code == 403


async def test_custom_template_crud(client: httpx.AsyncClient, headers_for, superadmin_headers):
    headers = await headers_for(
        "sms_template:view", "sms_template:add", "sms_template:edit", "sms_template:delete"
    )
    created = await client.post(
        f"{BASE}/templates",
        json={"channel": "sms", "name": "Holiday", "body": "School closed. {{ school_name }}"},
        headers=headers,
    )
    assert created.status_code == 201, created.text
    tid = created.json()["id"]
    assert created.json()["subject"] is None
    listing = await client.get(f"{BASE}/templates", params={"channel": "sms", "q": "holi"},
                               headers=headers)  # fmt: skip
    assert [t["id"] for t in listing.json()["items"]] == [tid]
    patched = await client.patch(f"{BASE}/templates/{tid}", json={"name": "Holiday notice"},
                                 headers=headers)  # fmt: skip
    assert patched.json()["name"] == "Holiday notice"
    bad = await client.patch(f"{BASE}/templates/{tid}", json={"body": "{{ student_name }}"},
                             headers=headers)  # fmt: skip
    assert bad.status_code == 422  # custom templates only know the global variables
    assert (await client.delete(f"{BASE}/templates/{tid}", headers=headers)).status_code == 204
    assert (await client.get(f"{BASE}/templates/{tid}", headers=headers)).status_code == 404
    assert await _audit(client, superadmin_headers, "sms_template", tid)

    no_add = await headers_for("sms_template:view")
    denied = await client.post(
        f"{BASE}/templates", json={"channel": "sms", "name": "X1", "body": "b"}, headers=no_add
    )
    assert denied.status_code == 403
    invalid = await client.post(
        f"{BASE}/templates", json={"channel": "fax", "name": "X1", "body": "b"}, headers=headers
    )
    assert invalid.status_code == 422


async def test_preview_uses_sample_data_and_escapes(client: httpx.AsyncClient, headers_for):
    headers = await headers_for("email_template:view")
    response = await client.post(
        f"{BASE}/templates/preview",
        json={
            "channel": "email",
            "event_key": "fee_due_reminder",
            "subject": "Due {{ fee_name }}",
            "body": "<p>{{ student_name }} owes {{ amount_due }}</p><script>x()</script>",
            "context": {"student_name": "<b>Bob</b>"},
        },
        headers=headers,
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["subject"] == "Due Term 1 tuition"
    assert body["html"] == "<p>&lt;b&gt;Bob&lt;/b&gt; owes 1250.00</p>"
    assert body["text"] == "<b>Bob</b> owes 1250.00"

    sms = await client.post(
        f"{BASE}/templates/preview",
        json={"channel": "sms", "event_key": "birthday", "body": "Hi {{ first_name }}! " * 25},
        headers=await headers_for("sms_template:view"),
    )
    assert sms.json()["sms_segments"] == 2
    assert sms.json()["html"] is None

    unknown = await client.post(
        f"{BASE}/templates/preview",
        json={"channel": "sms", "body": "{{ secret }}"},
        headers=headers,
    )
    assert unknown.status_code == 422
    denied = await client.post(
        f"{BASE}/templates/preview", json={"channel": "sms", "body": "x"},
        headers=await headers_for(),
    )  # fmt: skip
    assert denied.status_code == 403


async def test_custom_template_listing_allowed_for_composers(
    client: httpx.AsyncClient, headers_for, factory: Factory
):
    composer = await headers_for("email:view", "email:add")
    response = await client.get(f"{BASE}/templates", params={"channel": "email"}, headers=composer)
    assert response.status_code == 200
    sms = await client.get(f"{BASE}/templates", params={"channel": "sms"}, headers=composer)
    assert sms.status_code == 403
