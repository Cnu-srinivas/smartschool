"""Unit tests for custom-field value and definition validation (no database)."""

from __future__ import annotations

import pytest

from app.modules.custom_fields.models import CustomFieldType as T
from app.modules.custom_fields.service import slugify
from app.modules.custom_fields.validation import (
    MISSING,
    DefinitionError,
    FieldSpec,
    check_pattern,
    clean_value,
    normalise_options,
    normalise_rules,
)


def spec(field_type: T, **kw: object) -> FieldSpec:
    return FieldSpec(key="f", field_type=field_type, **kw)  # type: ignore[arg-type]


@pytest.mark.parametrize("value", [None, "", "   ", []])
def test_empty_values_are_missing(value: object) -> None:
    assert clean_value(spec(T.TEXT), value) is MISSING


def test_text_rules() -> None:
    s = spec(T.TEXT, validation={"min_length": 2, "max_length": 5, "pattern": r"[A-Z]+"})
    assert clean_value(s, " ABC ") == "ABC"
    for bad in ("A", "ABCDEF", "abc"):
        with pytest.raises(ValueError):
            clean_value(s, bad)
    with pytest.raises(ValueError, match="text"):
        clean_value(spec(T.TEXT), 12)
    with pytest.raises(ValueError, match="255"):
        clean_value(spec(T.TEXT), "x" * 256)
    assert clean_value(spec(T.TEXTAREA), "x" * 2000) == "x" * 2000


def test_number() -> None:
    s = spec(T.NUMBER, validation={"min_value": 0, "max_value": 10})
    assert clean_value(s, 3) == 3
    assert clean_value(s, "2.5") == 2.5
    assert clean_value(s, "4") == 4
    assert clean_value(s, 4.0) == 4
    for bad in (-1, 11, "abc", True, "nan", "Infinity"):
        with pytest.raises(ValueError):
            clean_value(s, bad)


def test_date_select_multiselect_checkbox() -> None:
    assert clean_value(spec(T.DATE), "2024-02-29") == "2024-02-29"
    for bad in ("2023-02-29", "29/02/2024", "20240229"):
        with pytest.raises(ValueError):
            clean_value(spec(T.DATE), bad)
    choice = spec(T.SELECT, options=("Red", "Blue"))
    assert clean_value(choice, "Red") == "Red"
    with pytest.raises(ValueError):
        clean_value(choice, "red")
    multi = spec(T.MULTISELECT, options=("Red", "Blue"))
    assert clean_value(multi, ["Blue", "Red", "Blue"]) == ["Blue", "Red"]
    assert clean_value(multi, "Red") == ["Red"]
    with pytest.raises(ValueError):
        clean_value(multi, ["Green"])
    assert clean_value(spec(T.CHECKBOX), False) is False
    with pytest.raises(ValueError):
        clean_value(spec(T.CHECKBOX), "yes")


def test_url_email_phone() -> None:
    assert clean_value(spec(T.URL), "https://example.com/x") == "https://example.com/x"
    for bad in ("javascript:alert(1)", "ftp://x.org", "https://", "http://a b.com"):
        with pytest.raises(ValueError):
            clean_value(spec(T.URL), bad)
    assert clean_value(spec(T.EMAIL), "a@example.com") == "a@example.com"
    with pytest.raises(ValueError):
        clean_value(spec(T.EMAIL), "not-an-email")
    assert clean_value(spec(T.PHONE), "+1 (555) 010-2000") == "+1 (555) 010-2000"
    with pytest.raises(ValueError):
        clean_value(spec(T.PHONE), "call me")


def test_definition_options_and_rules() -> None:
    assert normalise_options(T.SELECT, [" A ", "B", ""]) == ["A", "B"]
    for field_type, options in ((T.SELECT, []), (T.SELECT, ["a", "A"]), (T.TEXT, ["x"])):
        with pytest.raises(DefinitionError):
            normalise_options(field_type, options)
    assert normalise_rules(T.TEXT, {"max_length": 10, "pattern": None}) == {"max_length": 10}
    for field_type, rules in (
        (T.NUMBER, {"max_length": 3}),  # not applicable to numbers
        (T.TEXT, {"min_length": 5, "max_length": 2}),  # min > max
        (T.TEXT, {"max_length": 500}),  # above the type limit
        (T.DATE, {"pattern": "x"}),
        (T.NUMBER, {"min_value": "1"}),
    ):
        with pytest.raises(DefinitionError):
            normalise_rules(field_type, rules)


@pytest.mark.parametrize("pattern", ["(a+)+", "(a*)*b", "(x{2,})+", "(a|b+)*", "[", "x" * 201])
def test_dangerous_or_invalid_patterns_are_refused(pattern: str) -> None:
    with pytest.raises(DefinitionError):
        check_pattern(pattern)


def test_safe_pattern_and_slug() -> None:
    assert check_pattern(r"^[A-Z]{2}\d{4}$") == r"^[A-Z]{2}\d{4}$"
    assert slugify("Bus Route (AM)") == "bus_route_am"
    assert slugify("2nd language") == "field_2nd_language"
    assert slugify("Ünïcode") == "unicode"
