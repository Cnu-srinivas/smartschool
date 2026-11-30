"""Pure validation of custom-field definitions and values (no database access).

Values are stored as JSON: text-like types as strings, numbers as int/float, dates as ISO
strings, checkboxes as booleans and multiselects as lists of strings. Empty values ("", [],
None) mean "no value" and are not stored.

Regex validation is deliberately limited: patterns are at most 200 characters, must compile,
and may not contain nested quantifiers such as ``(a+)+`` (catastrophic backtracking). Values
are matched with ``fullmatch`` and are themselves length-bounded.
"""

from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from decimal import Decimal, InvalidOperation
from typing import Any
from urllib.parse import urlparse

from pydantic import EmailStr, TypeAdapter, ValidationError

from app.modules.custom_fields.models import CustomFieldType

KEY_PATTERN = re.compile(r"^[a-z][a-z0-9_]{0,63}$")
PHONE_PATTERN = re.compile(r"^[0-9+()\-. ]{3,30}$")
DATE_PATTERN = re.compile(r"^\d{4}-\d{2}-\d{2}$")
# A quantified group that itself contains a quantifier: (a+)+, (a*)*, (x{2,})+ ...
NESTED_QUANTIFIER = re.compile(r"\((?:[^()\\]|\\.)*[+*}](?:[^()\\]|\\.)*\)\s*[+*{]")
MAX_PATTERN_LENGTH = 200
MAX_OPTIONS = 100
MAX_OPTION_LENGTH = 100
TEXT_LIMITS = {CustomFieldType.TEXT: 255, CustomFieldType.TEXTAREA: 2000}
MAX_URL = 2000
CHOICE_TYPES = frozenset({CustomFieldType.SELECT, CustomFieldType.MULTISELECT})
LENGTH_TYPES = frozenset({CustomFieldType.TEXT, CustomFieldType.TEXTAREA})
RULES_BY_TYPE: dict[CustomFieldType, frozenset[str]] = {
    CustomFieldType.TEXT: frozenset({"min_length", "max_length", "pattern"}),
    CustomFieldType.TEXTAREA: frozenset({"min_length", "max_length"}),
    CustomFieldType.NUMBER: frozenset({"min_value", "max_value"}),
}

_email = TypeAdapter(EmailStr)


class Missing:
    """Sentinel: the value is empty and must not be stored."""

    def __repr__(self) -> str:  # pragma: no cover - debugging aid
        return "MISSING"


MISSING = Missing()


@dataclass(frozen=True, slots=True)
class FieldSpec:
    """The parts of a definition that value validation needs."""

    key: str
    field_type: CustomFieldType
    options: Sequence[str] = ()
    validation: Mapping[str, Any] | None = None


class DefinitionError(ValueError):
    def __init__(self, field: str, message: str) -> None:
        super().__init__(message)
        self.field = field
        self.message = message


def is_empty(value: Any) -> bool:
    return (
        value is None
        or value == ""
        or value == []
        or (isinstance(value, str) and not value.strip())
    )


def _is_number(value: Any) -> bool:
    return isinstance(value, int | float) and not isinstance(value, bool)


# --- Definitions ------------------------------------------------------------------------------


def check_pattern(pattern: str) -> str:
    if len(pattern) > MAX_PATTERN_LENGTH:
        raise DefinitionError("validation.pattern", "The pattern is too long (max 200)")
    if NESTED_QUANTIFIER.search(pattern):
        raise DefinitionError(
            "validation.pattern", "Nested quantifiers such as (a+)+ are not allowed"
        )
    try:
        re.compile(pattern)
    except re.error as exc:
        raise DefinitionError("validation.pattern", f"Invalid pattern: {exc}") from exc
    return pattern


def normalise_options(field_type: CustomFieldType, options: Sequence[str] | None) -> list[str]:
    cleaned = [o.strip() for o in options or [] if o and o.strip()]
    if field_type not in CHOICE_TYPES:
        if cleaned:
            raise DefinitionError("options", "Options are only allowed for select fields")
        return []
    if not cleaned:
        raise DefinitionError("options", "Select fields need at least one option")
    if len(cleaned) > MAX_OPTIONS:
        raise DefinitionError("options", f"At most {MAX_OPTIONS} options")
    if any(len(o) > MAX_OPTION_LENGTH for o in cleaned):
        raise DefinitionError("options", f"Options must be at most {MAX_OPTION_LENGTH} characters")
    if len({o.lower() for o in cleaned}) != len(cleaned):
        raise DefinitionError("options", "Options must be unique")
    return cleaned


def normalise_rules(field_type: CustomFieldType, rules: Mapping[str, Any] | None) -> dict[str, Any]:
    """Validate the per-type rule set; unknown or inapplicable rules are refused."""
    result: dict[str, Any] = {}
    allowed = RULES_BY_TYPE.get(field_type, frozenset())
    for name, value in (rules or {}).items():
        if value is None or value == "":
            continue
        if name not in allowed:
            raise DefinitionError(
                f"validation.{name}", f"'{name}' does not apply to {field_type.value} fields"
            )
        if name in ("min_length", "max_length"):
            limit = TEXT_LIMITS[field_type]
            if not isinstance(value, int) or isinstance(value, bool) or not 0 <= value <= limit:
                raise DefinitionError(f"validation.{name}", f"Must be a whole number 0-{limit}")
        elif name in ("min_value", "max_value"):
            if not _is_number(value):
                raise DefinitionError(f"validation.{name}", "Must be a number")
        elif name == "pattern":
            if not isinstance(value, str):
                raise DefinitionError("validation.pattern", "Must be a string")
            check_pattern(value)
        result[name] = value
    for low, high in (("min_length", "max_length"), ("min_value", "max_value")):
        if low in result and high in result and result[low] > result[high]:
            raise DefinitionError(f"validation.{low}", f"{low} must not exceed {high}")
    return result


# --- Values -----------------------------------------------------------------------------------


def _text(spec: FieldSpec, value: Any) -> str:
    if not isinstance(value, str):
        raise ValueError("Must be text")
    value = value.strip()
    rules = spec.validation or {}
    limit = rules.get("max_length") or TEXT_LIMITS.get(
        spec.field_type, TEXT_LIMITS[CustomFieldType.TEXT]
    )
    if len(value) > limit:
        raise ValueError(f"Must be at most {limit} characters")
    minimum = rules.get("min_length")
    if minimum and len(value) < minimum:
        raise ValueError(f"Must be at least {minimum} characters")
    pattern = rules.get("pattern")
    if pattern and re.fullmatch(pattern, value) is None:
        raise ValueError("Has an invalid format")
    return value


def _number(spec: FieldSpec, value: Any) -> int | float:
    if isinstance(value, str):
        try:
            parsed = Decimal(value.strip())
        except InvalidOperation as exc:
            raise ValueError("Must be a number") from exc
        if not parsed.is_finite():
            raise ValueError("Must be a number")
        value = int(parsed) if parsed == parsed.to_integral_value() else float(parsed)
    if not _is_number(value) or value != value or value in (float("inf"), float("-inf")):
        raise ValueError("Must be a number")
    rules = spec.validation or {}
    if "min_value" in rules and value < rules["min_value"]:
        raise ValueError(f"Must be at least {rules['min_value']}")
    if "max_value" in rules and value > rules["max_value"]:
        raise ValueError(f"Must be at most {rules['max_value']}")
    return int(value) if isinstance(value, float) and value.is_integer() else value


def _date(value: Any) -> str:
    if not isinstance(value, str) or not DATE_PATTERN.match(value.strip()):
        raise ValueError("Must be a date (YYYY-MM-DD)")
    try:
        return date.fromisoformat(value.strip()).isoformat()
    except ValueError as exc:
        raise ValueError("Must be a valid date") from exc


def _choice(spec: FieldSpec, value: Any) -> str:
    if not isinstance(value, str) or value not in spec.options:
        raise ValueError("Choose one of the listed options")
    return value


def _choices(spec: FieldSpec, value: Any) -> list[str]:
    if isinstance(value, str):
        value = [value]
    if not isinstance(value, list) or not all(isinstance(v, str) for v in value):
        raise ValueError("Must be a list of options")
    unknown = [v for v in value if v not in spec.options]
    if unknown:
        raise ValueError("Choose only the listed options")
    return list(dict.fromkeys(value))


def _url(value: Any) -> str:
    if not isinstance(value, str):
        raise ValueError("Must be a URL")
    value = value.strip()
    parsed = urlparse(value)
    if (
        len(value) > MAX_URL
        or parsed.scheme not in ("http", "https")
        or not parsed.netloc
        or any(c.isspace() for c in value)
    ):
        raise ValueError("Must be an http(s) URL")
    return value


def _email_value(value: Any) -> str:
    if not isinstance(value, str):
        raise ValueError("Must be an email address")
    try:
        return str(_email.validate_python(value.strip()))
    except ValidationError as exc:
        raise ValueError("Must be a valid email address") from exc


def _phone(value: Any) -> str:
    if not isinstance(value, str) or not PHONE_PATTERN.match(value.strip()):
        raise ValueError("Must be a phone number")
    return value.strip()


def clean_value(spec: FieldSpec, value: Any) -> Any:
    """Normalised value, ``MISSING`` when empty; raises ``ValueError`` with a message."""
    if is_empty(value):
        return MISSING
    t = spec.field_type
    if t in LENGTH_TYPES:
        return _text(spec, value)
    if t is CustomFieldType.NUMBER:
        return _number(spec, value)
    if t is CustomFieldType.DATE:
        return _date(value)
    if t is CustomFieldType.SELECT:
        return _choice(spec, value)
    if t is CustomFieldType.MULTISELECT:
        cleaned = _choices(spec, value)
        return cleaned or MISSING
    if t is CustomFieldType.CHECKBOX:
        if not isinstance(value, bool):
            raise ValueError("Must be true or false")
        return value
    if t is CustomFieldType.URL:
        return _url(value)
    if t is CustomFieldType.EMAIL:
        return _email_value(value)
    if t is CustomFieldType.PHONE:
        return _phone(value)
    raise ValueError("Unsupported field type")  # pragma: no cover - exhaustive


def error_entry(path: Sequence[str], message: str, kind: str = "value_error") -> dict[str, Any]:
    return {"loc": ["body", *path], "msg": message, "type": kind}
