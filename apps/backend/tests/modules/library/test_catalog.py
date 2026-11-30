"""Books, copies, lookup and CSV import."""

from __future__ import annotations

from typing import Any

from httpx import AsyncClient

from tests.modules.library.conftest import API, LibFactory

BOOKS = f"{API}/library/books"


async def test_create_book_with_generated_copies(client: AsyncClient, headers_for: Any) -> None:
    headers = await headers_for("book:add", "book:view")
    r = await client.post(
        BOOKS,
        headers=headers,
        json={
            "title": "Physics I",
            "author": "R. Feynman",
            "isbn": "978-0465023820",
            "subject": "Physics",
            "price": "450.00",
            "copy_count": 3,
        },
    )
    assert r.status_code == 201, r.text
    body = r.json()
    assert body["total_copies"] == 3
    assert body["available_copies"] == 3
    numbers = [c["accession_no"] for c in body["copies"]]
    assert len(set(numbers)) == 3
    assert all(n.startswith("A") for n in numbers)
    assert body["price"] == "450.00"

    listed = await client.get(BOOKS, headers=headers, params={"q": "feynman"})
    assert listed.status_code == 200
    assert [b["id"] for b in listed.json()["items"]] == [body["id"]]
    # search by accession number finds the title too
    by_copy = await client.get(BOOKS, headers=headers, params={"q": numbers[0]})
    assert by_copy.json()["total"] == 1


async def test_create_book_explicit_accessions_and_conflicts(
    client: AsyncClient, headers_for: Any, lib: LibFactory
) -> None:
    headers = await headers_for("book:add")
    _, copies = await lib.book(isbn="1234567890")
    dup_isbn = await client.post(BOOKS, headers=headers, json={"title": "X", "isbn": "1234567890"})
    assert dup_isbn.status_code == 409
    assert dup_isbn.json()["error"]["code"] == "isbn_taken"

    taken = await client.post(
        BOOKS,
        headers=headers,
        json={"title": "Y", "accession_numbers": [copies[0].accession_no.lower()]},
    )
    assert taken.status_code == 409
    assert taken.json()["error"]["code"] == "accession_taken"

    ok = await client.post(
        BOOKS, headers=headers, json={"title": "Z", "accession_numbers": ["ZZ-1", "ZZ-2"]}
    )
    assert ok.status_code == 201
    assert sorted(c["accession_no"] for c in ok.json()["copies"]) == ["ZZ-1", "ZZ-2"]


async def test_book_validation_and_permissions(client: AsyncClient, headers_for: Any) -> None:
    viewer = await headers_for("book:view")
    denied = await client.post(BOOKS, headers=viewer, json={"title": "Nope"})
    assert denied.status_code == 403
    assert denied.json()["error"]["code"] == "permission_denied"
    nobody = await headers_for()
    assert (await client.get(BOOKS, headers=nobody)).status_code == 403

    adder = await headers_for("book:add")
    bad = await client.post(BOOKS, headers=adder, json={"title": "", "price": "-1"})
    assert bad.status_code == 422
    assert bad.json()["error"]["code"] == "validation_error"
    mismatch = await client.post(
        BOOKS, headers=adder, json={"title": "T", "copy_count": 3, "accession_numbers": ["Q-1"]}
    )
    assert mismatch.status_code == 422
    sort = await client.get(BOOKS, headers=await headers_for("book:view"), params={"sort": "x"})
    assert sort.status_code == 422


async def test_update_and_delete_book(
    client: AsyncClient, headers_for: Any, superadmin_headers: dict[str, str], lib: LibFactory
) -> None:
    book, copies = await lib.book(copies=2)
    editor = await headers_for("book:edit")
    r = await client.patch(
        f"{BOOKS}/{book.id}", headers=editor, json={"rack_no": "R-9", "subject": "History"}
    )
    assert r.status_code == 200
    assert r.json()["rack_no"] == "R-9"

    member = await lib.student_member()
    await lib.loan(member, copies[0])
    deleter = await headers_for("book:delete")
    blocked = await client.delete(f"{BOOKS}/{book.id}", headers=deleter)
    assert blocked.status_code == 409
    assert blocked.json()["error"]["code"] == "book_on_loan"

    other, _ = await lib.book()
    gone = await client.delete(f"{BOOKS}/{other.id}", headers=deleter)
    assert gone.status_code == 204
    missing = await client.get(f"{BOOKS}/{other.id}", headers=await headers_for("book:view"))
    assert missing.status_code == 404

    logs = await client.get(
        f"{API}/audit-logs",
        headers=superadmin_headers,
        params={"entity_type": "library_book", "entity_id": str(book.id)},
    )
    assert logs.json()["total"] >= 1


async def test_copies_add_edit_delete(
    client: AsyncClient, headers_for: Any, lib: LibFactory
) -> None:
    book, copies = await lib.book(copies=1)
    headers = await headers_for("book:add", "book:edit", "book:delete", "book:view")
    added = await client.post(
        f"{BOOKS}/{book.id}/copies",
        headers=headers,
        json={"count": 1, "accession_numbers": ["NEW-1"], "barcode": "BC-1"},
    )
    assert added.status_code == 201, added.text
    new_copy = added.json()[0]
    assert new_copy["accession_no"] == "NEW-1"
    assert new_copy["barcode"] == "BC-1"

    dup_barcode = await client.post(
        f"{BOOKS}/{book.id}/copies", headers=headers, json={"count": 1, "barcode": "bc-1"}
    )
    assert dup_barcode.status_code == 409

    damaged = await client.patch(
        f"{API}/library/copies/{new_copy['id']}", headers=headers, json={"status": "damaged"}
    )
    assert damaged.status_code == 200
    assert damaged.json()["status"] == "damaged"
    issued_status = await client.patch(
        f"{API}/library/copies/{new_copy['id']}", headers=headers, json={"status": "issued"}
    )
    assert issued_status.status_code == 422

    # A copy with loan history cannot be deleted; one without can.
    member = await lib.student_member()
    await lib.loan(member, copies[0])
    on_loan = await client.patch(
        f"{API}/library/copies/{copies[0].id}", headers=headers, json={"status": "withdrawn"}
    )
    assert on_loan.status_code == 409
    assert on_loan.json()["error"]["code"] == "copy_on_loan"
    history = await client.delete(f"{API}/library/copies/{copies[0].id}", headers=headers)
    assert history.status_code == 409
    assert history.json()["error"]["code"] == "copy_has_history"
    ok = await client.delete(f"{API}/library/copies/{new_copy['id']}", headers=headers)
    assert ok.status_code == 204

    detail = await client.get(f"{BOOKS}/{book.id}", headers=headers)
    copy_rows = detail.json()["copies"]
    assert len(copy_rows) == 1
    assert copy_rows[0]["has_history"] is True
    assert copy_rows[0]["current_loan"]["member_id"] == member.id


async def test_lookup_copy(client: AsyncClient, headers_for: Any, lib: LibFactory) -> None:
    book, copies = await lib.book(rack_no="R-1")
    headers = await headers_for("book_issue_return:view")
    r = await client.get(
        f"{API}/library/copies/lookup",
        headers=headers,
        params={"code": copies[0].accession_no.lower()},
    )
    assert r.status_code == 200
    assert r.json()["book_id"] == book.id
    assert r.json()["status"] == "available"
    missing = await client.get(
        f"{API}/library/copies/lookup", headers=headers, params={"code": "nope"}
    )
    assert missing.status_code == 404
    denied = await client.get(
        f"{API}/library/copies/lookup", headers=await headers_for(), params={"code": "x"}
    )
    assert denied.status_code == 403


async def test_subjects(client: AsyncClient, headers_for: Any, lib: LibFactory) -> None:
    await lib.book(subject="Zoology")
    r = await client.get(f"{BOOKS}/subjects", headers=await headers_for("book:view"))
    assert r.status_code == 200
    assert "Zoology" in r.json()


# --- CSV import -------------------------------------------------------------------------------


def _csv(*lines: str) -> dict[str, Any]:
    return {"file": ("books.csv", ("\n".join(lines) + "\n").encode(), "text/csv")}


HEADER = "title,author,isbn,price,acquired_on,copies,accession_numbers,is_active"


async def test_import_template(client: AsyncClient, headers_for: Any) -> None:
    r = await client.get(f"{BOOKS}/import/template", headers=await headers_for("book_import:view"))
    assert r.status_code == 200
    assert "attachment" in r.headers["content-disposition"]
    assert r.text.lstrip("﻿").startswith("title,author")
    denied = await client.get(f"{BOOKS}/import/template", headers=await headers_for("book:view"))
    assert denied.status_code == 403


async def test_import_reports_errors_and_creates_nothing(
    client: AsyncClient, headers_for: Any, lib: LibFactory
) -> None:
    await lib.book(isbn="1111111111")
    headers = await headers_for("book_import:add")
    r = await client.post(
        f"{BOOKS}/import",
        headers=headers,
        files=_csv(
            HEADER,
            "Good,Ann,,10.00,2025-01-05,2,,",
            ",NoTitle,,,,1,,",
            "Bad price,X,,abc,,1,,",
            "Dup isbn,Y,1111111111,,,,,",
            "Bad date,Z,,,05/01/2025,1,,",
            "Mismatch,Q,,,,3,M-1;M-2,",
        ),
    )
    assert r.status_code == 200, r.text
    report = r.json()
    assert report["created"] == 0
    assert report["total_rows"] == 6
    assert report["valid_rows"] == 1
    fields = {(e["row"], e["field"]) for e in report["errors"]}
    assert (1, "is_active") in fields  # unknown column is reported, never written
    assert (3, "title") in fields
    assert (4, "price") in fields
    assert (5, "isbn") in fields
    assert (6, "acquired_on") in fields
    assert (7, "copies") in fields


async def test_import_success_and_dry_run(client: AsyncClient, headers_for: Any) -> None:
    headers = await headers_for("book_import:add", "book:view")
    lines = (HEADER.replace(",is_active", ""), "Alpha,A,,5.50,2025-02-01,2,", "Beta,B,,,,,B-1;B-2")
    dry = await client.post(
        f"{BOOKS}/import", headers=headers, files=_csv(*lines), data={"dry_run": "true"}
    )
    assert dry.status_code == 200
    assert dry.json()["created"] == 0
    assert dry.json()["valid_rows"] == 2
    real = await client.post(f"{BOOKS}/import", headers=headers, files=_csv(*lines))
    assert real.status_code == 200
    body = real.json()
    assert body["created"] == 2
    assert body["copies_created"] == 4
    assert not body["errors"]
    listed = await client.get(BOOKS, headers=headers, params={"q": "Beta"})
    assert listed.json()["items"][0]["total_copies"] == 2


async def test_import_rejects_bad_files(client: AsyncClient, headers_for: Any) -> None:
    headers = await headers_for("book_import:add")
    wrong = await client.post(
        f"{BOOKS}/import",
        headers=headers,
        files={"file": ("books.txt", b"title\nA\n", "text/plain")},
    )
    assert wrong.status_code == 422
    assert wrong.json()["error"]["code"] == "file_rejected"
    no_title = await client.post(f"{BOOKS}/import", headers=headers, files=_csv("author", "A"))
    assert no_title.status_code == 422
    assert no_title.json()["error"]["code"] == "invalid_csv"
    denied = await client.post(
        f"{BOOKS}/import", headers=await headers_for("book_import:view"), files=_csv("title", "A")
    )
    assert denied.status_code == 403
