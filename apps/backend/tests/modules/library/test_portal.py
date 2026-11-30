"""Portal library endpoints: ownership, feature toggles and availability-only catalogue."""

from __future__ import annotations

from decimal import Decimal
from typing import Any

from httpx import AsyncClient
from sqlalchemy import select

from app.modules.library.models import LibraryFine, LibraryFineReason
from app.modules.settings.models import SchoolSettings
from app.modules.users.models import UserType
from tests.factories import Factory, auth_headers
from tests.modules.library.conftest import API, LibFactory

PORTAL = f"{API}/portal/library"


async def _family(factory: Factory) -> dict[str, Any]:
    kid = await factory.student(first_name="Kid")
    other = await factory.student(first_name="Other")
    family = await factory.guardian(children=[kid])
    parent = await factory.user(user_type=UserType.PARENT, guardian=family)
    pupil = await factory.user(user_type=UserType.STUDENT, student=kid)
    return {"kid": kid, "other": other, "parent": parent, "pupil": pupil}


async def test_summary_loans_and_fines(
    client: AsyncClient, factory: Factory, lib: LibFactory, db: Any
) -> None:
    people = await _family(factory)
    await lib.policy(fine_per_day="0.50", max_books=4)
    member = await lib.student_member(people["kid"], card_no="KID-1")
    _, copies = await lib.book(title="Portal Book", copies=2)
    overdue = await lib.loan(member, copies[0], issued_days_ago=12, due_days_ago=2)
    closed = await lib.loan(member, copies[1], issued_days_ago=30, due_days_ago=20)
    returned = await client.post(
        f"{API}/library/loans/{closed.id}/return",
        headers=auth_headers(await factory.user(superadmin=True)),
        json={},
    )
    assert returned.status_code == 200
    db.add(
        LibraryFine(
            loan_id=overdue.id, member_id=member.id, reason=LibraryFineReason.DAMAGED,
            amount=Decimal("2.00"),
        )
    )  # fmt: skip
    await db.flush()

    for user in (people["parent"], people["pupil"]):
        headers = auth_headers(user)
        summary = await client.get(f"{PORTAL}/students/{people['kid'].id}/summary", headers=headers)
        assert summary.status_code == 200, summary.text
        body = summary.json()
        assert body["is_member"] is True
        assert body["card_no"] == "KID-1"
        assert body["max_books"] == 4
        assert body["open_loans"] == 1
        assert body["overdue_loans"] == 1
        # 20 days late at 0.50 = 10.00 (returned) + 2.00 damage
        assert body["unpaid_fines"] == "12.00"

        current = await client.get(f"{PORTAL}/students/{people['kid'].id}/loans", headers=headers)
        items = current.json()["items"]
        assert [i["id"] for i in items] == [overdue.id]
        assert items[0]["days_overdue"] == 2
        assert items[0]["fine_estimate"] == "1.00"
        everything = await client.get(
            f"{PORTAL}/students/{people['kid'].id}/loans",
            headers=headers,
            params={"scope": "all"},
        )
        assert everything.json()["total"] == 2

        fines = await client.get(f"{PORTAL}/students/{people['kid'].id}/fines", headers=headers)
        assert sorted(f["reason"] for f in fines.json()["items"]) == ["damaged", "overdue"]


async def test_ownership_and_access(
    client: AsyncClient, factory: Factory, headers_for: Any
) -> None:
    people = await _family(factory)
    for user in (people["parent"], people["pupil"]):
        headers = auth_headers(user)
        for path in ("summary", "loans", "fines"):
            r = await client.get(f"{PORTAL}/students/{people['other'].id}/{path}", headers=headers)
            assert r.status_code == 404, path
            assert r.json()["error"]["code"] == "not_found"
    not_member = await client.get(
        f"{PORTAL}/students/{people['kid'].id}/summary", headers=auth_headers(people["pupil"])
    )
    assert not_member.status_code == 200
    assert not_member.json() == {
        **not_member.json(),
        "is_member": False,
    }
    staff = await headers_for("book:view")
    assert (await client.get(f"{PORTAL}/catalog", headers=staff)).status_code == 403
    assert (
        await client.get(
            f"{PORTAL}/catalog", headers=auth_headers(people["pupil"]), params={"scope": "x"}
        )
    ).status_code == 200


async def test_catalog_shows_availability_only(
    client: AsyncClient, factory: Factory, lib: LibFactory
) -> None:
    people = await _family(factory)
    _, copies = await lib.book(title="Catalogue Gem", copies=2, author="Ana")
    await lib.book(title="Catalogue Hidden", is_active=False)
    member = await lib.student_member()
    await lib.loan(member, copies[0])
    r = await client.get(
        f"{PORTAL}/catalog", headers=auth_headers(people["parent"]), params={"q": "catalogue"}
    )
    assert r.status_code == 200
    items = r.json()["items"]
    assert [i["title"] for i in items] == ["Catalogue Gem"]
    assert items[0]["available_copies"] == 1
    assert items[0]["total_copies"] == 2
    assert set(items[0]) == {
        "id", "title", "author", "publisher", "isbn", "subject", "rack_no", "total_copies",
        "available_copies",
    }  # fmt: skip
    only = await client.get(
        f"{PORTAL}/catalog",
        headers=auth_headers(people["parent"]),
        params={"q": "catalogue", "available_only": "true"},
    )
    assert only.json()["total"] == 1


async def test_portal_feature_toggle(client: AsyncClient, factory: Factory, db: Any) -> None:
    people = await _family(factory)
    row = (await db.execute(select(SchoolSettings))).scalar_one()
    row.parent_portal = {**(row.parent_portal or {}), "library": False}
    await db.flush()
    off = await client.get(
        f"{PORTAL}/students/{people['kid'].id}/summary", headers=auth_headers(people["parent"])
    )
    assert off.status_code == 403
    assert off.json()["error"]["code"] == "feature_disabled"
    still_on = await client.get(
        f"{PORTAL}/students/{people['kid'].id}/summary", headers=auth_headers(people["pupil"])
    )
    assert still_on.status_code == 200
    row.modules = {**(row.modules or {}), "library": False}
    await db.flush()
    module_off = await client.get(f"{PORTAL}/catalog", headers=auth_headers(people["pupil"]))
    assert module_off.status_code == 403
    assert module_off.json()["error"]["code"] == "module_disabled"
