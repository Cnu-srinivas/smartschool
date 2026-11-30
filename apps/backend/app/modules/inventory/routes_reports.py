"""Inventory reports: JSON pages, or ``?format=csv`` for the whole filtered list."""

from __future__ import annotations

from datetime import date
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, Query

from app.core.deps import CurrentUser, DbSession, require_permission
from app.core.pagination import Page, PageParams, page_params
from app.modules.inventory import reports
from app.modules.inventory.models import InventoryIssueStatus, InventoryRecipientType
from app.modules.inventory.schemas import (
    InventoryIssueRead,
    InventoryStockEntryRead,
    InventoryStockReportRow,
)

router = APIRouter(prefix="/inventory/reports", tags=["inventory"])
Params = Annotated[PageParams, Depends(page_params)]
Format = Annotated[Literal["json", "csv"], Query(alias="format")]
_CSV: dict[int | str, dict[str, Any]] = {200: {"content": {"text/csv": {}}}}


def perm(resource: str, action: str) -> Any:
    return Annotated[CurrentUser, Depends(require_permission(resource, action))]


P_stock_report = perm("stock_report", "view")
P_add_item_report = perm("add_item_report", "view")
P_issue_item_report = perm("issue_item_report", "view")


@router.get(
    "/stock",
    response_model=Page[InventoryStockReportRow],
    responses=_CSV,
    summary="Stock report: opening, in, issued, returned, adjusted and closing per item",
)
async def stock_report(
    db: DbSession,
    _: P_stock_report,
    params: Params,
    date_from: date | None = None,
    date_to: date | None = None,
    store_id: Annotated[int | None, Query(ge=1)] = None,
    category_id: Annotated[int | None, Query(ge=1)] = None,
    fmt: Format = "json",
) -> Any:
    filters = {
        "date_from": date_from,
        "date_to": date_to,
        "store_id": store_id,
        "category_id": category_id,
    }
    if fmt == "csv":
        return await reports.stock_report_csv(db, params.search, **filters)
    return await reports.stock_report(db, params, **filters)


@router.get(
    "/stock-in",
    response_model=Page[InventoryStockEntryRead],
    responses=_CSV,
    summary="Add item report: stock-in entries in the period",
)
async def stock_in_report(
    db: DbSession,
    _: P_add_item_report,
    params: Params,
    date_from: date | None = None,
    date_to: date | None = None,
    store_id: Annotated[int | None, Query(ge=1)] = None,
    supplier_id: Annotated[int | None, Query(ge=1)] = None,
    category_id: Annotated[int | None, Query(ge=1)] = None,
    fmt: Format = "json",
) -> Any:
    filters = {
        "date_from": date_from,
        "date_to": date_to,
        "store_id": store_id,
        "supplier_id": supplier_id,
        "category_id": category_id,
    }
    if fmt == "csv":
        return await reports.stock_in_report_csv(db, params.search, **filters)
    return await reports.stock_in_report(db, params, **filters)


@router.get(
    "/issues",
    response_model=Page[InventoryIssueRead],
    responses=_CSV,
    summary="Issue item report: issues in the period (overdue = past expected return)",
)
async def issue_report(
    db: DbSession,
    _: P_issue_item_report,
    params: Params,
    date_from: date | None = None,
    date_to: date | None = None,
    recipient_type: InventoryRecipientType | None = None,
    issue_status: Annotated[InventoryIssueStatus | None, Query(alias="status")] = None,
    category_id: Annotated[int | None, Query(ge=1)] = None,
    overdue: bool = False,
    fmt: Format = "json",
) -> Any:
    filters: dict[str, Any] = {
        "date_from": date_from,
        "date_to": date_to,
        "recipient_type": recipient_type,
        "status": issue_status,
        "category_id": category_id,
        "overdue": overdue,
    }
    if fmt == "csv":
        return await reports.issue_report_csv(db, params.search, **filters)
    return await reports.issue_report(db, params, **filters)
