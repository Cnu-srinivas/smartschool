"""Inventory reports (JSON pages or CSV): stock (from the ledger), stock-in, issues."""

from __future__ import annotations

from datetime import date
from typing import Any

from fastapi.responses import Response
from sqlalchemy import and_, func, literal, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.pagination import Page, PageParams, apply_sort, paginate
from app.modules.inventory import calc
from app.modules.inventory import repository as repo
from app.modules.inventory.common import CSV_ROW_LIMIT, check_range, csv_response, today
from app.modules.inventory.issues import ISSUE_SORT, issue_read, issues_filtered
from app.modules.inventory.models import (
    InventoryCategory,
    InventoryIssue,
    InventoryItem,
    InventoryMovementType,
    InventoryStockEntry,
    InventoryStockMovement,
)
from app.modules.inventory.schemas import (
    InventoryIssueRead,
    InventoryStockEntryRead,
    InventoryStockReportRow,
)
from app.modules.inventory.stock import ENTRY_SORT, entries_filtered, entry_row

STOCK_SORT: dict[str, Any] = {
    "item_name": func.lower(InventoryItem.name),
    "category_name": func.lower(InventoryCategory.name),
}


def _stock_stmt(
    search: str | None,
    *,
    date_from: date | None,
    date_to: date | None,
    store_id: int | None,
    category_id: int | None,
) -> Any:
    check_range(date_from, date_to)
    m = InventoryStockMovement
    in_period = [
        cond
        for cond in (
            m.movement_date >= date_from if date_from else None,
            m.movement_date <= date_to if date_to else None,
        )
        if cond is not None
    ]

    def total(*conditions: Any) -> Any:
        where = and_(*conditions) if conditions else None
        expr = func.sum(m.quantity).filter(where) if where is not None else func.sum(m.quantity)
        return func.coalesce(expr, 0)

    join_on = [m.item_id == InventoryItem.id]
    if store_id is not None:
        join_on.append(m.store_id == store_id)
    opening = total(m.movement_date < date_from) if date_from else literal(0)
    stmt = (
        select(
            InventoryItem,
            InventoryCategory.name,
            opening,
            total(m.movement_type == InventoryMovementType.IN, *in_period),
            -total(m.movement_type == InventoryMovementType.ISSUE, *in_period),
            total(m.movement_type == InventoryMovementType.RETURN, *in_period),
            total(m.movement_type == InventoryMovementType.ADJUSTMENT, *in_period),
        )
        .join(InventoryCategory, InventoryCategory.id == InventoryItem.category_id)
        .outerjoin(m, and_(*join_on))
        .where(InventoryItem.deleted_at.is_(None))
        .group_by(InventoryItem.id, InventoryCategory.name)
    )
    if category_id is not None:
        stmt = stmt.where(InventoryItem.category_id == category_id)
    if search:
        stmt = stmt.where(repo.ilike(InventoryItem.name, search))
    return stmt


def _stock_row(row: Any) -> InventoryStockReportRow:
    item: InventoryItem = row[0]
    period = calc.StockPeriod(*(int(v) for v in row[2:7]))
    return InventoryStockReportRow(
        item_id=item.id,
        item_name=item.name,
        category_name=row[1],
        unit=item.unit,
        reorder_level=item.reorder_level,
        opening=period.opening,
        stock_in=period.stock_in,
        issued=period.issued,
        returned=period.returned,
        adjusted=period.adjusted,
        closing=period.closing,
        low_stock=calc.is_low_stock(period.closing, item.reorder_level),
    )


async def stock_report(
    db: AsyncSession, params: PageParams, **filters: Any
) -> Page[InventoryStockReportRow]:
    stmt = _stock_stmt(params.search, **filters)
    stmt = apply_sort(stmt, params.sort or "item_name", STOCK_SORT, [InventoryItem.id])
    rows, total = await paginate(db, stmt, params, scalars=False)
    return Page[InventoryStockReportRow](
        items=[_stock_row(r) for r in rows], total=total, page=params.page, size=params.size
    )


async def stock_report_csv(db: AsyncSession, search: str | None, **filters: Any) -> Response:
    stmt = _stock_stmt(search, **filters)
    stmt = apply_sort(stmt, "item_name", STOCK_SORT, [InventoryItem.id]).limit(CSV_ROW_LIMIT)
    rows = [_stock_row(r) for r in (await db.execute(stmt)).all()]
    header = (
        "Item", "Category", "Unit", "Reorder level", "Opening", "Stock in", "Issued",
        "Returned", "Adjusted", "Closing", "Low stock",
    )  # fmt: skip
    return csv_response(
        header,
        (
            (
                r.item_name, r.category_name, r.unit, r.reorder_level, r.opening, r.stock_in,
                r.issued, r.returned, r.adjusted, r.closing, "yes" if r.low_stock else "no",
            )
            for r in rows
        ),
        "inventory-stock-report.csv",
    )  # fmt: skip


async def stock_in_report(
    db: AsyncSession, params: PageParams, **filters: Any
) -> Page[InventoryStockEntryRead]:
    stmt = entries_filtered(params.search, **filters)
    stmt = apply_sort(stmt, params.sort or "-entry_date", ENTRY_SORT, [InventoryStockEntry.id])
    rows, total = await paginate(db, stmt, params, scalars=False)
    return Page[InventoryStockEntryRead](
        items=[entry_row(r) for r in rows], total=total, page=params.page, size=params.size
    )


async def stock_in_report_csv(db: AsyncSession, search: str | None, **filters: Any) -> Response:
    stmt = entries_filtered(search, **filters)
    stmt = apply_sort(stmt, "-entry_date", ENTRY_SORT, [InventoryStockEntry.id]).limit(
        CSV_ROW_LIMIT
    )
    rows = [entry_row(r) for r in (await db.execute(stmt)).all()]
    header = (
        "Date", "Item", "Category", "Store", "Supplier", "Quantity", "Unit", "Unit price",
        "Total", "Reference",
    )  # fmt: skip
    return csv_response(
        header,
        (
            (
                r.entry_date, r.item_name, r.category_name, r.store_name, r.supplier_name,
                r.quantity, r.unit, r.unit_price, r.total_amount, r.reference,
            )
            for r in rows
        ),
        "inventory-stock-in-report.csv",
    )  # fmt: skip


async def issue_report(
    db: AsyncSession, params: PageParams, *, overdue: bool = False, **filters: Any
) -> Page[InventoryIssueRead]:
    on = await today(db)
    stmt = issues_filtered(params.search, overdue_on=on if overdue else None, **filters)
    stmt = apply_sort(stmt, params.sort or "-issued_on", ISSUE_SORT, [InventoryIssue.id])
    rows, total = await paginate(db, stmt, params, scalars=False)
    return Page[InventoryIssueRead](
        items=[issue_read(r, on) for r in rows], total=total, page=params.page, size=params.size
    )


async def issue_report_csv(
    db: AsyncSession, search: str | None, *, overdue: bool = False, **filters: Any
) -> Response:
    on = await today(db)
    stmt = issues_filtered(search, overdue_on=on if overdue else None, **filters)
    stmt = apply_sort(stmt, "-issued_on", ISSUE_SORT, [InventoryIssue.id]).limit(CSV_ROW_LIMIT)
    rows = [issue_read(r, on) for r in (await db.execute(stmt)).all()]
    header = (
        "Issued on", "Item", "Category", "Store", "Recipient type", "Recipient", "Quantity",
        "Returned", "Expected return", "Returned on", "Status", "Overdue", "Issued by", "Note",
    )  # fmt: skip
    return csv_response(
        header,
        (
            (
                r.issued_on, r.item_name, r.category_name, r.store_name, r.recipient_type.value,
                r.recipient_name, r.quantity, r.returned_quantity, r.expected_return_on,
                r.returned_on, r.status.value, "yes" if r.overdue else "no", r.issued_by, r.note,
            )
            for r in rows
        ),
        "inventory-issue-report.csv",
    )  # fmt: skip
