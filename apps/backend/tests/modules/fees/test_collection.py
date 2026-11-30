from __future__ import annotations

import asyncio
from datetime import date, timedelta

import pytest
from sqlalchemy import delete, select, text
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine
from sqlalchemy.pool import NullPool

from app.core import pdf
from app.core.db import utcnow
from app.core.errors import ValidationFailed
from app.modules.academic_years.models import AcademicYear
from app.modules.core_academics.models import ClassSection, SchoolClass, Section
from app.modules.core_students.models import Enrollment, Student
from app.modules.fees import collection
from app.modules.fees.models import (
    FeeInvoice,
    FeeInvoiceLine,
    FeePayment,
    FeePaymentAllocation,
    FeeReceiptSequence,
    LineKind,
    PaymentMethod,
    PaymentSource,
)
from app.modules.fees.schemas import AllocationInput
from app.modules.settings.models import SchoolSettings
from tests.conftest import TEST_DATABASE_URL
from tests.modules.fees.helpers import API, build, collect, line_ids


async def test_collect_allocates_across_lines(client, factory, headers_for) -> None:
    s = await build(client, factory)
    first, second = line_ids(s.invoice)
    cashier = await headers_for("collect_fees:view", "collect_fees:add")
    r = await collect(
        client,
        cashier,
        s.student.id,
        [{"line_id": first, "amount": "400.00"}, {"line_id": second, "amount": "500.00"}],
        expected_total="900.00",
    )
    assert r.status_code == 201, r.text
    p = r.json()
    assert p["amount"] == "900.00"
    assert p["unallocated_amount"] == "0.00"
    assert p["method"] == "cash"
    assert p["source"] == "counter"
    assert {a["invoice_line_id"]: a["amount"] for a in p["allocations"]} == {
        first: "400.00",
        second: "500.00",
    }
    account = await client.get(f"{API}/fee-collection/students/{s.student.id}", headers=cashier)
    assert account.json()["total_balance"] == "600.00"
    logs = await client.get(
        f"{API}/audit-logs",
        headers=s.headers,
        params={"entity_type": "fee_payment", "entity_id": str(p["id"])},
    )
    assert logs.json()["items"][0]["action"] == "collect"


async def test_over_allocation_and_validation(client, factory, headers_for) -> None:
    s = await build(client, factory)
    first, _ = line_ids(s.invoice)
    r = await collect(client, s.headers, s.student.id, [{"line_id": first, "amount": "1000.01"}])
    assert r.status_code == 422
    assert r.json()["error"]["code"] == "over_allocation"
    r = await collect(
        client,
        s.headers,
        s.student.id,
        [{"line_id": first, "amount": "10.00"}],
        expected_total="11.00",
    )
    assert r.status_code == 409
    assert r.json()["error"]["code"] == "total_mismatch"
    other = await build(client, factory)
    r = await collect(
        client, s.headers, s.student.id, [{"line_id": line_ids(other.invoice)[0], "amount": "1.00"}]
    )
    assert r.json()["error"]["code"] == "unknown_lines"
    r = await collect(
        client, s.headers, s.student.id, [{"line_id": first, "amount": "1.00"}], method="cheque"
    )
    assert r.status_code == 422  # cheque needs a reference
    r = await collect(
        client, s.headers, s.student.id, [{"line_id": first, "amount": "1.00"}], method="online"
    )
    assert r.json()["error"]["code"] == "invalid_method"
    future = (date.today() + timedelta(days=1)).isoformat()
    r = await collect(
        client, s.headers, s.student.id, [{"line_id": first, "amount": "1.00"}], paid_on=future
    )
    assert r.json()["error"]["code"] == "future_date"
    r = await collect(client, s.headers, s.student.id, [{"line_id": first, "amount": "0"}])
    assert r.status_code == 422
    r = await collect(
        client,
        s.headers,
        s.student.id,
        [{"line_id": first, "amount": "1.00"}, {"line_id": first, "amount": "1.00"}],
    )
    assert r.status_code == 422
    viewer = await headers_for("collect_fees:view")
    r = await collect(client, viewer, s.student.id, [{"line_id": first, "amount": "1.00"}])
    assert r.status_code == 403


async def test_collect_with_fine_posts_fine_line(client, factory) -> None:
    due = date.today() - timedelta(days=4)
    s = await build(
        client,
        factory,
        amounts=("100.00",),
        due=due,
        fine_rule={"kind": "fixed", "amount": "25.00"},
    )
    (line,) = line_ids(s.invoice)
    r = await collect(
        client,
        s.headers,
        s.student.id,
        [{"line_id": line, "amount": "100.00", "fine_amount": "30.00"}],
    )
    assert r.json()["error"]["code"] == "fine_exceeds_due"
    r = await collect(
        client,
        s.headers,
        s.student.id,
        [{"line_id": line, "amount": "100.00", "fine_amount": "10.00"}],
    )
    assert r.status_code == 201, r.text
    assert r.json()["amount"] == "110.00"
    invoice = (await client.get(f"{API}/fee-invoices/{s.invoice['id']}", headers=s.headers)).json()
    fine = next(ln for ln in invoice["lines"] if ln["kind"] == "fine")
    assert fine["amount"] == "25.00"
    assert fine["paid_amount"] == "10.00"
    assert fine["balance"] == "15.00"
    parent = next(ln for ln in invoice["lines"] if ln["id"] == line)
    assert parent["balance"] == "0.00"
    assert parent["accrued_fine"] == "0.00"
    # the rest of the posted fine can still be paid, via the fine line itself
    r = await collect(client, s.headers, s.student.id, [{"line_id": fine["id"], "amount": "15.00"}])
    assert r.status_code == 201
    r = await collect(
        client, s.headers, s.student.id, [{"line_id": fine["id"], "fine_amount": "1.00"}]
    )
    assert r.json()["error"]["code"] in {"invalid_fine_allocation", "fine_exceeds_due"}


async def test_receipt_numbers_are_sequential_per_year(client, factory, db) -> None:
    s = await build(client, factory)
    first, _ = line_ids(s.invoice)
    numbers = []
    for _ in range(3):
        r = await collect(client, s.headers, s.student.id, [{"line_id": first, "amount": "10.00"}])
        numbers.append(r.json()["receipt_no"])
    seqs = [int(n.rsplit("/", 1)[1]) for n in numbers]
    assert seqs == [seqs[0], seqs[0] + 1, seqs[0] + 2]
    assert all(n.startswith(f"{s.year.name}/") for n in numbers)
    # a failed collection does not consume a number
    await collect(client, s.headers, s.student.id, [{"line_id": first, "amount": "99999.00"}])
    r = await collect(client, s.headers, s.student.id, [{"line_id": first, "amount": "10.00"}])
    assert int(r.json()["receipt_no"].rsplit("/", 1)[1]) == seqs[0] + 3


async def test_reversal(client, factory, headers_for) -> None:
    s = await build(client, factory)
    first, _ = line_ids(s.invoice)
    p = (
        await collect(client, s.headers, s.student.id, [{"line_id": first, "amount": "300.00"}])
    ).json()
    cashier = await headers_for("collect_fees:view", "collect_fees:add")
    r = await client.post(
        f"{API}/fee-payments/{p['id']}/reverse", json={"reason": "Wrong student"}, headers=cashier
    )
    assert r.status_code == 403
    r = await client.post(
        f"{API}/fee-payments/{p['id']}/reverse", json={"reason": ""}, headers=s.headers
    )
    assert r.status_code == 422
    r = await client.post(
        f"{API}/fee-payments/{p['id']}/reverse", json={"reason": "Wrong student"}, headers=s.headers
    )
    assert r.status_code == 200
    assert r.json()["status"] == "reversed"
    assert r.json()["reversal_reason"] == "Wrong student"
    again = await client.post(
        f"{API}/fee-payments/{p['id']}/reverse", json={"reason": "again"}, headers=s.headers
    )
    assert again.json()["error"]["code"] == "already_reversed"
    account = await client.get(f"{API}/fee-collection/students/{s.student.id}", headers=s.headers)
    assert account.json()["total_balance"] == "1500.00"
    still_there = await client.get(f"{API}/fee-payments/{p['id']}", headers=s.headers)
    assert still_there.status_code == 200
    listed = await client.get(
        f"{API}/fee-payments", params={"status": "reversed"}, headers=s.headers
    )
    assert p["id"] in [x["id"] for x in listed.json()["items"]]


async def test_payment_search_and_receipt(client, factory, headers_for, monkeypatch) -> None:
    s = await build(client, factory)
    p = (
        await collect(
            client,
            s.headers,
            s.student.id,
            [{"line_id": line_ids(s.invoice)[0], "amount": "50.00"}],
            method="bank_transfer",
            reference="UTR123",
        )
    ).json()
    searcher = await headers_for("search_fees_payment:view")
    r = await client.get(f"{API}/fee-payments", params={"q": "UTR123"}, headers=searcher)
    assert [x["id"] for x in r.json()["items"]] == [p["id"]]
    r = await client.get(
        f"{API}/fee-payments",
        params={"method": "cash", "student_id": s.student.id},
        headers=searcher,
    )
    assert r.json()["total"] == 0
    assert (await client.get(f"{API}/fee-payments", headers=await headers_for())).status_code == 403
    html = await client.get(
        f"{API}/fee-payments/{p['id']}/receipt", params={"format": "html"}, headers=searcher
    )
    assert html.status_code == 200
    assert p["receipt_no"] in html.text
    assert "UTR123" in html.text
    monkeypatch.setattr(pdf, "_html_to_pdf", lambda html: b"%PDF-1.7 fake " + html[:10].encode())
    r = await client.get(f"{API}/fee-payments/{p['id']}/receipt", headers=searcher)
    assert r.status_code == 200
    assert r.headers["content-type"] == "application/pdf"
    assert r.content.startswith(b"%PDF")

    def broken(html: str) -> bytes:
        raise OSError("no pango")

    monkeypatch.setattr(pdf, "_html_to_pdf", broken)
    r = await client.get(f"{API}/fee-payments/{p['id']}/receipt", headers=searcher)
    assert r.status_code == 503
    assert r.json()["error"]["code"] == "pdf_unavailable"


# --- Concurrency: two real sessions/connections -------------------------------------------------


@pytest.fixture
async def committed_line():  # type: ignore[no-untyped-def]
    """A student with one 100.00 line, committed (visible to other connections)."""
    engine = create_async_engine(TEST_DATABASE_URL, poolclass=NullPool)
    ids: dict[str, int] = {}
    async with AsyncSession(engine, expire_on_commit=False) as db:
        settings = (await db.execute(select(SchoolSettings))).scalar_one()
        year = await db.get(AcademicYear, settings.current_academic_year_id)
        assert year is not None
        tag = utcnow().strftime("%H%M%S%f")
        klass, sec = SchoolClass(name=f"CC{tag}"), Section(name=f"CS{tag}")
        student = Student(admission_no=f"CONC{tag}", first_name="Conc")
        db.add_all([klass, sec, student])
        await db.flush()
        cs = ClassSection(class_id=klass.id, section_id=sec.id)
        db.add(cs)
        await db.flush()
        enrollment = Enrollment(
            student_id=student.id, academic_year_id=year.id, class_section_id=cs.id
        )
        db.add(enrollment)
        await db.flush()
        invoice = FeeInvoice(
            student_id=student.id,
            enrollment_id=enrollment.id,
            academic_year_id=year.id,
            title="Concurrency",
        )
        db.add(invoice)
        await db.flush()
        line = FeeInvoiceLine(
            invoice_id=invoice.id,
            kind=LineKind.FEE,
            description="Tuition",
            amount=100,
            due_date=date.today(),
        )
        db.add(line)
        await db.commit()
        ids = {
            "student": student.id,
            "line": line.id,
            "invoice": invoice.id,
            "enrollment": enrollment.id,
            "cs": cs.id,
            "class": klass.id,
            "section": sec.id,
        }
    yield engine, ids
    async with AsyncSession(engine) as db:
        payment_ids = select(FeePaymentAllocation.payment_id).where(
            FeePaymentAllocation.invoice_line_id == ids["line"]
        )
        pids = list((await db.execute(payment_ids)).scalars())
        await db.execute(
            delete(FeePaymentAllocation).where(FeePaymentAllocation.payment_id.in_(pids))
        )
        await db.execute(delete(FeePayment).where(FeePayment.id.in_(pids)))
        await db.execute(delete(FeeInvoiceLine).where(FeeInvoiceLine.id == ids["line"]))
        await db.execute(delete(FeeInvoice).where(FeeInvoice.id == ids["invoice"]))
        await db.execute(delete(Enrollment).where(Enrollment.id == ids["enrollment"]))
        await db.execute(delete(ClassSection).where(ClassSection.id == ids["cs"]))
        await db.execute(delete(Student).where(Student.id == ids["student"]))
        await db.execute(delete(SchoolClass).where(SchoolClass.id == ids["class"]))
        await db.execute(delete(Section).where(Section.id == ids["section"]))
        await db.execute(
            text(
                "DELETE FROM audit_logs WHERE entity_type = 'fee_payment' AND actor_user_id IS NULL"
            )
        )
        await db.commit()
    await engine.dispose()


async def test_concurrent_collection_cannot_double_collect(committed_line) -> None:  # type: ignore[no-untyped-def]
    engine, ids = committed_line
    started = asyncio.Event()

    async def pay(hold: bool) -> str:
        async with AsyncSession(engine, expire_on_commit=False) as db:
            try:
                await collection.record_payment(
                    db,
                    actor=None,
                    student_id=ids["student"],
                    allocations=[AllocationInput(line_id=ids["line"], amount=100)],
                    method=PaymentMethod.CASH,
                    source=PaymentSource.COUNTER,
                    paid_at=utcnow(),
                    collected_by_id=None,
                )
                if hold:  # keep the row lock while the other session tries
                    started.set()
                    await asyncio.sleep(0.5)
                await db.commit()
                return "ok"
            except ValidationFailed as exc:
                await db.rollback()
                return exc.code

    async def second() -> str:
        await started.wait()
        return await pay(False)

    results = await asyncio.gather(pay(True), second())
    assert sorted(results) == ["ok", "over_allocation"]
    async with AsyncSession(engine) as db:
        line = await db.get(FeeInvoiceLine, ids["line"])
        assert line is not None
        assert str(line.paid_amount) == "100.00"
        count = await db.scalar(
            select(FeePaymentAllocation.id)
            .where(FeePaymentAllocation.invoice_line_id == ids["line"])
            .limit(5)
        )
        assert count is not None
    _ = FeeReceiptSequence  # sequence row is shared by design; left in place
