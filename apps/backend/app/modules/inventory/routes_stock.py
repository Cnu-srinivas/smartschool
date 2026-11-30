"""Stock-in entries (with attachments), adjustments, the movement ledger and issues."""

from __future__ import annotations

from datetime import date
from typing import Annotated, Any

from fastapi import APIRouter, Depends, File, Query, UploadFile, status
from fastapi.responses import Response

from app.core.deps import CurrentUser, DbSession, require_any_permission, require_permission
from app.core.pagination import Page, PageParams, page_params
from app.core.storage import Storage, get_storage
from app.modules.inventory import issues, stock
from app.modules.inventory.models import (
    InventoryIssueStatus,
    InventoryMovementType,
    InventoryRecipientType,
)
from app.modules.inventory.schemas import (
    InventoryAdjustmentCreate,
    InventoryIssueCreate,
    InventoryIssueRead,
    InventoryIssueReturn,
    InventoryMovementRead,
    InventoryStockEntryCreate,
    InventoryStockEntryRead,
    InventoryStockEntryUpdate,
)

router = APIRouter(prefix="/inventory", tags=["inventory"])
Params = Annotated[PageParams, Depends(page_params)]
StorageDep = Annotated[Storage, Depends(get_storage)]
_BINARY: dict[int | str, dict[str, Any]] = {200: {"content": {"application/octet-stream": {}}}}


def perm(resource: str, action: str) -> Any:
    return Annotated[CurrentUser, Depends(require_permission(resource, action))]


P_stock_view = perm("item_stock", "view")
P_stock_add = perm("item_stock", "add")
P_stock_edit = perm("item_stock", "edit")
P_stock_delete = perm("item_stock", "delete")
P_issue_view = perm("issue_item", "view")
P_issue_add = perm("issue_item", "add")
P_issue_edit = perm("issue_item", "edit")
P_issue_delete = perm("issue_item", "delete")
Any_stock_write = Annotated[
    CurrentUser, Depends(require_any_permission("item_stock:add", "item_stock:edit"))
]


# --- Stock-in entries -------------------------------------------------------------------------


@router.get(
    "/stock-entries",
    response_model=Page[InventoryStockEntryRead],
    summary="Stock-in entries (purchases / receipts)",
)
async def list_entries(
    db: DbSession,
    _: P_stock_view,
    params: Params,
    item_id: Annotated[int | None, Query(ge=1)] = None,
    store_id: Annotated[int | None, Query(ge=1)] = None,
    supplier_id: Annotated[int | None, Query(ge=1)] = None,
    category_id: Annotated[int | None, Query(ge=1)] = None,
    date_from: date | None = None,
    date_to: date | None = None,
) -> Page[InventoryStockEntryRead]:
    return await stock.list_entries(
        db, params, item_id=item_id, store_id=store_id, supplier_id=supplier_id,
        category_id=category_id, date_from=date_from, date_to=date_to,
    )  # fmt: skip


@router.post(
    "/stock-entries",
    response_model=InventoryStockEntryRead,
    status_code=status.HTTP_201_CREATED,
    summary="Add stock (posts an 'in' movement; total computed on the server)",
)
async def create_entry(
    db: DbSession, actor: P_stock_add, body: InventoryStockEntryCreate
) -> InventoryStockEntryRead:
    return await stock.create_entry(db, actor, body)


@router.get(
    "/stock-entries/{entry_id}", response_model=InventoryStockEntryRead, summary="One entry"
)
async def get_entry(db: DbSession, _: P_stock_view, entry_id: int) -> InventoryStockEntryRead:
    return await stock.entry_read(db, entry_id)


@router.patch(
    "/stock-entries/{entry_id}",
    response_model=InventoryStockEntryRead,
    summary="Edit supplier, price, date, reference or description",
)
async def update_entry(
    db: DbSession, actor: P_stock_edit, entry_id: int, body: InventoryStockEntryUpdate
) -> InventoryStockEntryRead:
    return await stock.update_entry(db, actor, entry_id, body)


@router.delete(
    "/stock-entries/{entry_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Reverse an entry (refused if its units were already issued)",
)
async def reverse_entry(db: DbSession, actor: P_stock_delete, entry_id: int) -> None:
    await stock.reverse_entry(db, actor, entry_id)


@router.post(
    "/stock-entries/{entry_id}/attachment",
    response_model=InventoryStockEntryRead,
    summary="Attach the invoice / delivery note (replacing one needs item_stock:edit)",
)
async def upload_attachment(
    db: DbSession,
    actor: Any_stock_write,
    storage: StorageDep,
    entry_id: int,
    file: Annotated[UploadFile, File()],
) -> InventoryStockEntryRead:
    return await stock.upload_attachment(db, storage, actor, entry_id, file)


@router.get(
    "/stock-entries/{entry_id}/attachment",
    response_class=Response,
    responses=_BINARY,
    summary="Download the entry's attachment",
)
async def download_attachment(
    db: DbSession, _: P_stock_view, storage: StorageDep, entry_id: int
) -> Response:
    return await stock.attachment_response(db, storage, entry_id)


@router.delete(
    "/stock-entries/{entry_id}/attachment",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Remove the entry's attachment",
)
async def remove_attachment(db: DbSession, actor: P_stock_edit, entry_id: int) -> None:
    await stock.remove_attachment(db, actor, entry_id)


# --- Adjustments and ledger -------------------------------------------------------------------


@router.post(
    "/stock-adjustments",
    response_model=InventoryMovementRead,
    status_code=status.HTTP_201_CREATED,
    summary="Correct stock (+/-) with a reason; cannot go below zero",
)
async def adjust(
    db: DbSession, actor: P_stock_edit, body: InventoryAdjustmentCreate
) -> InventoryMovementRead:
    return await stock.adjust(db, actor, body)


@router.get(
    "/movements",
    response_model=Page[InventoryMovementRead],
    summary="The stock ledger (in / issue / return / adjustment)",
)
async def list_movements(
    db: DbSession,
    _: P_stock_view,
    params: Params,
    item_id: Annotated[int | None, Query(ge=1)] = None,
    store_id: Annotated[int | None, Query(ge=1)] = None,
    movement_type: InventoryMovementType | None = None,
    date_from: date | None = None,
    date_to: date | None = None,
) -> Page[InventoryMovementRead]:
    return await stock.list_movements(
        db, params, item_id=item_id, store_id=store_id, movement_type=movement_type,
        date_from=date_from, date_to=date_to,
    )  # fmt: skip


# --- Issues -----------------------------------------------------------------------------------


@router.get("/issues", response_model=Page[InventoryIssueRead], summary="Issued items")
async def list_issues(
    db: DbSession,
    _: P_issue_view,
    params: Params,
    issue_status: Annotated[InventoryIssueStatus | None, Query(alias="status")] = None,
    item_id: Annotated[int | None, Query(ge=1)] = None,
    store_id: Annotated[int | None, Query(ge=1)] = None,
    recipient_type: InventoryRecipientType | None = None,
    overdue: bool = False,
) -> Page[InventoryIssueRead]:
    return await issues.list_issues(
        db, params, overdue=overdue, status=issue_status, item_id=item_id, store_id=store_id,
        recipient_type=recipient_type,
    )  # fmt: skip


@router.post(
    "/issues",
    response_model=InventoryIssueRead,
    status_code=status.HTTP_201_CREATED,
    summary="Issue items (refused beyond the stock of the store, checked under lock)",
)
async def create_issue(
    db: DbSession, actor: P_issue_add, body: InventoryIssueCreate
) -> InventoryIssueRead:
    return await issues.create_issue(db, actor, body)


@router.get("/issues/{issue_id}", response_model=InventoryIssueRead, summary="One issue")
async def get_issue(db: DbSession, _: P_issue_view, issue_id: int) -> InventoryIssueRead:
    return await issues.get_issue(db, issue_id)


@router.post(
    "/issues/{issue_id}/return",
    response_model=InventoryIssueRead,
    summary="Return issued items (all or part)",
)
async def return_issue(
    db: DbSession, actor: P_issue_edit, issue_id: int, body: InventoryIssueReturn
) -> InventoryIssueRead:
    return await issues.return_issue(db, actor, issue_id, body)


@router.delete(
    "/issues/{issue_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Cancel an issue entered by mistake (stock goes back)",
)
async def cancel_issue(db: DbSession, actor: P_issue_delete, issue_id: int) -> None:
    await issues.cancel_issue(db, actor, issue_id)
