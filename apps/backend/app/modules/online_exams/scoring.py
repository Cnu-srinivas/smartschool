"""Pure scoring rules (no database). Unit-tested in tests/modules/online_exams/test_scoring.py.

Rules (legacy docs/22 §11.6, with its bugs fixed):
- single choice / true-false: full marks when the selected option is the correct one;
- multiple choice: full marks only when the selected set **equals** the correct set
  (all-or-nothing, as in legacy);
- a **wrong** objective answer costs the item's ``negative_marks`` when the exam uses negative
  marking; an **unanswered** question never does (legacy charged unanswered questions too);
- descriptive: the marks entered by staff (0..max). An empty descriptive answer is scored 0
  automatically, so only real answers wait for evaluation;
- the attempt score is ``objective + descriptive - negative``, floored at 0 (a percentage is
  never negative); percentage = score * 100 / total marks, two decimals, half-up;
- pass = percentage >= passing percent;
- ranks: competition ranking on the score (1, 1, 3), ties share a rank.
"""

from __future__ import annotations

from collections.abc import Hashable, Iterable, Sequence
from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal

from app.modules.online_exams.models import OBJECTIVE_TYPES, OnlineQuestionType

ZERO = Decimal("0.00")
CENT = Decimal("0.01")


def q2(value: Decimal) -> Decimal:
    return value.quantize(CENT, rounding=ROUND_HALF_UP)


@dataclass(frozen=True, slots=True)
class ItemSpec:
    item_id: int
    question_type: OnlineQuestionType
    marks: Decimal
    negative_marks: Decimal
    correct_option_ids: frozenset[int]


@dataclass(frozen=True, slots=True)
class AnswerInput:
    selected_option_ids: frozenset[int] = frozenset()
    answer_text: str | None = None
    has_attachment: bool = False
    # Staff marks for a descriptive answer (None = not evaluated yet).
    evaluated_marks: Decimal | None = None


@dataclass(frozen=True, slots=True)
class ItemOutcome:
    answered: bool
    is_correct: bool | None
    # Signed marks; None while a descriptive answer waits for evaluation.
    marks_awarded: Decimal | None

    @property
    def needs_evaluation(self) -> bool:
        return self.marks_awarded is None


@dataclass(frozen=True, slots=True)
class AttemptTotals:
    max_score: Decimal
    objective_score: Decimal
    descriptive_score: Decimal
    negative_total: Decimal
    score: Decimal
    percentage: Decimal
    pending_evaluation: bool


def is_answered(spec: ItemSpec, answer: AnswerInput | None) -> bool:
    if answer is None:
        return False
    if spec.question_type in OBJECTIVE_TYPES:
        return bool(answer.selected_option_ids)
    return bool((answer.answer_text or "").strip()) or answer.has_attachment


def outcome(spec: ItemSpec, answer: AnswerInput | None, negative_marking: bool) -> ItemOutcome:
    answered = is_answered(spec, answer)
    if spec.question_type in OBJECTIVE_TYPES:
        if not answered or answer is None:
            return ItemOutcome(answered=False, is_correct=None, marks_awarded=ZERO)
        correct = answer.selected_option_ids == spec.correct_option_ids
        if correct:
            return ItemOutcome(answered=True, is_correct=True, marks_awarded=q2(spec.marks))
        penalty = q2(spec.negative_marks) if negative_marking else ZERO
        return ItemOutcome(answered=True, is_correct=False, marks_awarded=-penalty)
    # Descriptive
    if not answered or answer is None:
        return ItemOutcome(answered=False, is_correct=None, marks_awarded=ZERO)
    if answer.evaluated_marks is None:
        return ItemOutcome(answered=True, is_correct=None, marks_awarded=None)
    marks = q2(min(max(answer.evaluated_marks, ZERO), spec.marks))
    return ItemOutcome(answered=True, is_correct=None, marks_awarded=marks)


def percentage(score: Decimal, max_score: Decimal) -> Decimal:
    if max_score <= 0:
        return ZERO
    return q2(score * Decimal(100) / max_score)


def totals(
    specs: Sequence[ItemSpec],
    answers: dict[int, AnswerInput],
    negative_marking: bool,
) -> AttemptTotals:
    max_score = q2(sum((s.marks for s in specs), ZERO))
    objective = descriptive = negative = ZERO
    pending = False
    for spec in specs:
        result = outcome(spec, answers.get(spec.item_id), negative_marking)
        if result.marks_awarded is None:
            pending = True
            continue
        if spec.question_type in OBJECTIVE_TYPES:
            if result.marks_awarded >= 0:
                objective += result.marks_awarded
            else:
                negative += -result.marks_awarded
        else:
            descriptive += result.marks_awarded
    score = max(objective + descriptive - negative, ZERO)
    return AttemptTotals(
        max_score=max_score,
        objective_score=q2(objective),
        descriptive_score=q2(descriptive),
        negative_total=q2(negative),
        score=q2(score),
        percentage=percentage(score, max_score),
        pending_evaluation=pending,
    )


def is_pass(pct: Decimal | None, passing_percent: Decimal) -> bool | None:
    if pct is None:
        return None
    return pct >= passing_percent


def competition_ranks[K: Hashable](scores: Iterable[tuple[K, Decimal]]) -> dict[K, int]:
    """Competition ranking ("1224"): equal scores share a rank, the next rank skips."""
    ordered = sorted(scores, key=lambda pair: pair[1], reverse=True)
    ranks: dict[K, int] = {}
    previous: Decimal | None = None
    current_rank = 0
    for position, (key, score) in enumerate(ordered, start=1):
        if previous is None or score != previous:
            current_rank = position
            previous = score
        ranks[key] = current_rank
    return ranks


def word_count(value: str | None) -> int:
    return len((value or "").split())
