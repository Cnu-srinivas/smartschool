"""Alumni events: CRUD, photos and notifications."""

from __future__ import annotations

from datetime import date, timedelta

import httpx

from app.modules.core_students.models import EnrollmentStatus
from tests.core.test_storage import PNG_BYTES
from tests.factories import Factory
from tests.modules.alumni.conftest import API, alumnus

URL = f"{API}/alumni/events"
PERMS = ("alumni_event:view", "alumni_event:add", "alumni_event:edit", "alumni_event:delete")


async def test_event_crud_and_photos(client: httpx.AsyncClient, headers_for, superadmin_headers):
    headers = await headers_for(*PERMS)
    today = date.today()
    response = await client.post(
        URL,
        json={
            "title": "Alumni meet",
            "event_date": (today + timedelta(days=30)).isoformat(),
            "venue": "Auditorium",
            "description_html": '<p>Join us!</p><script>alert(1)</script><img src=x onerror="y">',
        },
        headers=headers,
    )
    assert response.status_code == 201, response.text
    event = response.json()
    assert event["description_html"] == '<p>Join us!</p><img src="x">'
    assert event["audience"] == "all"
    past = await client.post(
        URL,
        json={"title": "Reunion 2020", "event_date": "2020-01-10", "end_date": "2020-01-11"},
        headers=headers,
    )
    assert past.status_code == 201

    upcoming = await client.get(URL, headers=headers, params={"when": "upcoming"})
    assert [e["id"] for e in upcoming.json()["items"]] == [event["id"]]
    old = await client.get(URL, headers=headers, params={"when": "past", "q": "reunion"})
    assert [e["id"] for e in old.json()["items"]] == [past.json()["id"]]

    bad_dates = await client.post(
        URL,
        json={"title": "X", "event_date": "2026-05-02", "end_date": "2026-05-01"},
        headers=headers,
    )
    assert bad_dates.status_code == 422
    bad_class = await client.post(
        URL, json={"title": "X", "event_date": "2026-05-02", "class_id": 999999}, headers=headers
    )
    assert bad_class.status_code == 422
    bad_patch = await client.patch(
        f"{URL}/{event['id']}", json={"end_date": "2000-01-01"}, headers=headers
    )
    assert bad_patch.status_code == 422

    patched = await client.patch(
        f"{URL}/{event['id']}", json={"venue": "Main hall", "is_active": False}, headers=headers
    )
    assert patched.json()["venue"] == "Main hall"

    photo = await client.post(
        f"{URL}/{event['id']}/photos",
        files={"file": ("p.png", PNG_BYTES, "image/png")},
        data={"caption": "Stage"},
        headers=headers,
    )
    assert photo.status_code == 201, photo.text
    photos = photo.json()["photos"]
    assert photos[0]["caption"] == "Stage"
    assert photos[0]["url"].startswith("http://testserver/")
    removed = await client.delete(f"{URL}/{event['id']}/photos/{photos[0]['id']}", headers=headers)
    assert removed.json()["photos"] == []
    missing_photo = await client.delete(f"{URL}/{event['id']}/photos/999999", headers=headers)
    assert missing_photo.status_code == 404

    viewer = await headers_for("alumni_event:view")
    assert (await client.get(f"{URL}/{event['id']}", headers=viewer)).status_code == 200
    denied = await client.post(URL, json={"title": "X", "event_date": "2026-01-01"}, headers=viewer)
    assert denied.status_code == 403
    assert (await client.delete(f"{URL}/{event['id']}", headers=viewer)).status_code == 403
    assert (await client.get(URL, headers=await headers_for("alumni:view"))).status_code == 403

    logs = await client.get(
        f"{API}/audit-logs",
        headers=superadmin_headers,
        params={"entity_type": "alumni_event", "entity_id": str(event["id"])},
    )
    assert {"create", "update", "add_photo", "remove_photo"} <= {
        e["action"] for e in logs.json()["items"]
    }
    assert (await client.delete(f"{URL}/{event['id']}", headers=headers)).status_code == 204
    assert (await client.get(f"{URL}/{event['id']}", headers=headers)).status_code == 404


async def test_notify_audience(
    client: httpx.AsyncClient, headers_for, factory: Factory, email_outbox, sms_outbox
):
    y2015 = await factory.academic_year(
        "2015-16", start_date=date(2015, 4, 1), end_date=date(2016, 3, 31)
    )
    y2014 = await factory.academic_year(
        "2014-15", start_date=date(2014, 4, 1), end_date=date(2015, 3, 31)
    )
    with_profile = await alumnus(
        factory, y2015, first_name="Ada", email="ada@old.example", mobile_no="+15550001"
    )
    await alumnus(
        factory, y2015, status=EnrollmentStatus.ALUMNI, first_name="Ben", email="ben@old.example"
    )
    await alumnus(factory, y2014, first_name="Cy", email="cy@old.example")
    await alumnus(factory, y2015, first_name="Dee")
    editor = await headers_for("alumni:edit")
    await client.put(
        f"{API}/alumni/{with_profile.id}/profile",
        json={"current_email": "ada@new.example"},
        headers=editor,
    )
    headers = await headers_for(*PERMS)
    event = (
        await client.post(
            URL,
            json={
                "title": "Class of 2016 <reunion>",
                "event_date": "2026-12-20",
                "venue": "Hall",
                "pass_out_year_id": y2015.id,
            },
            headers=headers,
        )
    ).json()
    assert event["audience"] == "filtered"
    assert event["pass_out_year"] == "2015-16"

    sent = await client.post(
        f"{URL}/{event['id']}/notify", json={"channels": ["email", "sms"]}, headers=headers
    )
    assert sent.status_code == 200, sent.text
    result = sent.json()
    assert result["recipients"] == 3
    assert result["queued"] == 3  # 2 emails + 1 SMS (Ada has a phone)
    assert result["skipped"] == 3  # Dee: no email, no phone; Ben: no phone
    recipients = sorted(m.to[0] for m in email_outbox)
    assert recipients == ["ada@new.example", "ben@old.example"]
    assert "cy@old.example" not in recipients
    assert all("&lt;reunion&gt;" in (m.html_body or "") for m in email_outbox)
    assert [m.to for m in sms_outbox] == ["+15550001"]

    again = await client.post(
        f"{URL}/{event['id']}/notify", json={"channels": ["email"]}, headers=headers
    )
    assert again.json()["duplicates"] == 3  # Ada, Ben and the skipped log for Dee
    assert len(email_outbox) == 2
    resend = await client.post(
        f"{URL}/{event['id']}/notify", json={"channels": ["email"], "resend": True}, headers=headers
    )
    assert resend.json()["queued"] == 2
    assert len(email_outbox) == 4
    detail = await client.get(f"{URL}/{event['id']}", headers=headers)
    assert detail.json()["notification_round"] == 2
    assert detail.json()["notified_at"] is not None

    invalid = await client.post(
        f"{URL}/{event['id']}/notify", json={"channels": ["fax"]}, headers=headers
    )
    assert invalid.status_code == 422
    viewer = await headers_for("alumni_event:view")
    denied = await client.post(
        f"{URL}/{event['id']}/notify", json={"channels": ["email"]}, headers=viewer
    )
    assert denied.status_code == 403
    await client.patch(f"{URL}/{event['id']}", json={"is_active": False}, headers=headers)
    inactive = await client.post(
        f"{URL}/{event['id']}/notify", json={"channels": ["email"]}, headers=headers
    )
    assert inactive.status_code == 422
    assert inactive.json()["error"]["code"] == "event_inactive"
