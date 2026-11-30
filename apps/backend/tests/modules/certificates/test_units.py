"""Unit tests: placeholder validation/rendering, Code 128, serial allocation under concurrency."""

from __future__ import annotations

import asyncio

import pytest
from sqlalchemy import delete
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine
from sqlalchemy.pool import NullPool

from app.core.errors import ValidationFailed
from app.modules.certificates import barcode, placeholders
from app.modules.certificates.models import CertificateSerialCounter, CertificateTemplate
from app.modules.certificates.service import allocate_numbers, format_serial
from tests.conftest import TEST_DATABASE_URL

# --- Placeholders ----------------------------------------------------------------------------


def test_registry_has_no_secrets() -> None:
    keys = placeholders.PLACEHOLDER_KEYS
    assert "student.full_name" in keys
    assert not [k for k in keys if any(s in k for s in ("password", "token", "secret", "bank"))]


@pytest.mark.parametrize(
    ("source", "code"),
    [
        ("{{ student.password }}", "unknown_placeholders"),
        ("{{ unknown }}", "unknown_placeholders"),
        ("{{ student }}", "unknown_placeholders"),
        ("{{ student['full_name'] }}", "unsupported_template_syntax"),
        ("{{ student.full_name.upper() }}", "unsupported_template_syntax"),
        ("{{ cycler.__init__.__globals__ }}", "unsupported_template_syntax"),
        ("{% set x = 1 %}", "unsupported_template_syntax"),
        ("{% macro m() %}{% endmacro %}", "unsupported_template_syntax"),
        ("{% include 'base.html' %}", "unsupported_template_syntax"),
        ("{{ student.full_name | safe }}", "unsupported_template_syntax"),
        ("{{ student.full_name | default(student.first_name) }}", "unsupported_template_syntax"),
        ("{% if %}", "template_syntax_error"),
    ],
)
def test_validation_rejects(source: str, code: str) -> None:
    with pytest.raises(ValidationFailed) as exc:
        placeholders.validate_source(source, "body_html")
    assert exc.value.code == code


def test_validation_accepts_supported_constructs() -> None:
    placeholders.validate_source(
        "{% if student.roll_no %}Roll {{ student.roll_no }}{% else %}-{% endif %} "
        "{{ student.full_name | upper }} {{ student.religion | default('n/a') }} {{ today }}",
        "body_html",
    )


def test_render_escapes_values_and_blanks_missing() -> None:
    out = placeholders.render_fragment(
        "<p>{{ student.full_name }}|{{ student.religion }}|{{ school.name }}</p>",
        {"student.full_name": '<script>alert("x")</script>', "student.password": "hunter2"},
    )
    assert str(out) == '<p>&lt;script&gt;alert("x")&lt;/script&gt;||</p>'


def test_clean_source_strips_markup() -> None:
    cleaned = placeholders.clean_source(
        '<p style="x" onclick="y">Hi <a href="javascript:alert(1)">x</a>{{ today }}</p>'
        "<iframe src=x></iframe>",
        "body_html",
    )
    assert cleaned == "<p>Hi <a>x</a>{{ today }}</p>"


# --- Code 128 --------------------------------------------------------------------------------


def test_code128_table() -> None:
    assert len(barcode.PATTERNS) == 107
    assert len(set(barcode.PATTERNS)) == 107
    assert all(sum(int(c) for c in p) == 11 for p in barcode.PATTERNS[:106])
    assert sum(int(c) for c in barcode.PATTERNS[106]) == 13


def test_code128_encoding() -> None:
    # Code B: start 104, 'A' = 33, 'B' = 34, checksum (104 + 33 + 2*34) % 103 = 102.
    assert barcode.encode("AB") == [104, 33, 34, 102, 106]
    # Code C for an even number of digits: 12, 34; checksum (105 + 12 + 68) % 103 = 82.
    assert barcode.encode("1234") == [105, 12, 34, 82, 106]
    assert barcode.encode("123")[0] == 104  # type: ignore[index]
    assert barcode.encode("Ünïcode") is None
    assert barcode.encode("") is None


def test_code128_svg() -> None:
    svg = barcode.code128_svg("ADM-0042")
    assert svg is not None
    assert svg.startswith("<svg")
    assert svg.endswith("</svg>")
    symbols = barcode.encode("ADM-0042")
    assert symbols is not None
    bars = sum(1 for is_bar, _ in barcode.modules(symbols) if is_bar)
    assert svg.count("<rect x=") == bars
    # quiet zones + 11 modules per symbol + 13 for stop
    width = 2 * barcode.QUIET_ZONE + 11 * (len(symbols) - 1) + 13
    assert f'viewBox="0 0 {width} 40"' in svg
    assert barcode.code128_svg("é") is None


def test_format_serial() -> None:
    assert format_serial("TC", 2026, 7) == "TC-2026-00007"
    assert format_serial("TC", 2026, 123456) == "TC-2026-123456"


# --- Serial allocation with two real connections ---------------------------------------------


async def test_concurrent_allocation_is_gap_free() -> None:
    engine = create_async_engine(TEST_DATABASE_URL, poolclass=NullPool)
    async with AsyncSession(engine, expire_on_commit=False) as setup:
        tpl = CertificateTemplate(
            name=f"Concurrent {id(engine)}",
            serial_prefix=f"CC{id(engine) % 100000}",
            body_html="<p>x</p>",
        )
        setup.add(tpl)
        await setup.commit()
    first_locked = asyncio.Event()

    async def worker(hold: bool) -> list[int]:
        async with AsyncSession(engine, expire_on_commit=False) as session:
            numbers = await allocate_numbers(session, tpl.id, 2026, 3)
            if hold:
                first_locked.set()
                await asyncio.sleep(0.3)  # keep the row lock while the other worker waits
            await session.commit()
            return numbers

    async def second() -> list[int]:
        await first_locked.wait()
        return await worker(False)

    try:
        a, b = await asyncio.gather(worker(True), second())
        assert a == [1, 2, 3]
        assert b == [4, 5, 6]
    finally:
        async with AsyncSession(engine) as cleanup:
            await cleanup.execute(
                delete(CertificateSerialCounter).where(
                    CertificateSerialCounter.template_id == tpl.id
                )
            )
            await cleanup.execute(
                delete(CertificateTemplate).where(CertificateTemplate.id == tpl.id)
            )
            await cleanup.commit()
        await engine.dispose()
