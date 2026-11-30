from __future__ import annotations

from decimal import Decimal
from typing import Any

import httpx
import pytest
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.pdf import render_html
from app.modules.exams import results_service
from app.modules.exams.models import ExamMark
from app.modules.users.models import UserType
from tests.factories import Factory, auth_headers
from tests.modules.exams.conftest import Scenario, build, enter, ok


async def _marks(db: AsyncSession) -> int:
    return int((await db.execute(select(func.count()).select_from(ExamMark))).scalar_one())


@pytest.fixture
def rendered(monkeypatch: pytest.MonkeyPatch) -> list[tuple[str, str]]:
    """Render the Jinja template for real but skip WeasyPrint (needs system Pango)."""
    calls: list[tuple[str, str]] = []

    async def fake_render(template: str, context: dict[str, Any]) -> bytes:
        html = render_html(template, context)
        calls.append((template, html))
        return b"%PDF-1.7 fake"

    monkeypatch.setattr(results_service, "render_pdf", fake_render)
    return calls


async def test_marks_grid_validation_is_all_or_nothing(
    client: httpx.AsyncClient, scenario: Scenario, db: AsyncSession
):
    too_high = await enter(client, scenario, 1, ["40", "50.01", None])  # max 50
    assert too_high.status_code == 422
    body = too_high.json()["error"]
    assert body["code"] == "invalid_marks"
    assert body["details"]["rows"][0]["index"] == 1
    assert await _marks(db) == 0

    es = scenario.exam_students[scenario.enrollments[0].id]
    bad_absent = await client.put(
        scenario.marks_url(0),
        headers=scenario.headers,
        json={"entries": [{"exam_student_id": es, "status": "absent", "marks": "5"}]},
    )
    assert bad_absent.status_code == 422
    missing = await client.put(
        scenario.marks_url(0),
        headers=scenario.headers,
        json={"entries": [{"exam_student_id": es, "status": "present"}]},
    )
    assert missing.status_code == 422
    negative = await client.put(
        scenario.marks_url(0),
        headers=scenario.headers,
        json={"entries": [{"exam_student_id": es, "marks": "-1"}]},
    )
    assert negative.status_code == 422
    foreign = await client.put(
        scenario.marks_url(0),
        headers=scenario.headers,
        json={"entries": [{"exam_student_id": 999999, "marks": "1"}]},
    )
    assert foreign.status_code == 422

    saved = await ok(await enter(client, scenario, 0, ["90", "absent", "exempt"]))
    assert saved["saved"] == 3
    statuses = [r["status"] for r in saved["grid"]["rows"]]
    assert statuses == ["present", "absent", "exempt"]
    again = await ok(await enter(client, scenario, 0, ["91", "absent", "exempt"]))
    assert again["grid"]["rows"][0]["marks"] == "91.00"
    assert await _marks(db) == 3


async def test_marks_permissions(client: httpx.AsyncClient, scenario: Scenario, headers_for):
    viewer = await headers_for("exam_marks:view")
    assert (await client.get(scenario.marks_url(0), headers=viewer)).status_code == 200
    es = scenario.exam_students[scenario.enrollments[0].id]
    denied = await client.put(
        scenario.marks_url(0),
        headers=viewer,
        json={"entries": [{"exam_student_id": es, "marks": "1"}]},
    )
    assert denied.status_code == 403
    assert (await client.get(scenario.marks_url(0), headers=await headers_for())).status_code == 403


async def test_results_ranks_and_ties(client: httpx.AsyncClient, scenario: Scenario, headers_for):
    # Ann 80+40=120/150 (80%), Ben 80+40 (80%), Cy 30+45 -> fails maths (pass 33)
    await ok(await enter(client, scenario, 0, ["80", "80", "30"]))
    await ok(await enter(client, scenario, 1, ["40", "40", "45"]))
    viewer = await headers_for("exam_result:view")
    report = await ok(
        await client.get(
            scenario.url("/results"), headers=viewer, params={"class_section_id": scenario.cs.id}
        )
    )
    rows = {r["full_name"]: r for r in report["rows"]}
    ann, ben, cy = (rows[s.full_name] for s in scenario.students)
    assert ann["percentage"] == "80.00"
    assert ann["grade"] == "A"
    assert (ann["rank"], ben["rank"], cy["rank"]) == (1, 1, 3)
    assert cy["status"] == "fail"
    assert (report["passed"], report["failed"], report["incomplete"]) == (2, 1, 0)

    csv = await client.get(
        scenario.url("/results"),
        headers=viewer,
        params={"class_section_id": scenario.cs.id, "format": "csv"},
    )
    assert csv.headers["content-type"].startswith("text/csv")
    assert "percentage" in csv.text

    stored = await ok(
        await client.post(
            scenario.url("/ranks"),
            headers=scenario.headers,
            json={"class_section_id": scenario.cs.id},
        )
    )
    assert [r["rank"] for r in stored["rows"]] == [1, 1, 3]
    assert stored["ranks_generated_at"] is not None
    ranker = await headers_for("rank_report:view")
    report2 = await ok(
        await client.get(
            scenario.url("/rank-report"),
            headers=ranker,
            params={"class_section_id": scenario.cs.id},
        )
    )
    assert [r["rank"] for r in report2["rows"]] == [1, 1, 3]
    marks_report = await headers_for("exam_marks_report:view")
    assert (
        await client.get(
            scenario.url("/marks-report"),
            headers=marks_report,
            params={"class_section_id": scenario.cs.id},
        )
    ).status_code == 200
    assert (
        await client.post(
            scenario.url("/ranks"), headers=viewer, json={"class_section_id": scenario.cs.id}
        )
    ).status_code == 403


async def test_dense_ranking_and_incomplete(
    client: httpx.AsyncClient, factory: Factory, superadmin_headers
):
    sc = await build(
        client,
        factory,
        superadmin_headers,
        group_extra={"rank_method": "dense"},
        names=("A1", "A2", "A3", "A4"),
    )
    await ok(await enter(client, sc, 0, ["90", "90", "70", "60"]))
    await ok(await enter(client, sc, 1, ["45", "45", "35", None]))
    report = await ok(
        await client.get(
            sc.url("/results"), headers=sc.headers, params={"class_section_id": sc.cs.id}
        )
    )
    ranks = [r["rank"] for r in report["rows"]]
    assert ranks == [1, 1, 2, None]
    assert report["rows"][3]["status"] == "incomplete"


async def test_absent_policy_exclude(
    client: httpx.AsyncClient, factory: Factory, superadmin_headers
):
    sc = await build(client, factory, superadmin_headers, group_extra={"absent_policy": "exclude"})
    await ok(await enter(client, sc, 0, ["90", "absent", "90"]))
    await ok(await enter(client, sc, 1, ["absent", "45", "exempt"]))
    report = await ok(
        await client.get(
            sc.url("/results"), headers=sc.headers, params={"class_section_id": sc.cs.id}
        )
    )
    ann, ben, cy = report["rows"]
    assert (ann["total_max"], ann["percentage"], ann["status"]) == ("100.00", "90.00", "pass")
    assert (ben["total_max"], ben["percentage"]) == ("50.00", "90.00")
    assert cy["total_max"] == "100.00"


async def test_gpa_and_average_exams(
    client: httpx.AsyncClient, factory: Factory, superadmin_headers
):
    gpa = await build(client, factory, superadmin_headers, exam_type="gpa")
    await ok(await enter(client, gpa, 0, ["85", "65", "20"]))
    await ok(await enter(client, gpa, 1, ["32", "45", "20"]))
    report = await ok(
        await client.get(
            gpa.url("/results"), headers=gpa.headers, params={"class_section_id": gpa.cs.id}
        )
    )
    ann, ben, _ = report["rows"]
    assert ann["gpa"] == "3.67"  # (4*4 + 3*2) / 6
    assert ben["gpa"] == "3.33"  # (3*4 + 4*2) / 6
    assert (ann["rank"], ben["rank"]) == (1, 2)

    avg = await build(
        client, factory, superadmin_headers, exam_type="average", overall_pass_percent="50"
    )
    await ok(await enter(client, avg, 0, ["90", "40", "20"]))
    await ok(await enter(client, avg, 1, ["5", "35", "10"]))
    rows = (
        await ok(
            await client.get(
                avg.url("/results"), headers=avg.headers, params={"class_section_id": avg.cs.id}
            )
        )
    )["rows"]
    assert [(r["percentage"], r["status"]) for r in rows] == [
        ("63.33", "pass"),  # fails Science pass marks, but average passes
        ("50.00", "pass"),
        ("20.00", "fail"),
    ]


async def test_publish_locks_and_is_idempotent(
    client: httpx.AsyncClient, scenario: Scenario, headers_for
):
    await ok(await enter(client, scenario, 0, ["50", "60", "70"]))
    publisher = await headers_for("exam_publish:edit", "exam:view")
    published = await ok(await client.post(scenario.url("/publish"), headers=publisher))
    assert published["is_published"] is True
    first_at = published["published_at"]
    again = await ok(await client.post(scenario.url("/publish"), headers=publisher))
    assert again["published_at"] == first_at

    locked = await enter(client, scenario, 0, ["51", "60", "70"])
    assert locked.status_code == 409
    assert locked.json()["error"]["code"] == "exam_published"
    blocked_subject = await client.patch(
        scenario.url(f"/subjects/{scenario.papers[0]['id']}"),
        headers=scenario.headers,
        json={"room": "X"},
    )
    assert blocked_subject.status_code == 409

    await ok(await client.post(scenario.url("/unpublish"), headers=publisher))
    await ok(await enter(client, scenario, 0, ["51", "60", "70"]))
    assert (
        await client.post(scenario.url("/publish"), headers=await headers_for("exam:view"))
    ).status_code == 403


async def test_marks_csv_import(
    client: httpx.AsyncClient, scenario: Scenario, headers_for, db: AsyncSession
):
    importer = await headers_for("marks_import:view", "marks_import:add")
    url = scenario.marks_url(0) + "/import"
    template = await client.get(scenario.marks_url(0) + "/template", headers=importer)
    assert template.status_code == 200
    assert "admission_no" in template.text
    a, b, c = (s.admission_no for s in scenario.students)
    good = f"admission_no,status,marks,note\n{a},present,77.5,ok\n{b},absent,,\n{c},,33,\n"
    dry = await ok(
        await client.post(
            url,
            headers=importer,
            params={"dry_run": "true"},
            files={"file": ("marks.csv", good.encode(), "text/csv")},
        )
    )
    assert dry["errors"] == []
    assert dry["saved"] == 0
    assert len(dry["rows"]) == 3
    assert await _marks(db) == 0

    bad = f"admission_no,status,marks\n{a},present,120\nNOPE,present,1\n{b},sick,\n"
    result = await ok(
        await client.post(
            url, headers=importer, files={"file": ("m.csv", bad.encode(), "text/csv")}
        )
    )
    assert [e["line"] for e in result["errors"]] == [2, 3, 4]
    assert result["saved"] == 0
    assert await _marks(db) == 0

    saved = await ok(
        await client.post(
            url, headers=importer, files={"file": ("m.csv", good.encode(), "text/csv")}
        )
    )
    assert saved["saved"] == 3
    grid = await ok(await client.get(scenario.marks_url(0), headers=scenario.headers))
    assert grid["rows"][0]["marks"] == "77.50"

    no_header = await client.post(
        url, headers=importer, files={"file": ("m.csv", b"a,b\n1,2\n", "text/csv")}
    )
    assert no_header.status_code == 422
    viewer = await headers_for("marks_import:view")
    assert (
        await client.post(url, headers=viewer, files={"file": ("m.csv", good.encode(), "text/csv")})
    ).status_code == 403


async def test_linked_exams_consolidation(
    client: httpx.AsyncClient, scenario: Scenario, headers_for
):
    headers = scenario.headers
    final = await ok(
        await client.post(
            "/api/v1/exams",
            headers=headers,
            json={"exam_group_id": scenario.group["id"], "name": "Final"},
        ),
        201,
    )
    final_sc = Scenario(**{**scenario.__dict__, "exam": final, "papers": []})
    for paper in scenario.papers:
        final_sc.papers.append(
            await ok(
                await client.post(
                    final_sc.url("/subjects"),
                    headers=headers,
                    json={
                        "class_section_id": scenario.cs.id,
                        "subject_id": paper["subject_id"],
                        "max_marks": paper["max_marks"],
                        "pass_marks": paper["pass_marks"],
                    },
                ),
                201,
            )
        )
    await ok(
        await client.post(
            final_sc.url("/students"), headers=headers, json={"class_section_id": scenario.cs.id}
        )
    )
    final_sc.exam_students = {
        r["enrollment_id"]: r["id"]
        for r in await ok(await client.get(final_sc.url("/students"), headers=headers))
    }
    await ok(await enter(client, scenario, 0, ["50", "80", "10"]))
    await ok(await enter(client, scenario, 1, ["25", "40", "5"]))
    await ok(await enter(client, final_sc, 0, ["80", "80", "90"]))
    await ok(await enter(client, final_sc, 1, ["40", "40", None]))

    links_url = f"/api/v1/exam-groups/{scenario.group['id']}/links"
    bad = await client.put(
        links_url,
        headers=headers,
        json={
            "links": [
                {"exam_id": scenario.exam["id"], "weightage": "40"},
                {"exam_id": final["id"], "weightage": "50"},
            ]
        },
    )
    assert bad.status_code == 422
    assert bad.json()["error"]["code"] == "invalid_links"
    linker = await headers_for("link_exam:view", "link_exam:edit")
    links = await ok(
        await client.put(
            links_url,
            headers=linker,
            json={
                "links": [
                    {"exam_id": scenario.exam["id"], "weightage": "40"},
                    {"exam_id": final["id"], "weightage": "60"},
                ]
            },
        )
    )
    assert [link["weightage"] for link in links] == ["40.00", "60.00"]

    result = await ok(
        await client.get(
            f"/api/v1/exam-groups/{scenario.group['id']}/consolidated-results",
            headers=headers,
            params={"class_section_id": scenario.cs.id},
        )
    )
    rows = {r["full_name"]: r for r in result["rows"]}
    ann, ben, cy = (rows[s.full_name] for s in scenario.students)
    assert Decimal(ann["percentage"]) == Decimal("68.00")  # 50*0.4 + 80*0.6
    assert Decimal(ben["percentage"]) == Decimal("80.00")
    assert cy["status"] == "incomplete"
    assert (ben["rank"], ann["rank"], cy["rank"]) == (1, 2, None)
    maths = next(s for s in ann["subjects"] if s["subject_id"] == scenario.subjects[0].id)
    assert Decimal(maths["percentage"]) == Decimal("68.00")

    cleared = await ok(await client.put(links_url, headers=linker, json={"links": []}))
    assert cleared == []
    none = await client.get(
        f"/api/v1/exam-groups/{scenario.group['id']}/consolidated-results",
        headers=headers,
        params={"class_section_id": scenario.cs.id},
    )
    assert none.status_code == 404


async def test_pdfs(
    client: httpx.AsyncClient, scenario: Scenario, headers_for, rendered: list[tuple[str, str]]
):
    await ok(await enter(client, scenario, 0, ["50", "60", "70"]))
    await ok(await enter(client, scenario, 1, ["25", "absent", "40"]))
    printer = await headers_for("print_marksheet:view")
    params = {"class_section_id": scenario.cs.id}
    response = await client.get(scenario.url("/marksheets.pdf"), headers=printer, params=params)
    assert response.status_code == 200, response.text
    assert response.headers["content-type"] == "application/pdf"
    template, html = rendered[-1]
    assert template == "exams/marksheet.html"
    assert all(s.full_name in html for s in scenario.students)
    assert "Absent" in html

    admit = await headers_for("print_admit_card:view")
    response = await client.get(
        scenario.url("/admit-cards.pdf"),
        headers=admit,
        params={**params, "exam_student_id": scenario.exam_students[scenario.enrollments[0].id]},
    )
    assert response.status_code == 200
    template, html = rendered[-1]
    assert template == "exams/admit_card.html"
    assert response.headers["content-type"] == "application/pdf"
    assert response.headers["content-disposition"].startswith("attachment;")
    assert response.content.startswith(b"%PDF")
    assert scenario.students[0].full_name in html
    assert scenario.students[1].full_name not in html
    assert "09:30" in html

    assert (
        await client.get(scenario.url("/marksheets.pdf"), headers=admit, params=params)
    ).status_code == 403


async def test_portal_results_ownership(
    client: httpx.AsyncClient,
    scenario: Scenario,
    factory: Factory,
    rendered: list[tuple[str, str]],
):
    await ok(await enter(client, scenario, 0, ["80", "60", "70"]))
    await ok(await enter(client, scenario, 1, ["40", "30", "20"]))
    kid, other = scenario.students[0], scenario.students[1]
    family = await factory.guardian(children=[kid])
    parent = auth_headers(await factory.user(user_type=UserType.PARENT, guardian=family))
    base = f"/api/v1/portal/students/{kid.id}/exam-results"

    assert await ok(await client.get(base, headers=parent)) == []  # not published yet
    assert (await client.get(f"{base}/{scenario.exam['id']}", headers=parent)).status_code == 404

    await ok(await client.post(scenario.url("/publish"), headers=scenario.headers))
    listed = await ok(await client.get(base, headers=parent))
    assert [(e["exam_id"], e["percentage"], e["status"]) for e in listed] == [
        (scenario.exam["id"], "80.00", "pass")
    ]
    detail = await ok(await client.get(f"{base}/{scenario.exam['id']}", headers=parent))
    assert [s["marks"] for s in detail["subjects"]] == ["80.00", "40.00"]
    pdf = await client.get(f"{base}/{scenario.exam['id']}/marksheet.pdf", headers=parent)
    assert pdf.status_code == 200
    _, html = rendered[-1]
    assert kid.full_name in html
    assert other.full_name not in html  # only the child's own page

    other_url = f"/api/v1/portal/students/{other.id}/exam-results"
    assert (await client.get(other_url, headers=parent)).status_code == 404
    assert (
        await client.get(f"{other_url}/{scenario.exam['id']}/marksheet.pdf", headers=parent)
    ).status_code == 404
    pupil = auth_headers(await factory.user(user_type=UserType.STUDENT, student=other))
    assert (await client.get(base, headers=pupil)).status_code == 404
    own = await ok(await client.get(other_url, headers=pupil))
    assert own[0]["percentage"] == "60.00"
    schedule = await ok(
        await client.get(f"/api/v1/portal/students/{other.id}/exam-schedule", headers=pupil)
    )
    assert len(schedule) == 2
    assert (await client.get(base, headers=scenario.headers)).status_code == 403
