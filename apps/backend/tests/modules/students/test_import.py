"""CSV import: template, validation report, all-or-nothing, duplicates, siblings, logins."""

from __future__ import annotations

import csv
import io

import httpx

from app.modules.students.import_service import COLUMNS
from app.modules.students.models import StudentCategory
from tests.factories import Factory

API = "/api/v1"


def _csv(rows: list[dict[str, str]], columns: tuple[str, ...] | list[str] = COLUMNS) -> bytes:
    buffer = io.StringIO()
    writer = csv.DictWriter(buffer, fieldnames=list(columns), lineterminator="\n")
    writer.writeheader()
    for row in rows:
        writer.writerow({c: row.get(c, "") for c in columns})
    return buffer.getvalue().encode()


def _row(adm: str, **extra: str) -> dict[str, str]:
    return {
        "admission_no": adm,
        "first_name": f"Kid {adm}",
        "gender": "male",
        "date_of_birth": "2014-02-03",
        "guardian_name": f"Parent {adm}",
        **extra,
    }


async def _post(client, headers, path, content: bytes, cs_id: int, **form: str):
    return await client.post(
        f"{API}/students/{path}",
        headers=headers,
        data={"class_section_id": str(cs_id), **form},
        files={"file": ("students.csv", content, "text/csv")},
    )


async def test_template(client: httpx.AsyncClient, superadmin_headers, headers_for):
    response = await client.get(f"{API}/students/import/template", headers=superadmin_headers)
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/csv")
    header = response.text.splitlines()[0].split(",")
    assert header == list(COLUMNS)
    nobody = await headers_for()
    assert (await client.get(f"{API}/students/import/template", headers=nobody)).status_code == 403


async def test_validate_reports_row_errors(
    client: httpx.AsyncClient, factory: Factory, superadmin_headers
):
    cs = await factory.class_section("I1")
    await factory.student(admission_no="EXIST-1")
    content = _csv(
        [
            _row("N-1", roll_no="1"),
            _row("N-1"),  # duplicate in file
            _row("EXIST-1"),  # duplicate in DB
            _row("N-3", gender="robot", date_of_birth="01/02/2014"),
            _row("N-4", category="Unknown cat", roll_no="1"),
            {
                "admission_no": "N-5",
                "first_name": "No guardian",
                "gender": "female",
                "date_of_birth": "2014-01-01",
            },
        ]
    )
    response = await _post(client, superadmin_headers, "import/validate", content, cs.id)
    assert response.status_code == 200, response.text
    report = response.json()
    assert report["total_rows"] == 6
    assert report["valid_rows"] == 1, report["errors"]
    problems = {(e["row"], e["column"]) for e in report["errors"]}
    assert (3, "admission_no") in problems
    assert (4, "admission_no") in problems
    assert (5, "gender") in problems
    assert (5, "date_of_birth") in problems
    assert (6, "category") in problems
    assert (7, "guardian_name") in problems
    assert report["committed"] is False


async def test_bad_files(client: httpx.AsyncClient, factory: Factory, superadmin_headers):
    cs = await factory.class_section("I2")
    unknown = _csv([_row("X-1")], columns=[*COLUMNS[:5], "password"])
    response = await _post(client, superadmin_headers, "import/validate", unknown, cs.id)
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "invalid_header"
    missing = _csv([{"admission_no": "X"}], columns=["admission_no"])
    assert (
        await _post(client, superadmin_headers, "import/validate", missing, cs.id)
    ).status_code == 422
    binary = await _post(client, superadmin_headers, "import/validate", b"\xff\xfe\x00bad", cs.id)
    assert binary.status_code == 422
    assert binary.json()["error"]["code"] == "file_rejected"
    empty = await _post(client, superadmin_headers, "import/validate", b"", cs.id)
    assert empty.status_code == 422
    bad_cs = await _post(client, superadmin_headers, "import/validate", _csv([_row("Y")]), 9999999)
    assert bad_cs.status_code == 422


async def test_all_or_nothing_and_partial_import(
    client: httpx.AsyncClient, factory: Factory, superadmin_headers
):
    cs = await factory.class_section("I3")
    content = _csv([_row("OK-1", roll_no="1"), _row("OK-2", gender="?")])
    strict = await _post(client, superadmin_headers, "import", content, cs.id)
    assert strict.status_code == 200
    assert strict.json()["committed"] is False
    listed = await client.get(
        f"{API}/students", headers=superadmin_headers, params={"class_section_id": cs.id}
    )
    assert listed.json()["total"] == 0

    partial = await _post(
        client, superadmin_headers, "import", content, cs.id, all_or_nothing="false"
    )
    report = partial.json()
    assert report["committed"] is True
    assert report["created"] == 1
    assert [e["row"] for e in report["errors"]] == [3]
    listed = await client.get(
        f"{API}/students", headers=superadmin_headers, params={"class_section_id": cs.id}
    )
    assert [s["admission_no"] for s in listed.json()["items"]] == ["OK-1"]
    assert listed.json()["items"][0]["roll_no"] == "1"

    # re-importing the same file now reports the duplicate admission number
    again = await _post(client, superadmin_headers, "import/validate", content, cs.id)
    assert any(e["column"] == "admission_no" and e["row"] == 2 for e in again.json()["errors"])


async def test_import_with_names_siblings_auto_numbers_and_logins(
    client: httpx.AsyncClient, factory: Factory, superadmin_headers
):
    cs = await factory.class_section("I4")
    factory.db.add(StudentCategory(name="General"))
    await factory.db.flush()
    await client.put(
        f"{API}/students/settings",
        headers=superadmin_headers,
        json={
            "auto_admission_no": True,
            "admission_no_prefix": "IMP",
            "admission_no_digits": 3,
            "admission_no_next": 1,
        },
    )
    content = _csv(
        [
            _row("FAM-1", category="general", is_rte="yes", guardian_email="fam@example.com"),
            _row("", first_name="Younger", sibling_admission_no="fam-1"),
        ]
    )
    response = await _post(
        client, superadmin_headers, "import", content, cs.id, create_logins="true"
    )
    report = response.json()
    assert report["committed"] is True, report
    assert report["created"] == 2
    names = sorted(s["name"].split(" ")[0] for s in report["created_students"])
    assert names == ["FAM-1", "IMP001"]
    # 2 student logins + 1 parent login (siblings share the family)
    kinds = sorted(c["kind"] for c in report["credentials"])
    assert kinds == ["parent", "student", "student"]

    listed = await client.get(
        f"{API}/students", headers=superadmin_headers, params={"class_section_id": cs.id}
    )
    items = {s["admission_no"]: s for s in listed.json()["items"]}
    assert items["FAM-1"]["category"] == "General"
    first = await client.get(f"{API}/students/{items['FAM-1']['id']}", headers=superadmin_headers)
    assert first.json()["is_rte"] is True
    assert len(first.json()["guardian"]["children"]) == 2


async def test_import_permissions(client: httpx.AsyncClient, factory: Factory, headers_for):
    cs = await factory.class_section("I5")
    viewer = await headers_for("student_import:view")
    denied = await _post(client, viewer, "import", _csv([_row("P-1")]), cs.id)
    assert denied.status_code == 403
