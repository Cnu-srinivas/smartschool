"""A small allowlist HTML sanitiser (stdlib only).

Used for notice bodies and rendered HTML emails. Anything not explicitly allowed is
dropped: unknown tags are removed (their text is kept), dangerous containers such as
``<script>``/``<style>``/``<iframe>`` are removed with their content, all attributes
except a short allowlist are removed, and URLs must be http(s)/mailto/tel or relative.
"""

from __future__ import annotations

import re
from html import escape
from html.parser import HTMLParser

ALLOWED_TAGS = frozenset(
    {
        "a", "b", "blockquote", "br", "code", "div", "em", "h1", "h2", "h3", "h4", "hr",
        "i", "img", "li", "ol", "p", "pre", "s", "span", "strong", "sub", "sup", "table",
        "tbody", "td", "th", "thead", "tr", "u", "ul",
    }
)  # fmt: skip
VOID_TAGS = frozenset({"br", "hr", "img"})
# Removed together with everything inside them.
DROP_CONTENT_TAGS = frozenset(
    {
        "script", "style", "iframe", "object", "embed", "template", "noscript", "textarea",
        "select", "option", "svg", "math", "head", "title", "frame", "frameset", "applet",
    }
)  # fmt: skip
ALLOWED_ATTRS: dict[str, frozenset[str]] = {
    "a": frozenset({"href", "title", "target"}),
    "img": frozenset({"src", "alt", "title", "width", "height"}),
    "td": frozenset({"colspan", "rowspan"}),
    "th": frozenset({"colspan", "rowspan"}),
    "ol": frozenset({"start"}),
}
URL_ATTRS = frozenset({"href", "src"})
SAFE_SCHEMES = frozenset({"http", "https", "mailto", "tel"})
_SCHEME_RE = re.compile(r"^([a-zA-Z][a-zA-Z0-9+.\-]*):")
_CONTROL_RE = re.compile(r"[\x00-\x20\x7f]+")
_NUMERIC_ATTRS = frozenset({"colspan", "rowspan", "width", "height", "start"})


def is_safe_url(value: str) -> bool:
    cleaned = _CONTROL_RE.sub("", value)
    match = _SCHEME_RE.match(cleaned)
    if match is None:
        # Relative URL; refuse protocol-relative tricks with backslashes.
        return not cleaned.startswith("\\")
    return match.group(1).lower() in SAFE_SCHEMES


class _Sanitizer(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.out: list[str] = []
        self.stack: list[str] = []
        self.drop_depth = 0
        self.drop_tag: str | None = None

    # --- helpers --------------------------------------------------------------------------

    def _attrs(self, tag: str, attrs: list[tuple[str, str | None]]) -> str:
        allowed = ALLOWED_ATTRS.get(tag, frozenset())
        parts: list[str] = []
        has_target = False
        for name, raw in attrs:
            name = name.lower()
            if name not in allowed or raw is None:
                continue
            value = raw.strip()
            if name in URL_ATTRS and not is_safe_url(value):
                continue
            if name in _NUMERIC_ATTRS and not value.isdigit():
                continue
            if name == "target":
                has_target = True
                value = "_blank"
            parts.append(f' {name}="{escape(value, quote=True)}"')
        if tag == "a" and has_target:
            parts.append(' rel="noopener noreferrer"')
        return "".join(parts)

    # --- parser callbacks -----------------------------------------------------------------

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        tag = tag.lower()
        if self.drop_depth:
            if tag == self.drop_tag:
                self.drop_depth += 1
            return
        if tag in DROP_CONTENT_TAGS:
            self.drop_tag = tag
            self.drop_depth = 1
            return
        if tag not in ALLOWED_TAGS:
            return
        self.out.append(f"<{tag}{self._attrs(tag, attrs)}>")
        if tag not in VOID_TAGS:
            self.stack.append(tag)

    def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        tag = tag.lower()
        if self.drop_depth or tag in DROP_CONTENT_TAGS or tag not in ALLOWED_TAGS:
            return
        if tag in VOID_TAGS:
            self.out.append(f"<{tag}{self._attrs(tag, attrs)}>")
        else:
            self.out.append(f"<{tag}{self._attrs(tag, attrs)}></{tag}>")

    def handle_endtag(self, tag: str) -> None:
        tag = tag.lower()
        if self.drop_depth:
            if tag == self.drop_tag:
                self.drop_depth -= 1
                if self.drop_depth == 0:
                    self.drop_tag = None
            return
        if tag not in self.stack:
            return
        while self.stack:
            open_tag = self.stack.pop()
            self.out.append(f"</{open_tag}>")
            if open_tag == tag:
                break

    def handle_data(self, data: str) -> None:
        if not self.drop_depth:
            self.out.append(escape(data, quote=False))

    def handle_comment(self, data: str) -> None:  # comments are dropped
        return

    def handle_decl(self, decl: str) -> None:
        return

    def handle_pi(self, data: str) -> None:
        return

    def unknown_decl(self, data: str) -> None:
        return

    def result(self) -> str:
        self.close()
        while self.stack:
            self.out.append(f"</{self.stack.pop()}>")
        return "".join(self.out)


def sanitize_html(value: str) -> str:
    """Return ``value`` with only allowlisted tags/attributes/URLs left."""
    parser = _Sanitizer()
    parser.feed(value)
    return parser.result().strip()


_BLOCK_BREAK_RE = re.compile(r"<\s*(br|/p|/div|/li|/h[1-6]|/tr|hr)\b[^>]*>", re.IGNORECASE)
_TAG_RE = re.compile(r"<[^>]+>")
_BLANKS_RE = re.compile(r"\n{3,}")


class _TextExtractor(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []

    def handle_data(self, data: str) -> None:
        self.parts.append(data)


def html_to_text(value: str) -> str:
    """Plain-text alternative for an HTML email (line breaks at block boundaries)."""
    with_breaks = _BLOCK_BREAK_RE.sub("\n", value)
    extractor = _TextExtractor()
    extractor.feed(sanitize_html(with_breaks))
    extractor.close()
    text = "".join(extractor.parts)
    lines = [line.strip() for line in text.splitlines()]
    return _BLANKS_RE.sub("\n\n", "\n".join(lines)).strip()


def strip_tags(value: str) -> str:
    return _TAG_RE.sub("", value)
