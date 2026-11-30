"""Unit tests for the pure scoring rules."""

from __future__ import annotations

from decimal import Decimal

from app.modules.online_exams.models import OnlineQuestionType as T
from app.modules.online_exams.scoring import (
    AnswerInput,
    ItemSpec,
    competition_ranks,
    is_pass,
    outcome,
    percentage,
    totals,
    word_count,
)

D = Decimal


def spec(
    item_id: int, kind: T, marks: str = "2", negative: str = "0.5", correct: set[int] | None = None
) -> ItemSpec:
    return ItemSpec(item_id, kind, D(marks), D(negative), frozenset(correct or set()))


def test_single_choice_correct_wrong_and_unanswered() -> None:
    s = spec(1, T.SINGLE_CHOICE, correct={10})
    assert outcome(s, AnswerInput(frozenset({10})), True).marks_awarded == D("2.00")
    wrong = outcome(s, AnswerInput(frozenset({11})), True)
    assert wrong.marks_awarded == D("-0.50")
    assert wrong.is_correct is False
    # negative marking switched off: a wrong answer just scores 0
    assert outcome(s, AnswerInput(frozenset({11})), False).marks_awarded == D("0.00")
    # unanswered never costs negative marks (legacy charged them)
    blank = outcome(s, AnswerInput(frozenset()), True)
    assert blank.marks_awarded == D("0.00")
    assert blank.answered is False
    assert outcome(s, None, True).marks_awarded == D("0.00")


def test_multiple_choice_is_all_or_nothing() -> None:
    s = spec(1, T.MULTIPLE_CHOICE, correct={1, 3})
    assert outcome(s, AnswerInput(frozenset({1, 3})), True).marks_awarded == D("2.00")
    assert outcome(s, AnswerInput(frozenset({1})), True).marks_awarded == D("-0.50")
    assert outcome(s, AnswerInput(frozenset({1, 2, 3})), True).is_correct is False


def test_descriptive_waits_for_evaluation_unless_empty() -> None:
    s = spec(1, T.DESCRIPTIVE, marks="5")
    assert outcome(s, AnswerInput(answer_text="An essay"), True).needs_evaluation
    assert outcome(s, AnswerInput(has_attachment=True), True).needs_evaluation
    empty = outcome(s, AnswerInput(answer_text="   "), True)
    assert empty.marks_awarded == D("0.00")
    assert not empty.needs_evaluation
    marked = outcome(s, AnswerInput(answer_text="x", evaluated_marks=D("9")), True)
    assert marked.marks_awarded == D("5.00")  # clamped to the item's marks


def test_totals_negative_floor_and_pending() -> None:
    specs = [
        spec(1, T.SINGLE_CHOICE, correct={10}),
        spec(2, T.TRUE_FALSE, correct={20}),
        spec(3, T.DESCRIPTIVE, marks="4"),
    ]
    answers = {1: AnswerInput(frozenset({11})), 2: AnswerInput(frozenset({21}))}
    result = totals(specs, answers, True)
    assert result.max_score == D("8.00")
    assert result.negative_total == D("1.00")
    assert result.score == D("0.00")  # never below zero
    assert result.percentage == D("0.00")
    assert result.pending_evaluation is False  # the descriptive answer is empty

    answers[1] = AnswerInput(frozenset({10}))
    answers[3] = AnswerInput(answer_text="essay")
    pending = totals(specs, answers, True)
    assert pending.pending_evaluation is True
    assert pending.objective_score == D("2.00")

    answers[3] = AnswerInput(answer_text="essay", evaluated_marks=D("3"))
    done = totals(specs, answers, True)
    assert done.score == D("4.50")  # 2 + 3 - 0.5
    assert done.percentage == D("56.25")


def test_percentage_and_pass() -> None:
    assert percentage(D("1"), D("3")) == D("33.33")
    assert percentage(D("2"), D("3")) == D("66.67")
    assert percentage(D("1"), D("0")) == D("0.00")
    assert is_pass(D("40.00"), D("40")) is True
    assert is_pass(D("39.99"), D("40")) is False
    assert is_pass(None, D("40")) is None


def test_competition_ranks_share_ties_and_skip() -> None:
    ranks = competition_ranks([("a", D("9")), ("b", D("7")), ("c", D("9")), ("d", D("5"))])
    assert ranks == {"a": 1, "c": 1, "b": 3, "d": 4}
    assert competition_ranks([]) == {}


def test_word_count() -> None:
    assert word_count(None) == 0
    assert word_count("  one two\nthree ") == 3
