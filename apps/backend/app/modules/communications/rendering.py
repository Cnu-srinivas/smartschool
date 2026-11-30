"""Sandboxed Jinja2 rendering for notification templates.

- Templates run in ``SandboxedEnvironment`` (no attribute access to internals, no imports).
- HTML emails are rendered with autoescape on (variables cannot inject markup), then passed
  through the allowlist sanitiser; SMS/plain text is rendered without escaping.
- Missing variables render as an empty string at send time (never the variable name, as in
  legacy); unknown variables are rejected when a template is saved (``validate_template``).
"""

from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache
from typing import Any

from jinja2 import TemplateSyntaxError, Undefined, meta
from jinja2.exceptions import SecurityError, TemplateError
from jinja2.sandbox import SandboxedEnvironment

from app.core.errors import ValidationFailed
from app.modules.communications.sanitizer import html_to_text, sanitize_html


class RenderError(Exception):
    """A template failed to render (syntax/sandbox error)."""


class _Blank(Undefined):
    """Missing variables render as empty strings and are falsy."""

    __slots__ = ()

    def __str__(self) -> str:
        return ""


@lru_cache(maxsize=2)
def _env(autoescape: bool) -> SandboxedEnvironment:
    return SandboxedEnvironment(
        autoescape=autoescape,
        undefined=_Blank,
        trim_blocks=True,
        lstrip_blocks=True,
        keep_trailing_newline=False,
    )


def render_string(source: str, context: dict[str, Any], *, html: bool) -> str:
    try:
        return _env(html).from_string(source).render(**context)
    except (TemplateError, SecurityError) as exc:
        raise RenderError(str(exc)) from exc


@dataclass(frozen=True, slots=True)
class RenderedEmail:
    subject: str
    html_body: str
    text_body: str


def render_email(subject: str, body: str, context: dict[str, Any]) -> RenderedEmail:
    rendered_subject = " ".join(render_string(subject, context, html=False).split())
    html_body = sanitize_html(render_string(body, context, html=True))
    return RenderedEmail(
        subject=rendered_subject[:255], html_body=html_body, text_body=html_to_text(html_body)
    )


def render_sms(body: str, context: dict[str, Any]) -> str:
    return render_string(body, context, html=False).strip()


def undeclared_variables(source: str) -> set[str]:
    ast = _env(False).parse(source)
    return set(meta.find_undeclared_variables(ast))


def validate_template(source: str, allowed: set[str], *, field: str) -> None:
    """Raise ``ValidationFailed`` for syntax errors or variables outside ``allowed``."""
    try:
        used = undeclared_variables(source)
    except TemplateSyntaxError as exc:
        raise ValidationFailed(
            f"Template syntax error: {exc.message}",
            code="template_syntax_error",
            details={"field": field, "line": exc.lineno},
        ) from exc
    unknown = sorted(used - allowed)
    if unknown:
        raise ValidationFailed(
            "The template uses unknown variables",
            code="unknown_template_variables",
            details={"field": field, "unknown": unknown, "allowed": sorted(allowed)},
        )
