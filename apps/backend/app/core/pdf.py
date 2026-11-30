"""PDF rendering: Jinja2 HTML templates -> WeasyPrint.

Templates are searched in ``app/modules/<module>/templates/pdf/`` then ``app/templates/pdf/``.
WeasyPrint needs Pango at runtime (installed in the Docker image; ``brew install pango``
on macOS). It is imported lazily so the rest of the app does not depend on it.

    pdf_bytes = await render_pdf("fees/receipt.html", {"receipt": receipt, "school": school})
"""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Any

import anyio
from jinja2 import Environment, FileSystemLoader, StrictUndefined, select_autoescape

APP_DIR = Path(__file__).resolve().parents[1]


@lru_cache
def get_pdf_environment() -> Environment:
    module_dirs = sorted(str(p) for p in (APP_DIR / "modules").glob("*/templates/pdf"))
    return Environment(
        loader=FileSystemLoader([*module_dirs, str(APP_DIR / "templates" / "pdf")]),
        autoescape=select_autoescape(enabled_extensions=("html",), default=True),
        undefined=StrictUndefined,
    )


def render_html(template: str, context: dict[str, Any]) -> str:
    return get_pdf_environment().get_template(template).render(**context)


def _html_to_pdf(html: str) -> bytes:
    from weasyprint import HTML  # lazy: needs system Pango

    # base_url=None + no url_fetcher overrides: templates must inline assets (data: URIs).
    pdf: bytes = HTML(string=html, base_url=None).write_pdf()
    return pdf


async def render_pdf(template: str, context: dict[str, Any]) -> bytes:
    html = render_html(template, context)
    return await anyio.to_thread.run_sync(_html_to_pdf, html)
