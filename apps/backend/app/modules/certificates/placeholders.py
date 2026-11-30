"""Certificate placeholders: the whitelist registry, save-time validation and sandboxed rendering.

Fixes legacy quirk docs/23 §5.3 / fixes ACA-30:
- only the registered placeholders exist (``{{ student.full_name }}``...). The render context
  is built from this registry alone, so a template can never reach a password, token or any
  other column, whatever it contains;
- templates are validated on save: syntax, unknown placeholders and any construct other than
  output, ``{% if %}`` and a few text filters are refused;
- rendering uses Jinja's ``SandboxedEnvironment`` with autoescape, so values cannot inject
  markup; the result is passed through the allowlist HTML sanitiser again;
- a blank value renders as an empty string (never the literal tag).
"""

from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache
from typing import Any

from jinja2 import TemplateSyntaxError, Undefined, nodes
from jinja2.exceptions import SecurityError, TemplateError
from jinja2.sandbox import SandboxedEnvironment
from markupsafe import Markup

from app.core.errors import ValidationFailed
from app.modules.communications.sanitizer import sanitize_html


@dataclass(frozen=True, slots=True)
class Placeholder:
    key: str
    label: str
    sample: str


PLACEHOLDERS: tuple[Placeholder, ...] = (
    Placeholder("student.full_name", "Student full name", "Ann Marie Lee"),
    Placeholder("student.first_name", "Student first name", "Ann"),
    Placeholder("student.last_name", "Student last name", "Lee"),
    Placeholder("student.admission_no", "Admission number", "ADM00042"),
    Placeholder("student.roll_no", "Roll number", "7"),
    Placeholder("student.class_name", "Class", "Class 5"),
    Placeholder("student.section_name", "Section", "A"),
    Placeholder("student.class_section", "Class and section", "Class 5 - A"),
    Placeholder("student.date_of_birth", "Date of birth", "2014-05-02"),
    Placeholder("student.gender", "Gender", "Female"),
    Placeholder("student.admission_date", "Admission date", "2019-06-01"),
    Placeholder("student.blood_group", "Blood group", "O+"),
    Placeholder("student.religion", "Religion", ""),
    Placeholder("student.email", "Student email", "ann.lee@example.com"),
    Placeholder("student.phone", "Student phone", "+1 555 0100"),
    Placeholder("student.current_address", "Current address", "12 Green Street"),
    Placeholder("student.permanent_address", "Permanent address", "12 Green Street"),
    Placeholder("student.father_name", "Father's name", "Tom Lee"),
    Placeholder("student.mother_name", "Mother's name", "Mary Lee"),
    Placeholder("student.guardian_name", "Guardian's name", "Tom Lee"),
    Placeholder("student.guardian_relation", "Guardian relation", "Father"),
    Placeholder("student.guardian_phone", "Guardian phone", "+1 555 0101"),
    Placeholder("academic_year.name", "Academic year", "2025-26"),
    Placeholder("school.name", "School name", "Green Valley School"),
    Placeholder("school.address", "School address", "1 School Road"),
    Placeholder("school.phone", "School phone", "+1 555 0199"),
    Placeholder("school.email", "School email", "office@school.example"),
    Placeholder("school.website", "School website", "https://school.example"),
    Placeholder("certificate.title", "Certificate name", "Bonafide Certificate"),
    Placeholder("certificate.serial_no", "Serial number", "BON-2026-00001"),
    Placeholder("certificate.issued_on", "Issue date", "2026-06-01"),
    Placeholder("certificate.verification_code", "Verification code", "K7PX2M9Q"),
    Placeholder("today", "Today's date", "2026-06-01"),
)

PLACEHOLDER_KEYS = frozenset(p.key for p in PLACEHOLDERS)
NAMESPACES: dict[str, frozenset[str]] = {}
for _p in PLACEHOLDERS:
    if "." in _p.key:
        _ns, _attr = _p.key.split(".", 1)
        NAMESPACES[_ns] = NAMESPACES.get(_ns, frozenset()) | {_attr}
TOP_LEVEL = frozenset(p.key for p in PLACEHOLDERS if "." not in p.key)
ALLOWED_FILTERS = frozenset({"upper", "lower", "title", "capitalize", "trim", "default"})
_ALLOWED_NODES: tuple[type[nodes.Node], ...] = (
    nodes.Template,
    nodes.Output,
    nodes.TemplateData,
    nodes.If,
    nodes.CondExpr,
    nodes.Const,
    nodes.And,
    nodes.Or,
    nodes.Not,
    nodes.Compare,
    nodes.Operand,
)
MAX_SOURCE_LENGTH = 50_000


class _Blank(Undefined):
    """Missing values render as empty strings (never the placeholder name)."""

    __slots__ = ()

    def __str__(self) -> str:
        return ""


@lru_cache(maxsize=1)
def _env() -> SandboxedEnvironment:
    return SandboxedEnvironment(autoescape=True, undefined=_Blank)


def _fail(code: str, message: str, field: str, **details: Any) -> ValidationFailed:
    return ValidationFailed(message, code=code, details={"field": field, **details})


def _check(node: nodes.Node, field: str, unknown: set[str]) -> None:
    if isinstance(node, nodes.Getattr):
        target = node.node
        if not isinstance(target, nodes.Name) or target.name not in NAMESPACES:
            raise _fail(
                "unsupported_template_syntax", "Only {{ namespace.field }} is supported", field
            )
        if node.attr not in NAMESPACES[target.name]:
            unknown.add(f"{target.name}.{node.attr}")
        return
    if isinstance(node, nodes.Name):
        if node.ctx != "load":
            raise _fail("unsupported_template_syntax", "Assignments are not allowed", field)
        if node.name not in TOP_LEVEL:
            unknown.add(node.name)
        return
    if isinstance(node, nodes.Filter):
        if node.name not in ALLOWED_FILTERS:
            raise _fail(
                "unsupported_template_syntax",
                f"Filter '{node.name}' is not allowed",
                field,
                allowed_filters=sorted(ALLOWED_FILTERS),
            )
        if node.kwargs or node.dyn_args or node.dyn_kwargs:
            raise _fail("unsupported_template_syntax", "Filter arguments must be literals", field)
        for arg in node.args:
            if not isinstance(arg, nodes.Const):
                raise _fail(
                    "unsupported_template_syntax", "Filter arguments must be literals", field
                )
        if node.node is not None:
            _check(node.node, field, unknown)
        return
    if not isinstance(node, _ALLOWED_NODES):
        raise _fail(
            "unsupported_template_syntax",
            f"Template construct '{type(node).__name__}' is not allowed",
            field,
        )
    for child in node.iter_child_nodes():
        _check(child, field, unknown)


def validate_source(source: str, field: str) -> None:
    """Raise ``ValidationFailed`` unless ``source`` only uses registered placeholders."""
    if len(source) > MAX_SOURCE_LENGTH:
        raise _fail("too_long", "The template is too long", field, max_length=MAX_SOURCE_LENGTH)
    try:
        ast = _env().parse(source)
    except TemplateSyntaxError as exc:
        raise _fail(
            "template_syntax_error",
            f"Template syntax error: {exc.message}",
            field,
            line=exc.lineno,
        ) from exc
    unknown: set[str] = set()
    _check(ast, field, unknown)
    if unknown:
        raise _fail(
            "unknown_placeholders",
            "The template uses unknown placeholders",
            field,
            unknown=sorted(unknown),
            allowed=sorted(PLACEHOLDER_KEYS),
        )


def clean_source(source: str, field: str) -> str:
    """Sanitise the rich text (allowlist HTML) and validate its placeholders."""
    cleaned = sanitize_html(source or "")
    validate_source(cleaned, field)
    return cleaned


def build_context(values: dict[str, str]) -> dict[str, Any]:
    """Nested render context from flat ``{"student.full_name": "..."}`` values.

    Only registered keys are copied; everything missing is an empty string.
    """
    context: dict[str, Any] = {ns: dict.fromkeys(attrs, "") for ns, attrs in NAMESPACES.items()}
    for key in TOP_LEVEL:
        context[key] = ""
    for key, value in values.items():
        if key not in PLACEHOLDER_KEYS:
            continue
        text = "" if value is None else str(value)
        if "." in key:
            ns, attr = key.split(".", 1)
            context[ns][attr] = text
        else:
            context[key] = text
    return context


def sample_values() -> dict[str, str]:
    return {p.key: p.sample for p in PLACEHOLDERS}


def render_fragment(source: str, values: dict[str, str]) -> Markup:
    """Render one stored fragment with ``values`` and return sanitised, safe markup."""
    if not source:
        return Markup("")
    try:
        rendered = _env().from_string(source).render(**build_context(values))
    except (TemplateError, SecurityError) as exc:  # pragma: no cover - validated on save
        raise ValidationFailed(
            f"The template could not be rendered: {exc}", code="template_render_error"
        ) from exc
    return Markup(sanitize_html(rendered))  # noqa: S704 - sanitised allowlist HTML
