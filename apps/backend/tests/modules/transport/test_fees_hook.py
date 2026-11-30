"""The additive fees API used by transport and hostel (``fees.service.sync_external_lines``)."""

from __future__ import annotations

from datetime import date
from decimal import Decimal

import httpx
import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import Conflict, ValidationFailed
from app.modules.fees import service as fees_service
from app.modules.fees.models import FeeInvoice, InvoiceStatus
from tests.factories import Factory
from tests.modules.transport.helpers import API, future_year, ok, pay, year_headers

pytestmark = pytest.mark.asyncio
NONE = {"kind": "none"}


def line(amount: str, day: int, line_id: int | None = None) -> fees_service.ExternalLine:
    return fees_service.ExternalLine(
        description=f"Test {day}",
        amount=Decimal(amount),
        due_date=date(2030, 4, day),
        fine_rule=NONE,
        line_id=line_id,
    )


async def test_external_lines_money_rules(
    client: httpx.AsyncClient,
    db: AsyncSession,
    factory: Factory,
    superadmin_headers: dict[str, str],
) -> None:
    year = await future_year(factory)
    student = await factory.student()
    enrollment = await factory.enrollment(student, year=year)
    first, second = await fees_service.sync_external_lines(
        db,
        None,
        enrollment_id=enrollment.id,
        source="transport",
        lines=[line("10.00", 5), line("20.00", 6)],
    )
    await db.commit()
    states = await fees_service.external_line_states(db, [first, second])
    assert states[first].status == "unpaid"
    assert not states[first].locked
    invoice = await db.get(FeeInvoice, states[first].invoice_id)
    assert invoice is not None
    assert invoice.title == "Transport fees"
    assert invoice.fee_structure_id is None

    # Pay the first line: it is locked from now on.
    await pay(client, year_headers(superadmin_headers, year), student, first, "10.00")
    states = await fees_service.external_line_states(db, [first, second])
    assert states[first].locked
    assert states[first].status == "paid"
    with pytest.raises(Conflict) as locked:
        await fees_service.sync_external_lines(
            db,
            None,
            enrollment_id=enrollment.id,
            source="transport",
            lines=[line("15.00", 5, first)],
        )
    assert locked.value.code == "line_locked"
    with pytest.raises(Conflict):
        await fees_service.sync_external_lines(
            db, None, enrollment_id=enrollment.id, source="transport", remove_line_ids=[first]
        )
    # Unchanged locked lines and untouched lines are fine.
    ids = await fees_service.sync_external_lines(
        db,
        None,
        enrollment_id=enrollment.id,
        source="transport",
        lines=[line("10.00", 5, first), line("25.00", 7, second)],
    )
    assert ids == [first, second]
    assert (await fees_service.external_line_states(db, [second]))[second].amount == Decimal(
        "25.00"
    )

    # Lines of another enrollment are refused.
    other = await factory.enrollment(await factory.student(), year=year)
    with pytest.raises(ValidationFailed) as foreign:
        await fees_service.sync_external_lines(
            db, None, enrollment_id=other.id, source="transport", remove_line_ids=[second]
        )
    assert foreign.value.code == "unknown_lines"


async def test_removing_the_last_line_cancels_the_invoice(
    db: AsyncSession, factory: Factory
) -> None:
    year = await future_year(factory)
    enrollment = await factory.enrollment(await factory.student(), year=year)
    [only] = await fees_service.sync_external_lines(
        db, None, enrollment_id=enrollment.id, source="hostel", lines=[line("99.00", 9)]
    )
    state = (await fees_service.external_line_states(db, [only]))[only]
    await fees_service.sync_external_lines(
        db, None, enrollment_id=enrollment.id, source="hostel", remove_line_ids=[only]
    )
    invoice = await db.get(FeeInvoice, state.invoice_id)
    assert invoice is not None
    assert invoice.status is InvoiceStatus.CANCELLED
    assert invoice.title == "Hostel fees"
    with pytest.raises(ValueError, match="Unknown external fee source"):
        await fees_service.sync_external_lines(db, None, enrollment_id=enrollment.id, source="x")


async def test_fee_type_is_reused_and_reports_group_by_it(
    client: httpx.AsyncClient,
    db: AsyncSession,
    factory: Factory,
    superadmin_headers: dict[str, str],
) -> None:
    year = await future_year(factory)
    for _ in range(2):
        enrollment = await factory.enrollment(await factory.student(), year=year)
        await fees_service.sync_external_lines(
            db, None, enrollment_id=enrollment.id, source="transport", lines=[line("5.00", 3)]
        )
    await db.commit()
    types = ok(
        await client.get(f"{API}/fee-types", params={"q": "transport"}, headers=superadmin_headers)
    )
    assert [t["code"] for t in types["items"]].count("transport") == 1
