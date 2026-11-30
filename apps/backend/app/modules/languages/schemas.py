from __future__ import annotations

import re
from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field, field_validator

from app.core.schemas import InputModel, ORMModel

# Same shape as school_settings.locale (settings.schemas._LOCALE_RE).
LOCALE_RE = re.compile(r"^[a-z]{2,3}(-[A-Za-z]{2,4})?$")
NAMESPACE_RE = re.compile(r"^[a-zA-Z][a-zA-Z0-9_]{0,63}$")
KEY_RE = re.compile(r"^[a-zA-Z0-9_]+(\.[a-zA-Z0-9_]+){0,5}$")


def check_locale(value: str) -> str:
    if not LOCALE_RE.match(value):
        raise ValueError("Invalid language code (expected e.g. 'fr' or 'pt-BR')")
    return value


def check_icu_braces(value: str) -> str:
    """Reject messages whose ``{...}`` placeholders are unbalanced (ICU syntax errors would
    break the page that renders them). Quoted ICU text ('{') is allowed."""
    depth = 0
    quoted = False
    for index, char in enumerate(value):
        if char == "'":
            nxt = value[index + 1] if index + 1 < len(value) else ""
            if quoted or nxt in "{}":
                quoted = not quoted
            continue
        if quoted:
            continue
        if char == "{":
            depth += 1
        elif char == "}":
            depth -= 1
            if depth < 0:
                break
    if depth != 0:
        raise ValueError("Unbalanced { } in the message")
    return value


class LanguageRead(ORMModel):
    id: int
    code: str
    name: str
    native_name: str | None
    is_rtl: bool
    is_enabled: bool
    is_builtin: bool
    is_default: bool = False
    override_count: int = 0
    created_at: datetime
    updated_at: datetime


class LanguageCreate(InputModel):
    code: str = Field(min_length=2, max_length=16)
    name: str = Field(min_length=1, max_length=100)
    native_name: str | None = Field(default=None, max_length=100)
    is_rtl: bool = False
    is_enabled: bool = True

    validate_code = field_validator("code")(check_locale)


class LanguageUpdate(InputModel):
    name: str | None = Field(default=None, min_length=1, max_length=100)
    native_name: str | None = Field(default=None, max_length=100)
    is_rtl: bool | None = None
    is_enabled: bool | None = None


class LanguageDefaultUpdate(InputModel):
    code: str = Field(min_length=2, max_length=16)


class EnabledLanguage(BaseModel):
    code: str
    name: str
    native_name: str | None
    is_rtl: bool
    is_default: bool


class EnabledLanguages(BaseModel):
    """Public: what the language switchers offer."""

    default: str
    items: list[EnabledLanguage]


class TranslationOverrideRead(ORMModel):
    id: int
    language_id: int
    namespace: str
    key: str
    value: str
    updated_at: datetime


class TranslationOverrideUpsert(InputModel):
    namespace: str = Field(min_length=1, max_length=64)
    key: str = Field(min_length=1, max_length=200)
    value: str = Field(min_length=1, max_length=5000)

    @field_validator("namespace")
    @classmethod
    def _namespace(cls, value: str) -> str:
        if not NAMESPACE_RE.match(value):
            raise ValueError("Invalid namespace")
        return value

    @field_validator("key")
    @classmethod
    def _key(cls, value: str) -> str:
        if not KEY_RE.match(value):
            raise ValueError("Invalid key (letters, digits, '_' and '.' between parts)")
        return value

    validate_value = field_validator("value")(check_icu_braces)


class LocaleMessages(BaseModel):
    """Public: overrides for one locale as a nested next-intl messages object."""

    locale: str
    version: str
    messages: dict[str, Any]


class LanguagePreferenceRead(BaseModel):
    locale: str | None
    effective: str
    can_change: bool


class LanguagePreferenceUpdate(InputModel):
    locale: str | None = Field(default=None, max_length=16)
