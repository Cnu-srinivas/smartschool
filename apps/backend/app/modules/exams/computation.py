"""Exam result computation: pure functions, no database, no HTTP.

Every screen, report, marksheet and portal page uses these functions, so the rules exist in
exactly one place (legacy computed results in ~6 views that disagreed with each other).

Definitions (per student, per exam)
-----------------------------------
Rounding: every percentage / GPA is rounded half-up to 2 decimals, and the rounded value is
the one displayed, compared with pass percentages and looked up in the grade scale.

Per subject (``SubjectSpec`` + ``MarkEntry``):
- ``present``: counted; ``percentage = marks / max_marks * 100``; passed iff
  ``marks >= pass_marks``.
- ``exempt``: not counted (excluded from totals, credit hours and pass rules).
- ``absent`` with ``AbsentPolicy.FAIL`` (default): counted as 0 marks, subject failed.
- ``absent`` with ``AbsentPolicy.EXCLUDE``: treated like ``exempt``.
- no entry at all: ``missing`` -> the whole result is ``incomplete``.
- subject grade / grade point: the band containing the subject percentage (if a scale is set).

Overall: ``total_obtained`` / ``total_max`` sum the counted subjects;
``percentage = total_obtained / total_max * 100``; ``grade`` = band of the percentage;
``gpa`` (GPA exams) = ``sum(grade_point * credit_hours) / sum(credit_hours)`` over counted
subjects with credit hours > 0 (``None`` when there are none).

Status by exam type:
- ``marks`` and ``grade_only`` (same maths; grade_only UIs hide the numbers): pass iff every
  counted subject passed AND (``overall_pass_percent`` unset OR percentage >= it).
- ``gpa``: same pass rule as marks; ranked by GPA instead of percentage.
- ``average``: pass iff percentage >= ``overall_pass_percent`` (required for this type);
  subject pass marks are reported but do not decide the result.
- ``incomplete`` if any subject is missing or no subject is counted.

Ranks (``assign_ranks``): only complete results are ranked. Passed students are ranked before
failed ones; inside each group students are ordered by the rank key (GPA for GPA exams, else
percentage) descending. Ties share a rank: competition ranking ``1, 1, 3`` (default) or dense
ranking ``1, 1, 2``. The failed group continues the numbering after the passed group.

Consolidation of linked exams (``consolidate``): weightages sum to 100.
``percentage = sum(exam_percentage * weight) / 100`` (same for GPA); grade from the scale;
status: ``incomplete`` if any linked exam result is missing/incomplete, otherwise pass iff
(for non-average types) every linked exam passed AND (``consolidated_pass_percent`` unset OR
percentage >= it). For ``average`` groups only the percentage rule applies (falling back to
"every linked exam passed" when no consolidated pass percent is set). Per-subject weighted
percentages are given for subjects counted in every linked exam.
"""

from __future__ import annotations

import itertools
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from decimal import ROUND_HALF_UP, Decimal

from app.modules.exams.models import AbsentPolicy, ExamType, MarkStatus, RankMethod

HUNDRED = Decimal(100)
STEP = Decimal("0.01")
ZERO = Decimal(0)

PASS, FAIL, INCOMPLETE = "pass", "fail", "incomplete"


def q2(value: Decimal) -> Decimal:
    return value.quantize(STEP, rounding=ROUND_HALF_UP)


def pct(obtained: Decimal, maximum: Decimal) -> Decimal | None:
    if maximum <= 0:
        return None
    return q2(obtained * HUNDRED / maximum)


# --- Grade scale -----------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Band:
    min_percent: Decimal
    max_percent: Decimal
    grade: str
    grade_point: Decimal | None = None
    remark: str | None = None


def validate_bands(bands: Sequence[Band], *, require_points: bool = False) -> list[str]:
    """Return human-readable problems (empty list = valid).

    Rules: at least one band; bounds within 0..100 with 2 decimals and min <= max; sorted by
    ``min_percent`` the first starts at 0, the last ends at 100 and each band starts exactly
    0.01 above the previous band's max (no gap, no overlap); grades are unique.
    """
    problems: list[str] = []
    if not bands:
        return ["At least one band is required"]
    for b in bands:
        for value in (b.min_percent, b.max_percent):
            if value != value.quantize(STEP):
                problems.append(f"{b.grade}: percentages may have at most 2 decimals")
            if value < 0 or value > HUNDRED:
                problems.append(f"{b.grade}: percentages must be between 0 and 100")
        if b.min_percent > b.max_percent:
            problems.append(f"{b.grade}: min_percent must not exceed max_percent")
        if require_points and b.grade_point is None:
            problems.append(f"{b.grade}: grade_point is required for GPA scales")
    grades = [b.grade.strip().lower() for b in bands]
    if len(grades) != len(set(grades)):
        problems.append("Grades must be unique within a scale")
    ordered = sorted(bands, key=lambda b: b.min_percent)
    if ordered[0].min_percent != ZERO:
        problems.append("The lowest band must start at 0")
    if ordered[-1].max_percent != HUNDRED:
        problems.append("The highest band must end at 100")
    for prev, cur in itertools.pairwise(ordered):
        expected = prev.max_percent + STEP
        if cur.min_percent < expected:
            problems.append(f"{prev.grade} and {cur.grade} overlap")
        elif cur.min_percent > expected:
            problems.append(
                f"Gap between {prev.grade} (up to {prev.max_percent}) and {cur.grade} "
                f"(from {cur.min_percent})"
            )
    return problems


def band_for(bands: Sequence[Band], percentage: Decimal | None) -> Band | None:
    """The band with ``min_percent <= q2(percentage) <= max_percent``."""
    if percentage is None or not bands:
        return None
    value = q2(percentage)
    for band in bands:
        if band.min_percent <= value <= band.max_percent:
            return band
    return None


# --- Inputs / outputs ------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class SubjectSpec:
    exam_subject_id: int
    subject_id: int
    name: str
    max_marks: Decimal
    pass_marks: Decimal
    credit_hours: Decimal = ZERO


@dataclass(frozen=True, slots=True)
class MarkEntry:
    status: MarkStatus
    marks: Decimal | None = None


@dataclass(frozen=True, slots=True)
class ExamRules:
    exam_type: ExamType
    bands: tuple[Band, ...] = ()
    overall_pass_percent: Decimal | None = None
    absent_policy: AbsentPolicy = AbsentPolicy.FAIL
    rank_method: RankMethod = RankMethod.COMPETITION


@dataclass(slots=True)
class SubjectResult:
    exam_subject_id: int
    subject_id: int
    name: str
    status: str  # present | absent | exempt | missing
    marks: Decimal | None
    max_marks: Decimal
    pass_marks: Decimal
    credit_hours: Decimal
    counted: bool
    percentage: Decimal | None = None
    grade: str | None = None
    grade_point: Decimal | None = None
    passed: bool | None = None


@dataclass(slots=True)
class StudentResult:
    key: int
    subjects: list[SubjectResult]
    total_obtained: Decimal
    total_max: Decimal
    percentage: Decimal | None
    grade: str | None
    grade_point: Decimal | None
    gpa: Decimal | None
    status: str
    failed_subjects: list[int] = field(default_factory=list)
    rank: int | None = None

    @property
    def is_complete(self) -> bool:
        return self.status != INCOMPLETE


# --- Per-student computation -----------------------------------------------------------------


def compute_subject(rules: ExamRules, spec: SubjectSpec, entry: MarkEntry | None) -> SubjectResult:
    result = SubjectResult(
        exam_subject_id=spec.exam_subject_id,
        subject_id=spec.subject_id,
        name=spec.name,
        status="missing" if entry is None else entry.status.value,
        marks=None,
        max_marks=spec.max_marks,
        pass_marks=spec.pass_marks,
        credit_hours=spec.credit_hours,
        counted=False,
    )
    if entry is None or entry.status is MarkStatus.EXEMPT:
        return result
    if entry.status is MarkStatus.ABSENT:
        if rules.absent_policy is AbsentPolicy.EXCLUDE:
            return result
        marks = ZERO
    else:
        if entry.marks is None:  # guarded by the DB check; treat as missing
            result.status = "missing"
            return result
        marks = entry.marks
    result.marks = marks
    result.counted = True
    result.percentage = pct(marks, spec.max_marks)
    result.passed = entry.status is MarkStatus.PRESENT and marks >= spec.pass_marks
    band = band_for(rules.bands, result.percentage)
    if band is not None:
        result.grade = band.grade
        result.grade_point = band.grade_point
    return result


def compute_student(
    rules: ExamRules,
    subjects: Sequence[SubjectSpec],
    entries: Mapping[int, MarkEntry],
    *,
    key: int = 0,
) -> StudentResult:
    results = [compute_subject(rules, s, entries.get(s.exam_subject_id)) for s in subjects]
    counted = [r for r in results if r.counted]
    obtained = sum((r.marks or ZERO for r in counted), ZERO)
    maximum = sum((r.max_marks for r in counted), ZERO)
    percentage = pct(obtained, maximum)
    band = band_for(rules.bands, percentage)

    gpa: Decimal | None = None
    if rules.exam_type is ExamType.GPA:
        credited = [r for r in counted if r.credit_hours > 0]
        credits = sum((r.credit_hours for r in credited), ZERO)
        if credits > 0:
            quality = sum(((r.grade_point or ZERO) * r.credit_hours for r in credited), ZERO)
            gpa = q2(quality / credits)

    failed = [r.exam_subject_id for r in counted if r.passed is False]
    if any(r.status == "missing" for r in results) or not counted:
        status = INCOMPLETE
    elif rules.exam_type is ExamType.AVERAGE:
        threshold = rules.overall_pass_percent
        status = (
            PASS
            if threshold is not None and percentage is not None and percentage >= threshold
            else FAIL
        )
    else:
        overall_ok = rules.overall_pass_percent is None or (
            percentage is not None and percentage >= rules.overall_pass_percent
        )
        status = PASS if not failed and overall_ok else FAIL

    return StudentResult(
        key=key,
        subjects=results,
        total_obtained=q2(obtained),
        total_max=q2(maximum),
        percentage=percentage,
        grade=band.grade if band else None,
        grade_point=band.grade_point if band else None,
        gpa=gpa,
        status=status,
        failed_subjects=failed,
    )


def rank_key(exam_type: ExamType) -> Callable[[StudentResult], Decimal]:
    if exam_type is ExamType.GPA:
        return lambda r: r.gpa if r.gpa is not None else Decimal(-1)
    return lambda r: r.percentage if r.percentage is not None else Decimal(-1)


def assign_ranks(
    results: Iterable[StudentResult],
    method: RankMethod,
    key: Callable[[StudentResult], Decimal],
) -> None:
    """Set ``rank`` in place (see module docstring). Incomplete results get ``None``."""
    items = list(results)
    for r in items:
        r.rank = None
    complete = [r for r in items if r.is_complete]
    groups = [
        sorted((r for r in complete if r.status == PASS), key=key, reverse=True),
        sorted((r for r in complete if r.status == FAIL), key=key, reverse=True),
    ]
    position = 0  # results ranked so far (competition)
    last_rank = 0  # highest rank handed out (dense)
    for group in groups:
        previous: Decimal | None = None
        group_rank = 0
        for index, r in enumerate(group):
            value = key(r)
            if previous is None or value != previous:
                group_rank = (
                    position + index + 1 if method is RankMethod.COMPETITION else last_rank + 1
                )
                last_rank = group_rank
            r.rank = group_rank
            previous = value
        position += len(group)


# --- Consolidation -----------------------------------------------------------------------------


@dataclass(slots=True)
class ConsolidatedSubject:
    subject_id: int
    name: str
    percentage: Decimal | None
    grade: str | None


@dataclass(slots=True)
class ConsolidatedResult:
    key: int
    components: list[StudentResult | None]
    percentage: Decimal | None
    gpa: Decimal | None
    grade: str | None
    grade_point: Decimal | None
    status: str
    subjects: list[ConsolidatedSubject]
    rank: int | None = None

    @property
    def is_complete(self) -> bool:
        return self.status != INCOMPLETE


def validate_weights(weights: Sequence[Decimal]) -> list[str]:
    problems = []
    if len(weights) < 2:
        problems.append("Link at least two exams")
    if any(w <= 0 or w > HUNDRED for w in weights):
        problems.append("Each weightage must be greater than 0 and at most 100")
    if sum(weights, ZERO) != HUNDRED:
        problems.append("Weightages must add up to exactly 100")
    return problems


def consolidate(
    exam_type: ExamType,
    bands: Sequence[Band],
    weights: Sequence[Decimal],
    components: Sequence[StudentResult | None],
    *,
    pass_percent: Decimal | None = None,
    key: int = 0,
) -> ConsolidatedResult:
    subjects = _consolidated_subjects(bands, weights, components)
    if any(c is None or not c.is_complete for c in components):
        return ConsolidatedResult(
            key, list(components), None, None, None, None, INCOMPLETE, subjects
        )
    done = [c for c in components if c is not None]
    percentage = q2(
        sum(((c.percentage or ZERO) * w for c, w in zip(done, weights, strict=True)), ZERO)
        / HUNDRED
    )
    gpa: Decimal | None = None
    if exam_type is ExamType.GPA and all(c.gpa is not None for c in done):
        gpa = q2(
            sum(((c.gpa or ZERO) * w for c, w in zip(done, weights, strict=True)), ZERO) / HUNDRED
        )
    band = band_for(bands, percentage)
    all_passed = all(c.status == PASS for c in done)
    meets = pass_percent is None or percentage >= pass_percent
    if exam_type is ExamType.AVERAGE:
        status = (
            (PASS if meets else FAIL)
            if pass_percent is not None
            else (PASS if all_passed else FAIL)
        )
    else:
        status = PASS if all_passed and meets else FAIL
    return ConsolidatedResult(
        key=key,
        components=list(components),
        percentage=percentage,
        gpa=gpa,
        grade=band.grade if band else None,
        grade_point=band.grade_point if band else None,
        status=status,
        subjects=subjects,
    )


def _consolidated_subjects(
    bands: Sequence[Band], weights: Sequence[Decimal], components: Sequence[StudentResult | None]
) -> list[ConsolidatedSubject]:
    if not components or any(c is None for c in components):
        return []
    per_exam = [
        {s.subject_id: s for s in c.subjects if s.counted} for c in components if c is not None
    ]
    names = {s.subject_id: s.name for c in components if c is not None for s in c.subjects}
    common = set(per_exam[0]).intersection(*per_exam[1:]) if per_exam else set()
    out = []
    for subject_id in sorted(common, key=lambda sid: names[sid]):
        value = q2(
            sum(
                (
                    (exam[subject_id].percentage or ZERO) * w
                    for exam, w in zip(per_exam, weights, strict=True)
                ),
                ZERO,
            )
            / HUNDRED
        )
        band = band_for(bands, value)
        out.append(
            ConsolidatedSubject(subject_id, names[subject_id], value, band.grade if band else None)
        )
    return out


def division_for(
    divisions: Sequence[tuple[str, Decimal, Decimal]], percentage: Decimal | None
) -> str | None:
    """Division name whose inclusive [min, max] contains the rounded percentage."""
    if percentage is None:
        return None
    value = q2(percentage)
    for name, low, high in divisions:
        if low <= value <= high:
            return name
    return None
