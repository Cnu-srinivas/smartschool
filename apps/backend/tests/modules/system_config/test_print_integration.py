"""The fee receipt picks up the configured print header/footer."""

from __future__ import annotations

from httpx import AsyncClient

from tests.factories import Factory
from tests.modules.fees.helpers import build, collect, line_ids
from tests.modules.system_config.conftest import API


async def test_fee_receipt_uses_print_header_and_footer(
    client: AsyncClient, factory: Factory
) -> None:
    s = await build(client, factory)
    payment = (
        await collect(
            client,
            s.headers,
            s.student.id,
            [{"line_id": line_ids(s.invoice)[0], "amount": "10.00"}],
        )
    ).json()
    url = f"{API}/fee-payments/{payment['id']}/receipt"
    plain = await client.get(url, params={"format": "html"}, headers=s.headers)
    assert plain.status_code == 200
    assert "<h1>" in plain.text
    assert "ss-print-header" not in plain.text

    await client.put(
        f"{API}/print-templates/fee_receipt",
        headers=s.headers,
        json={"header_html": "<h2>Configured Header</h2>", "footer_html": "<p>Bursar</p>"},
    )
    styled = await client.get(url, params={"format": "html"}, headers=s.headers)
    assert "Configured Header" in styled.text
    assert "Bursar" in styled.text
    assert "<h1>" not in styled.text  # the configured header replaces the default name block
