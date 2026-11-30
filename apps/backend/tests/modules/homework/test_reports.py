"""Homework evaluation report (JSON + CSV) and the rate calculation."""

from __future__ import annotations

import csv
import io
from decimal import Decimal
from typing import Any

import httpx
import pytest

from app.modules.homework.common import rate
from tests.modules.homework.helpers import School
from tests.modules.homework.test_homework import create

API = "/api/v1/homework/reports/evaluation"


@pytest.mark.parametrize(
    ("part", "whole", "expected"),
    [
        (0, 0, "0.00"),
        (1, 3, "33.33"),
        (2, 3, "66.67"),
        (1, 8, "12.50"),
        (5, 5, "100.00"),
    ],
)
def test_rate(part: int, whole: int, expected: str) -> None:
    assert rate(part, whole) == Decimal(expected)


async def test_report_json_and_csv(
    client: httpx.AsyncClient, school: School, superadmin_headers: dict, headers_for: Any
) -> None:
    hw = await create(client, superadmin_headers, school, title="=cmd|' /C calc'!A0")
    await client.put(
        f"/api/v1/portal/students/{school.kid.id}/homework/{hw['id']}/submission",
        headers=school.pupil,
        json={"message": "done"},
    )
    viewer = await headers_for("homework_evaluation_report:view")
    assert (await client.get(API, headers=await headers_for("homework:view"))).status_code == 403
    report = await client.get(API, headers=viewer, params={"class_section_id": school.cs.id})
    assert report.status_code == 200, report.text
    body = report.json()
    row = next(r for r in body["rows"] if r["homework_id"] == hw["id"])
    assert (row["students"], row["submitted"], row["pending"], row["submission_rate"]) == (
        2,
        1,
        1,
        "50.00",
    )
    assert body["totals"]["homework"] == len(body["rows"])

    exported = await client.get(
        API, headers=viewer, params={"class_section_id": school.cs.id, "format": "csv"}
    )
    assert exported.status_code == 200
    assert exported.headers["content-type"].startswith("text/csv")
    assert "attachment" in exported.headers["content-disposition"]
    rows = list(csv.reader(io.StringIO(exported.text)))
    assert rows[0][0] == "Homework"
    assert rows[1][0].startswith("'=")  # formula injection neutralised

    detail = await client.get(f"{API}/{hw['id']}", headers=viewer)
    states = {r["student_id"]: r["state"] for r in detail.json()["rows"]}
    assert states == {school.kid.id: "submitted", school.classmate.id: "pending"}
    detail_csv = await client.get(f"{API}/{hw['id']}", headers=viewer, params={"format": "csv"})
    assert detail_csv.status_code == 200
    assert len(list(csv.reader(io.StringIO(detail_csv.text)))) == 3
    bad = await client.get(
        API,
        headers=viewer,
        params={"date_from": "2030-01-02", "date_to": "2030-01-01"},
    )
    assert bad.status_code == 422
    assert (await client.get(f"{API}/999999", headers=viewer)).status_code == 404
