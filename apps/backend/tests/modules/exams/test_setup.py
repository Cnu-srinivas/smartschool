from __future__ import annotations

import httpx

from tests.factories import Factory
from tests.modules.exams.conftest import BANDS, Scenario, enter, ok

SCALES = "/api/v1/grading-scales"
GROUPS = "/api/v1/exam-groups"
DIVISIONS = "/api/v1/mark-divisions"


async def test_grading_scale_validation_and_crud(
    client: httpx.AsyncClient, superadmin_headers, headers_for
):
    created = await ok(
        await client.post(
            SCALES, headers=superadmin_headers, json={"name": "CBSE", "bands": BANDS}
        ),
        201,
    )
    assert [b["grade"] for b in created["bands"]] == ["F", "C", "B", "A"]
    assert created["bands"][0]["max_percent"] == "32.99"

    overlap = [*BANDS[:1], {**BANDS[1], "min_percent": "32.99"}, *BANDS[2:]]
    response = await client.post(
        SCALES, headers=superadmin_headers, json={"name": "X", "bands": overlap}
    )
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "invalid_bands"
    assert any("overlap" in p for p in response.json()["error"]["details"]["bands"])

    gap = [*BANDS[:1], {**BANDS[1], "min_percent": "34"}, *BANDS[2:]]
    response = await client.post(
        SCALES, headers=superadmin_headers, json={"name": "X", "bands": gap}
    )
    assert any("Gap" in p for p in response.json()["error"]["details"]["bands"])

    duplicate = await client.post(
        SCALES, headers=superadmin_headers, json={"name": "cbse", "bands": BANDS}
    )
    assert duplicate.status_code == 409

    two = [
        {"min_percent": "0", "max_percent": "49.99", "grade": "Fail"},
        {"min_percent": "50", "max_percent": "100", "grade": "Pass"},
    ]
    updated = await ok(
        await client.patch(
            f"{SCALES}/{created['id']}", headers=superadmin_headers, json={"bands": two}
        )
    )
    assert [b["grade"] for b in updated["bands"]] == ["Fail", "Pass"]

    viewer = await headers_for("marks_grade:view")
    assert (await client.get(SCALES, headers=viewer)).status_code == 200
    assert (
        await client.post(SCALES, headers=viewer, json={"name": "Y", "bands": BANDS})
    ).status_code == 403
    assert (await client.get(SCALES, headers=await headers_for())).status_code == 403

    assert (
        await client.delete(f"{SCALES}/{created['id']}", headers=superadmin_headers)
    ).status_code == 204


async def test_scale_in_use_cannot_be_deleted(client: httpx.AsyncClient, scenario: Scenario):
    response = await client.delete(f"{SCALES}/{scenario.scale['id']}", headers=scenario.headers)
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "in_use"


async def test_divisions(client: httpx.AsyncClient, superadmin_headers, headers_for):
    first = await ok(
        await client.post(
            DIVISIONS,
            headers=superadmin_headers,
            json={"name": "First", "min_percent": "60", "max_percent": "100"},
        ),
        201,
    )
    overlap = await client.post(
        DIVISIONS,
        headers=superadmin_headers,
        json={"name": "Second", "min_percent": "45", "max_percent": "60"},
    )
    assert overlap.status_code == 409
    assert overlap.json()["error"]["code"] == "overlapping_division"
    await ok(
        await client.post(
            DIVISIONS,
            headers=superadmin_headers,
            json={"name": "Second", "min_percent": "45", "max_percent": "59.99"},
        ),
        201,
    )
    backwards = await client.post(
        DIVISIONS,
        headers=superadmin_headers,
        json={"name": "T", "min_percent": "40", "max_percent": "30"},
    )
    assert backwards.status_code == 422
    renamed = await ok(
        await client.patch(
            f"{DIVISIONS}/{first['id']}", headers=superadmin_headers, json={"name": "Distinction"}
        )
    )
    assert renamed["name"] == "Distinction"
    assert (await client.get(DIVISIONS, headers=await headers_for())).status_code == 403
    assert (
        await client.delete(f"{DIVISIONS}/{first['id']}", headers=superadmin_headers)
    ).status_code == 204


async def test_group_rules(
    client: httpx.AsyncClient, superadmin_headers, scenario: Scenario, headers_for
):
    no_scale = await client.post(
        GROUPS, headers=superadmin_headers, json={"name": "G", "exam_type": "gpa"}
    )
    assert no_scale.json()["error"]["code"] == "scale_required"
    no_points = await ok(
        await client.post(
            SCALES,
            headers=superadmin_headers,
            json={
                "name": "NoPoints",
                "bands": [{"min_percent": "0", "max_percent": "100", "grade": "A"}],
            },
        ),
        201,
    )
    response = await client.post(
        GROUPS,
        headers=superadmin_headers,
        json={"name": "G", "exam_type": "gpa", "grading_scale_id": no_points["id"]},
    )
    assert response.json()["error"]["code"] == "scale_needs_points"
    bad_type = await client.post(
        GROUPS, headers=superadmin_headers, json={"name": "G", "exam_type": "nope"}
    )
    assert bad_type.status_code == 422
    dup = await client.post(
        GROUPS,
        headers=superadmin_headers,
        json={"name": scenario.group["name"], "exam_type": "marks"},
    )
    assert dup.status_code == 409

    listed = await ok(
        await client.get(GROUPS, headers=superadmin_headers, params={"exam_type": "marks"})
    )
    assert any(g["id"] == scenario.group["id"] and g["exam_count"] == 1 for g in listed["items"])
    in_use = await client.delete(f"{GROUPS}/{scenario.group['id']}", headers=superadmin_headers)
    assert in_use.status_code == 409
    updated = await ok(
        await client.patch(
            f"{GROUPS}/{scenario.group['id']}",
            headers=superadmin_headers,
            json={"rank_method": "dense"},
        )
    )
    assert updated["rank_method"] == "dense"
    viewer = await headers_for("exam_group:view")
    assert (
        await client.patch(f"{GROUPS}/{scenario.group['id']}", headers=viewer, json={"name": "x"})
    ).status_code == 403


async def test_exam_crud_and_average_needs_pass_percent(
    client: httpx.AsyncClient, superadmin_headers, scenario: Scenario, headers_for
):
    avg = await ok(
        await client.post(
            GROUPS, headers=superadmin_headers, json={"name": "Avg", "exam_type": "average"}
        ),
        201,
    )
    missing = await client.post(
        "/api/v1/exams", headers=superadmin_headers, json={"exam_group_id": avg["id"], "name": "T"}
    )
    assert missing.json()["error"]["code"] == "pass_percent_required"
    exam = await ok(
        await client.post(
            "/api/v1/exams",
            headers=superadmin_headers,
            json={"exam_group_id": avg["id"], "name": "T", "overall_pass_percent": "40"},
        ),
        201,
    )
    dup = await client.post(
        "/api/v1/exams",
        headers=superadmin_headers,
        json={"exam_group_id": avg["id"], "name": "t", "overall_pass_percent": "40"},
    )
    assert dup.status_code == 409
    listed = await ok(
        await client.get(
            "/api/v1/exams", headers=superadmin_headers, params={"exam_group_id": avg["id"]}
        )
    )
    assert [e["id"] for e in listed["items"]] == [exam["id"]]
    patched = await ok(
        await client.patch(
            f"/api/v1/exams/{exam['id']}", headers=superadmin_headers, json={"name": "Final"}
        )
    )
    assert patched["name"] == "Final"
    assert (
        await client.delete(f"/api/v1/exams/{exam['id']}", headers=superadmin_headers)
    ).status_code == 204
    assert (
        await client.get(f"/api/v1/exams/{exam['id']}", headers=superadmin_headers)
    ).status_code == 404
    viewer = await headers_for("exam:view")
    assert (
        await client.post(
            "/api/v1/exams", headers=viewer, json={"exam_group_id": avg["id"], "name": "Z"}
        )
    ).status_code == 403

    # An exam with marks cannot be deleted.
    await enter(client, scenario, 0, ["50", "60", "70"])
    blocked = await client.delete(scenario.url(), headers=superadmin_headers)
    assert blocked.status_code == 409


async def test_subjects_and_schedule(
    client: httpx.AsyncClient, scenario: Scenario, headers_for, factory: Factory
):
    headers = scenario.headers
    paper = scenario.papers[0]
    duplicate = await client.post(
        scenario.url("/subjects"),
        headers=headers,
        json={
            "class_section_id": scenario.cs.id,
            "subject_id": scenario.subjects[0].id,
            "max_marks": "100",
            "pass_marks": "33",
        },
    )
    assert duplicate.json()["error"]["code"] == "duplicate_subject"
    other_cs = await factory.class_section()
    bad = await client.post(
        scenario.url("/subjects"),
        headers=headers,
        json={
            "class_section_id": other_cs.id,
            "subject_id": scenario.subjects[0].id,
            "max_marks": "10",
            "pass_marks": "20",
        },
    )
    assert bad.status_code == 422

    await enter(client, scenario, 0, ["80", None, None])
    lower = await client.patch(
        scenario.url(f"/subjects/{paper['id']}"), headers=headers, json={"max_marks": "50"}
    )
    assert lower.json()["error"]["code"] == "marks_exceed_max"
    room = await ok(
        await client.patch(
            scenario.url(f"/subjects/{paper['id']}"), headers=headers, json={"room": "Hall"}
        )
    )
    assert room["room"] == "Hall"
    assert room["marks_entered"] == 1
    in_use = await client.delete(scenario.url(f"/subjects/{paper['id']}"), headers=headers)
    assert in_use.status_code == 409

    viewer = await headers_for("exam_schedule:view")
    schedule = await ok(
        await client.get(
            "/api/v1/exam-schedule", headers=viewer, params={"class_section_id": scenario.cs.id}
        )
    )
    assert {r["subject_id"] for r in schedule} == {s.id for s in scenario.subjects}
    assert schedule[0]["exam_name"] == "Term 1"
    subject_viewer = await headers_for("exam_subject:view")
    assert (
        await client.post(
            scenario.url("/subjects"),
            headers=subject_viewer,
            json={"class_section_id": 1, "subject_id": 1, "max_marks": "1", "pass_marks": "1"},
        )
    ).status_code == 403


async def test_students_assignment(
    client: httpx.AsyncClient, scenario: Scenario, factory: Factory, headers_for
):
    headers = scenario.headers
    assert len(scenario.exam_students) == 3
    again = await ok(
        await client.post(
            scenario.url("/students"), headers=headers, json={"class_section_id": scenario.cs.id}
        )
    )
    assert again == {"added": 0, "total": 3}
    outsider = await factory.enrollment(await factory.student())
    invalid = await client.post(
        scenario.url("/students"),
        headers=headers,
        json={"class_section_id": scenario.cs.id, "enrollment_ids": [outsider.id]},
    )
    assert invalid.json()["error"]["code"] == "not_enrolled"
    es = scenario.exam_students[scenario.enrollments[0].id]
    patched = await ok(
        await client.patch(
            scenario.url(f"/students/{es}"),
            headers=headers,
            json={"teacher_remark": "Excellent", "exam_roll_no": "E-1"},
        )
    )
    assert patched["teacher_remark"] == "Excellent"
    last = scenario.exam_students[scenario.enrollments[2].id]
    assert (
        await client.delete(scenario.url(f"/students/{last}"), headers=headers)
    ).status_code == 204
    await enter(client, scenario, 0, ["10", None, None])
    blocked = await client.delete(scenario.url(f"/students/{es}"), headers=headers)
    assert blocked.status_code == 409
    viewer = await headers_for("exam_student:view")
    assert (await client.get(scenario.url("/students"), headers=viewer)).status_code == 200
    assert (
        await client.post(
            scenario.url("/students"), headers=viewer, json={"class_section_id": scenario.cs.id}
        )
    ).status_code == 403


async def test_templates(client: httpx.AsyncClient, superadmin_headers, headers_for):
    admit_designer = await headers_for("design_admit_card:view", "design_admit_card:add")
    created = await ok(
        await client.post(
            "/api/v1/exam-print-templates",
            headers=admit_designer,
            json={
                "kind": "admit_card",
                "name": "Default",
                "heading": "Admit card",
                "is_default": True,
            },
        ),
        201,
    )
    assert created["is_default"] is True
    denied = await client.post(
        "/api/v1/exam-print-templates",
        headers=admit_designer,
        json={"kind": "marksheet", "name": "MS"},
    )
    assert denied.status_code == 403
    listed = await ok(await client.get("/api/v1/exam-print-templates", headers=admit_designer))
    assert [t["kind"] for t in listed] == ["admit_card"]
    second = await ok(
        await client.post(
            "/api/v1/exam-print-templates",
            headers=superadmin_headers,
            json={"kind": "admit_card", "name": "Alt", "is_default": True},
        ),
        201,
    )
    templates = await ok(
        await client.get("/api/v1/exam-print-templates", headers=superadmin_headers)
    )
    defaults = [t["id"] for t in templates if t["is_default"]]
    assert defaults == [second["id"]]
    assert (
        await client.delete(f"/api/v1/exam-print-templates/{created['id']}", headers=admit_designer)
    ).status_code == 403
    assert (
        await client.delete(
            f"/api/v1/exam-print-templates/{created['id']}", headers=superadmin_headers
        )
    ).status_code == 204
    assert (
        await client.get("/api/v1/exam-print-templates", headers=await headers_for())
    ).status_code == 403


async def test_lookups(client: httpx.AsyncClient, scenario: Scenario, headers_for):
    viewer = await headers_for("exam:view")
    options = await ok(await client.get("/api/v1/exam-lookups/class-sections", headers=viewer))
    assert any(o["id"] == scenario.cs.id for o in options)
    subjects = await ok(await client.get("/api/v1/exam-lookups/subjects", headers=viewer))
    assert {s.id for s in scenario.subjects} <= {o["id"] for o in subjects}
    assert (
        await client.get("/api/v1/exam-lookups/subjects", headers=await headers_for())
    ).status_code == 403
