from __future__ import annotations

import pytest

from app.core.errors import ValidationFailed
from app.modules.communications.events import EVENTS, allowed_variables, sample_context
from app.modules.communications.rendering import (
    RenderError,
    render_email,
    render_sms,
    render_string,
    validate_template,
)
from app.modules.communications.sanitizer import html_to_text, is_safe_url, sanitize_html


def test_html_autoescapes_variables():
    email = render_email(
        "Hi {{ name }}", "<p>Hello {{ name }}</p>", {"name": "<script>alert(1)</script>"}
    )
    assert "<script>" not in email.html_body
    assert "&lt;script&gt;" in email.html_body
    # the subject is plain text, never HTML
    assert email.subject == "Hi <script>alert(1)</script>"
    assert "Hello <script>alert(1)</script>" in email.text_body


def test_sms_is_not_escaped():
    assert render_sms("{{ a }} & {{ b }}", {"a": "Tom", "b": "<Jerry>"}) == "Tom & <Jerry>"


def test_missing_variables_render_empty_not_the_name():
    assert render_sms("Roll: {{ roll_no }}!", {}) == "Roll: !"
    assert render_sms("{% if period %}P{% endif %}x", {}) == "x"


def test_sandbox_blocks_internals():
    with pytest.raises(RenderError):
        render_string("{{ ''.__class__.__mro__[1].__subclasses__() }}", {}, html=False)


def test_template_email_body_is_sanitised_after_rendering():
    email = render_email("S", '<p onclick="x()">Hi</p><script>bad()</script>', {})
    assert email.html_body == "<p>Hi</p>"


def test_validate_rejects_unknown_variables_and_syntax_errors():
    validate_template("Hi {{ school_name }}", {"school_name"}, field="body")
    with pytest.raises(ValidationFailed) as exc:
        validate_template("Hi {{ password }}", {"school_name"}, field="body")
    assert exc.value.code == "unknown_template_variables"
    assert exc.value.details["unknown"] == ["password"]
    with pytest.raises(ValidationFailed) as exc:
        validate_template("Hi {{ school_name ", {"school_name"}, field="body")
    assert exc.value.code == "template_syntax_error"


@pytest.mark.parametrize("event", EVENTS, ids=lambda e: e.key)
def test_every_default_template_is_valid_and_renders(event):
    allowed = allowed_variables(event)
    for source in (event.default_subject, event.default_email_body, event.default_sms_body):
        validate_template(source, allowed, field="body")
    email = render_email(event.default_subject, event.default_email_body, sample_context(event))
    assert email.subject
    assert email.html_body
    assert email.text_body
    assert render_sms(event.default_sms_body, sample_context(event))


def test_sanitiser_strips_scripts_handlers_and_bad_urls():
    dirty = (
        '<h2 style="color:red">Title</h2><script>alert(1)</script>'
        '<p onmouseover="x()">Text <a href="javascript:alert(1)">bad</a> '
        '<a href="https://ok.example" target="_self">ok</a></p>'
        '<img src="data:image/png;base64,xx" alt="x"><iframe src="https://x"></iframe>'
        "<style>p{}</style><!-- comment --><unknown>kept text</unknown>"
    )
    clean = sanitize_html(dirty)
    assert clean == (
        "<h2>Title</h2><p>Text <a>bad</a> "
        '<a href="https://ok.example" target="_blank" rel="noopener noreferrer">ok</a></p>'
        '<img alt="x">kept text'
    )


def test_sanitiser_handles_entities_nesting_and_unclosed_tags():
    assert sanitize_html('<a href="jav&#x61;script:alert(1)">x</a>') == "<a>x</a>"
    assert sanitize_html('<a href=" JAVASCRIPT:alert(1)">x</a>') == "<a>x</a>"
    assert sanitize_html("<ul><li>one<li>two</ul>") == "<ul><li>one<li>two</li></li></ul>"
    assert sanitize_html("<p><strong>bold") == "<p><strong>bold</strong></p>"
    # like browsers: script content is raw text up to the first </script>
    assert sanitize_html("<script><script>x</script>y</script>z") == "yz"
    assert sanitize_html("1 < 2 & 3") == "1 &lt; 2 &amp; 3"


def test_safe_url_and_text_conversion():
    assert is_safe_url("https://a.b")
    assert is_safe_url("/relative")
    assert is_safe_url("mailto:a@b")
    assert not is_safe_url("vbscript:x")
    assert not is_safe_url("java\tscript:x")
    assert html_to_text("<p>Line 1</p><p>Line &amp; 2<br>3</p>") == "Line 1\nLine & 2\n3"
