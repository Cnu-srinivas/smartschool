"""Jinja2 email templates: ``<name>.subject.txt``, ``<name>.txt`` and optional ``<name>.html``.

Module agents may add templates under ``app/modules/<module>/templates/email/``; both
directories are searched (module directories first).
"""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Any

from jinja2 import (
    ChoiceLoader,
    Environment,
    FileSystemLoader,
    StrictUndefined,
    TemplateNotFound,
    select_autoescape,
)

from app.integrations.email.base import EmailMessage

TEMPLATES_DIR = Path(__file__).parent / "templates"
MODULES_DIR = Path(__file__).resolve().parents[2] / "modules"


@lru_cache
def get_environment() -> Environment:
    module_dirs = sorted(str(p) for p in MODULES_DIR.glob("*/templates/email") if p.is_dir())
    loader = ChoiceLoader([FileSystemLoader([*module_dirs, str(TEMPLATES_DIR)])])
    return Environment(
        loader=loader,
        autoescape=select_autoescape(enabled_extensions=("html",), default_for_string=False),
        undefined=StrictUndefined,
        trim_blocks=True,
        lstrip_blocks=True,
    )


def render_email(template: str, to: list[str], context: dict[str, Any]) -> EmailMessage:
    env = get_environment()
    subject = env.get_template(f"{template}.subject.txt").render(**context).strip()
    text_body = env.get_template(f"{template}.txt").render(**context)
    try:
        html_body: str | None = env.get_template(f"{template}.html").render(**context)
    except TemplateNotFound:
        html_body = None
    return EmailMessage(to=to, subject=subject, text_body=text_body, html_body=html_body)
