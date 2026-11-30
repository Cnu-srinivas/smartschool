"""Unit tests for the pure result-computation engine (no database)."""

from __future__ import annotations

from decimal import Decimal as D  # noqa: N817

import pytest

from app.modules.exams.computation import (
    FAIL,
    INCOMPLETE,
    PASS,
    Band,
    ExamRules,
    MarkEntry,
    StudentResult,
    SubjectSpec,
    assign_ranks,
    band_for,
    compute_student,
    consolidate,
    division_for,
    rank_key,
    validate_bands,
    validate_weights,
)
from app.modules.exams.models import AbsentPolicy, ExamType, MarkStatus, RankMethod

SCALE = (
    Band(D("0.00"), D("32.99"), "F", D("0.00")),
    Band(D("33.00"), D("59.99"), "C", D("2.00")),
    Band(D("60.00"), D("79.99"), "B", D("3.00")),
    Band(D("80.00"), D("100.00"), "A", D("4.00")),
)
MATH = SubjectSpec(1, 101, "Maths", D("100"), D("33"), D("4"))
SCI = SubjectSpec(2, 102, "Science", D("50"), D("17"), D("2"))


def present(marks: str) -> MarkEntry:
    return MarkEntry(MarkStatus.PRESENT, D(marks))


ABSENT = MarkEntry(MarkStatus.ABSENT)
EXEMPT = MarkEntry(MarkStatus.EXEMPT)


# --- Grade scale ----------------------------------------------------------------------------


def test_valid_scale_has_no_problems():
    assert validate_bands(SCALE, require_points=True) == []


@pytest.mark.parametrize(
    ("bands", "problem"),
    [
        ((), "At least one band"),
        ((Band(D("1"), D("100"), "A"),), "start at 0"),
        ((Band(D("0"), D("99.99"), "A"),), "end at 100"),
        ((Band(D("0"), D("50"), "B"), Band(D("50"), D("100"), "A")), "overlap"),
        ((Band(D("0"), D("49.98"), "B"), Band(D("50"), D("100"), "A")), "Gap"),
        ((Band(D("0"), D("50"), "A"), Band(D("50.01"), D("100"), "a")), "unique"),
        ((Band(D("0"), D("100.001"), "A"),), "2 decimals"),
        ((Band(D("60"), D("40"), "A"),), "must not exceed"),
    ],
)
def test_invalid_scales(bands, problem):
    assert any(problem in p for p in validate_bands(bands))


def test_gpa_scale_requires_points():
    bands = (Band(D("0"), D("100"), "A"),)
    assert validate_bands(bands) == []
    assert validate_bands(bands, require_points=True)


@pytest.mark.parametrize(
    ("value", "grade"),
    [
        ("0", "F"),
        ("32.99", "F"),
        ("32.994", "F"),  # rounds to 32.99
        ("32.995", "C"),  # rounds half-up to 33.00
        ("33.00", "C"),
        ("59.99", "C"),
        ("60", "B"),
        ("79.99", "B"),
        ("80", "A"),
        ("100", "A"),
    ],
)
def test_grade_boundaries_are_inclusive(value, grade):
    band = band_for(SCALE, D(value))
    assert band is not None
    assert band.grade == grade


def test_no_band_outside_range():
    assert band_for(SCALE, D("100.01")) is None
    assert band_for(SCALE, None) is None
    assert band_for((), D("50")) is None


# --- Marks / pass rules ---------------------------------------------------------------------


def test_marks_type_totals_percentage_and_grade():
    rules = ExamRules(ExamType.MARKS, SCALE)
    r = compute_student(rules, [MATH, SCI], {1: present("66"), 2: present("40")})
    assert (r.total_obtained, r.total_max) == (D("106.00"), D("150.00"))
    assert r.percentage == D("70.67")
    assert r.grade == "B"
    assert r.status == PASS
    assert r.subjects[1].percentage == D("80.00")
    assert r.subjects[1].grade == "A"


def test_subject_below_pass_marks_fails_even_with_good_total():
    rules = ExamRules(ExamType.MARKS, SCALE)
    r = compute_student(rules, [MATH, SCI], {1: present("100"), 2: present("16.99")})
    assert r.status == FAIL
    assert r.failed_subjects == [2]
    exactly = compute_student(rules, [MATH, SCI], {1: present("33"), 2: present("17")})
    assert exactly.status == PASS  # pass marks are inclusive


def test_overall_pass_percent_boundary():
    rules = ExamRules(ExamType.MARKS, SCALE, overall_pass_percent=D("40"))
    just_below = compute_student(rules, [MATH], {1: present("39.99")})
    assert just_below.status == FAIL
    at = compute_student(rules, [MATH], {1: present("40")})
    assert at.status == PASS


def test_grade_only_uses_same_maths():
    rules = ExamRules(ExamType.GRADE_ONLY, SCALE)
    r = compute_student(rules, [MATH], {1: present("32.99")})
    assert (r.grade, r.status) == ("F", FAIL)
    r2 = compute_student(rules, [MATH], {1: present("33")})
    assert (r2.grade, r2.status) == ("C", PASS)


def test_average_type_ignores_subject_pass_marks():
    rules = ExamRules(ExamType.AVERAGE, SCALE, overall_pass_percent=D("50"))
    r = compute_student(rules, [MATH, SCI], {1: present("90"), 2: present("5")})
    assert r.percentage == D("63.33")
    assert r.status == PASS
    assert r.failed_subjects == [2]  # reported, but not deciding
    below = compute_student(rules, [MATH, SCI], {1: present("60"), 2: present("14.99")})
    assert below.percentage == D("49.99")
    assert below.status == FAIL


def test_average_without_threshold_is_fail_not_crash():
    r = compute_student(ExamRules(ExamType.AVERAGE, SCALE), [MATH], {1: present("99")})
    assert r.status == FAIL


def test_gpa_weighted_by_credit_hours():
    rules = ExamRules(ExamType.GPA, SCALE)
    # Maths 85% -> A (4.0) x 4 credits, Science 64% -> B (3.0) x 2 credits
    r = compute_student(rules, [MATH, SCI], {1: present("85"), 2: present("32")})
    assert r.gpa == D("3.67")  # (16 + 6) / 6 = 3.666.. -> 3.67
    assert r.status == PASS


def test_gpa_without_credit_hours_is_none():
    rules = ExamRules(ExamType.GPA, SCALE)
    no_credit = SubjectSpec(3, 103, "Art", D("100"), D("33"), D("0"))
    r = compute_student(rules, [no_credit], {3: present("90")})
    assert r.gpa is None


# --- Absent / exempt / missing --------------------------------------------------------------


def test_absent_counts_as_zero_and_fails_by_default():
    rules = ExamRules(ExamType.MARKS, SCALE)
    r = compute_student(rules, [MATH, SCI], {1: present("90"), 2: ABSENT})
    assert r.total_max == D("150.00")
    assert r.percentage == D("60.00")
    assert r.status == FAIL
    assert r.subjects[1].marks == D("0")
    assert r.subjects[1].status == "absent"


def test_absent_excluded_by_policy():
    rules = ExamRules(ExamType.MARKS, SCALE, absent_policy=AbsentPolicy.EXCLUDE)
    r = compute_student(rules, [MATH, SCI], {1: present("90"), 2: ABSENT})
    assert r.total_max == D("100.00")
    assert r.percentage == D("90.00")
    assert r.status == PASS


def test_exempt_is_excluded_from_totals_and_credits():
    rules = ExamRules(ExamType.GPA, SCALE)
    r = compute_student(rules, [MATH, SCI], {1: present("85"), 2: EXEMPT})
    assert r.total_max == D("100.00")
    assert r.gpa == D("4.00")
    assert r.status == PASS


def test_missing_mark_makes_result_incomplete():
    rules = ExamRules(ExamType.MARKS, SCALE)
    r = compute_student(rules, [MATH, SCI], {1: present("85")})
    assert r.status == INCOMPLETE
    all_exempt = compute_student(rules, [MATH], {1: EXEMPT})
    assert all_exempt.status == INCOMPLETE
    assert all_exempt.percentage is None


# --- Ranks ----------------------------------------------------------------------------------


def _result(key: int, percentage: str, status: str = PASS, gpa: str | None = None) -> StudentResult:
    return StudentResult(
        key=key,
        subjects=[],
        total_obtained=D(0),
        total_max=D(0),
        percentage=D(percentage),
        grade=None,
        grade_point=None,
        gpa=D(gpa) if gpa else None,
        status=status,
    )


def test_competition_ranking_with_ties():
    rows = [_result(1, "90"), _result(2, "95"), _result(3, "90"), _result(4, "80")]
    assign_ranks(rows, RankMethod.COMPETITION, rank_key(ExamType.MARKS))
    assert {r.key: r.rank for r in rows} == {2: 1, 1: 2, 3: 2, 4: 4}


def test_dense_ranking_with_ties():
    rows = [_result(1, "90"), _result(2, "95"), _result(3, "90"), _result(4, "80")]
    assign_ranks(rows, RankMethod.DENSE, rank_key(ExamType.MARKS))
    assert {r.key: r.rank for r in rows} == {2: 1, 1: 2, 3: 2, 4: 3}


def test_leading_ties_competition_1_1_3():
    rows = [_result(1, "90"), _result(2, "90"), _result(3, "70")]
    assign_ranks(rows, RankMethod.COMPETITION, rank_key(ExamType.MARKS))
    assert [r.rank for r in rows] == [1, 1, 3]


def test_failed_students_rank_after_passed_and_incomplete_unranked():
    rows = [
        _result(1, "95", FAIL),
        _result(2, "60", PASS),
        _result(3, "50", PASS),
        _result(4, "99", INCOMPLETE),
        _result(5, "95", FAIL),
    ]
    assign_ranks(rows, RankMethod.COMPETITION, rank_key(ExamType.MARKS))
    assert {r.key: r.rank for r in rows} == {2: 1, 3: 2, 1: 3, 5: 3, 4: None}
    assign_ranks(rows, RankMethod.DENSE, rank_key(ExamType.MARKS))
    assert {r.key: r.rank for r in rows} == {2: 1, 3: 2, 1: 3, 5: 3, 4: None}


def test_gpa_exams_rank_by_gpa_not_percentage():
    rows = [_result(1, "90", gpa="3.50"), _result(2, "85", gpa="3.80")]
    assign_ranks(rows, RankMethod.COMPETITION, rank_key(ExamType.GPA))
    assert {r.key: r.rank for r in rows} == {2: 1, 1: 2}


# --- Consolidation --------------------------------------------------------------------------


def test_weights_validation():
    assert validate_weights([D("40"), D("60")]) == []
    assert validate_weights([D("100")])
    assert validate_weights([D("40"), D("50")])
    assert validate_weights([D("0"), D("100")])


def test_weighted_consolidation():
    rules = ExamRules(ExamType.MARKS, SCALE)
    term1 = compute_student(rules, [MATH], {1: present("50")})
    final = compute_student(rules, [MATH], {1: present("80")})
    c = consolidate(ExamType.MARKS, SCALE, [D("40"), D("60")], [term1, final])
    assert c.percentage == D("68.00")  # 50*0.4 + 80*0.6
    assert c.grade == "B"
    assert c.status == PASS
    assert [(s.subject_id, s.percentage) for s in c.subjects] == [(101, D("68.00"))]


def test_consolidation_fail_and_incomplete():
    rules = ExamRules(ExamType.MARKS, SCALE)
    good = compute_student(rules, [MATH], {1: present("90")})
    bad = compute_student(rules, [MATH], {1: present("10")})
    c = consolidate(ExamType.MARKS, SCALE, [D("50"), D("50")], [good, bad])
    assert c.status == FAIL
    missing = consolidate(ExamType.MARKS, SCALE, [D("50"), D("50")], [good, None])
    assert missing.status == INCOMPLETE
    assert missing.percentage is None
    threshold = consolidate(
        ExamType.MARKS, SCALE, [D("50"), D("50")], [good, good], pass_percent=D("95")
    )
    assert threshold.status == FAIL


def test_average_consolidation_uses_pass_percent_only():
    rules = ExamRules(ExamType.AVERAGE, SCALE, overall_pass_percent=D("50"))
    low = compute_student(rules, [MATH], {1: present("40")})
    high = compute_student(rules, [MATH], {1: present("80")})
    c = consolidate(ExamType.AVERAGE, SCALE, [D("50"), D("50")], [low, high], pass_percent=D("55"))
    assert c.percentage == D("60.00")
    assert c.status == PASS  # the failed component does not matter for average groups


def test_gpa_consolidation_applies_weightage():
    rules = ExamRules(ExamType.GPA, SCALE)
    a = compute_student(rules, [MATH], {1: present("90")})  # 4.00
    b = compute_student(rules, [MATH], {1: present("65")})  # 3.00
    c = consolidate(ExamType.GPA, SCALE, [D("25"), D("75")], [a, b])
    assert c.gpa == D("3.25")  # legacy averaged to 3.50, ignoring weightage


def test_divisions():
    divisions = [("First", D("60"), D("100")), ("Second", D("45"), D("59.99"))]
    assert division_for(divisions, D("59.994")) == "Second"
    assert division_for(divisions, D("60")) == "First"
    assert division_for(divisions, D("10")) is None
    assert division_for(divisions, None) is None
