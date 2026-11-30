"""Categories, stores, suppliers, items and the pickers used by the stock/issue forms."""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Depends, Query, status

from app.core.deps import CurrentUser, DbSession, require_any_permission, require_permission
from app.core.pagination import Page, PageParams, page_params
from app.modules.inventory import masters
from app.modules.inventory.models import InventoryRecipientType
from app.modules.inventory.schemas import (
    InventoryCategoryCreate,
    InventoryCategoryRead,
    InventoryCategoryUpdate,
    InventoryItemCreate,
    InventoryItemOption,
    InventoryItemRead,
    InventoryItemStock,
    InventoryItemUpdate,
    InventoryLookups,
    InventoryRecipientOption,
    InventoryStoreCreate,
    InventoryStoreRead,
    InventoryStoreUpdate,
    InventorySupplierCreate,
    InventorySupplierRead,
    InventorySupplierUpdate,
)

router = APIRouter(prefix="/inventory", tags=["inventory"])
Params = Annotated[PageParams, Depends(page_params)]


def perm(resource: str, action: str) -> Any:
    return Annotated[CurrentUser, Depends(require_permission(resource, action))]


def any_perm(*keys: str) -> Any:
    return Annotated[CurrentUser, Depends(require_any_permission(*keys))]


P_category_view = perm("item_category", "view")
P_category_add = perm("item_category", "add")
P_category_edit = perm("item_category", "edit")
P_category_delete = perm("item_category", "delete")
P_store_view = perm("item_store", "view")
P_store_add = perm("item_store", "add")
P_store_edit = perm("item_store", "edit")
P_store_delete = perm("item_store", "delete")
P_supplier_view = perm("item_supplier", "view")
P_supplier_add = perm("item_supplier", "add")
P_supplier_edit = perm("item_supplier", "edit")
P_supplier_delete = perm("item_supplier", "delete")
P_item_view = perm("item", "view")
P_item_add = perm("item", "add")
P_item_edit = perm("item", "edit")
P_item_delete = perm("item", "delete")
Any_inventory = any_perm(
    "item:view", "item_stock:view", "issue_item:view", "item_category:view", "item_store:view",
    "item_supplier:view", "stock_report:view", "add_item_report:view", "issue_item_report:view",
)  # fmt: skip
Any_item_picker = any_perm(
    "item:view", "item_stock:view", "item_stock:add", "issue_item:view", "issue_item:add",
    "stock_report:view", "add_item_report:view", "issue_item_report:view",
)  # fmt: skip
Any_stock_view = any_perm("item:view", "item_stock:view", "stock_report:view")
Any_issue = any_perm("issue_item:view", "issue_item:add")


# --- Pickers ----------------------------------------------------------------------------------


@router.get(
    "/lookups",
    response_model=InventoryLookups,
    summary="Active categories, stores and suppliers (for form pickers and filters)",
)
async def lookups(db: DbSession, _: Any_inventory) -> InventoryLookups:
    return await masters.lookups(db)


@router.get(
    "/item-options",
    response_model=Page[InventoryItemOption],
    summary="Active items with their stock (in one store when store_id is given)",
)
async def item_options(
    db: DbSession,
    _: Any_item_picker,
    params: Params,
    category_id: Annotated[int | None, Query(ge=1)] = None,
    store_id: Annotated[int | None, Query(ge=1)] = None,
    in_stock_only: bool = False,
) -> Page[InventoryItemOption]:
    return await masters.item_options(
        db, params, category_id=category_id, store_id=store_id, in_stock_only=in_stock_only
    )


@router.get(
    "/recipients",
    response_model=Page[InventoryRecipientOption],
    summary="Staff, students or departments that items can be issued to",
)
async def recipients(
    db: DbSession, _: Any_issue, params: Params, kind: InventoryRecipientType
) -> Page[InventoryRecipientOption]:
    return await masters.recipient_options(db, params, kind)


# --- Categories -------------------------------------------------------------------------------


@router.get("/categories", response_model=Page[InventoryCategoryRead], summary="Item categories")
async def list_categories(
    db: DbSession, _: P_category_view, params: Params, is_active: bool | None = None
) -> Page[InventoryCategoryRead]:
    return await masters.list_categories(db, params, is_active)


@router.post(
    "/categories",
    response_model=InventoryCategoryRead,
    status_code=status.HTTP_201_CREATED,
    summary="Add an item category",
)
async def create_category(
    db: DbSession, actor: P_category_add, body: InventoryCategoryCreate
) -> InventoryCategoryRead:
    return await masters.create_category(db, actor, body)


@router.patch(
    "/categories/{category_id}", response_model=InventoryCategoryRead, summary="Edit a category"
)
async def update_category(
    db: DbSession, actor: P_category_edit, category_id: int, body: InventoryCategoryUpdate
) -> InventoryCategoryRead:
    return await masters.update_category(db, actor, category_id, body)


@router.delete(
    "/categories/{category_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Delete a category (refused while it has items)",
)
async def delete_category(db: DbSession, actor: P_category_delete, category_id: int) -> None:
    await masters.delete_category(db, actor, category_id)


# --- Stores -----------------------------------------------------------------------------------


@router.get("/stores", response_model=Page[InventoryStoreRead], summary="Item stores")
async def list_stores(
    db: DbSession, _: P_store_view, params: Params, is_active: bool | None = None
) -> Page[InventoryStoreRead]:
    return await masters.list_stores(db, params, is_active)


@router.post(
    "/stores",
    response_model=InventoryStoreRead,
    status_code=status.HTTP_201_CREATED,
    summary="Add a store",
)
async def create_store(
    db: DbSession, actor: P_store_add, body: InventoryStoreCreate
) -> InventoryStoreRead:
    return await masters.create_store(db, actor, body)


@router.patch("/stores/{store_id}", response_model=InventoryStoreRead, summary="Edit a store")
async def update_store(
    db: DbSession, actor: P_store_edit, store_id: int, body: InventoryStoreUpdate
) -> InventoryStoreRead:
    return await masters.update_store(db, actor, store_id, body)


@router.delete(
    "/stores/{store_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Delete a store (refused once it has stock history)",
)
async def delete_store(db: DbSession, actor: P_store_delete, store_id: int) -> None:
    await masters.delete_store(db, actor, store_id)


# --- Suppliers --------------------------------------------------------------------------------


@router.get("/suppliers", response_model=Page[InventorySupplierRead], summary="Suppliers")
async def list_suppliers(
    db: DbSession, _: P_supplier_view, params: Params, is_active: bool | None = None
) -> Page[InventorySupplierRead]:
    return await masters.list_suppliers(db, params, is_active)


@router.post(
    "/suppliers",
    response_model=InventorySupplierRead,
    status_code=status.HTTP_201_CREATED,
    summary="Add a supplier",
)
async def create_supplier(
    db: DbSession, actor: P_supplier_add, body: InventorySupplierCreate
) -> InventorySupplierRead:
    return await masters.create_supplier(db, actor, body)


@router.patch(
    "/suppliers/{supplier_id}", response_model=InventorySupplierRead, summary="Edit a supplier"
)
async def update_supplier(
    db: DbSession, actor: P_supplier_edit, supplier_id: int, body: InventorySupplierUpdate
) -> InventorySupplierRead:
    return await masters.update_supplier(db, actor, supplier_id, body)


@router.delete(
    "/suppliers/{supplier_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Delete a supplier (refused once it has stock entries)",
)
async def delete_supplier(db: DbSession, actor: P_supplier_delete, supplier_id: int) -> None:
    await masters.delete_supplier(db, actor, supplier_id)


# --- Items ------------------------------------------------------------------------------------


@router.get("/items", response_model=Page[InventoryItemRead], summary="Items with current stock")
async def list_items(
    db: DbSession,
    _: P_item_view,
    params: Params,
    category_id: Annotated[int | None, Query(ge=1)] = None,
    is_active: bool | None = None,
    low_stock: bool = False,
) -> Page[InventoryItemRead]:
    return await masters.list_items(
        db, params, category_id=category_id, is_active=is_active, low_stock=low_stock
    )


@router.get(
    "/items/low-stock",
    response_model=Page[InventoryItemRead],
    summary="Items at or below their reorder level",
)
async def low_stock(
    db: DbSession,
    _: Any_stock_view,
    params: Params,
    category_id: Annotated[int | None, Query(ge=1)] = None,
) -> Page[InventoryItemRead]:
    return await masters.list_items(
        db, params, category_id=category_id, is_active=True, low_stock=True
    )


@router.post(
    "/items",
    response_model=InventoryItemRead,
    status_code=status.HTTP_201_CREATED,
    summary="Add an item",
)
async def create_item(
    db: DbSession, actor: P_item_add, body: InventoryItemCreate
) -> InventoryItemRead:
    return await masters.create_item(db, actor, body)


@router.get(
    "/items/{item_id}/stock",
    response_model=InventoryItemStock,
    summary="Stock of an item per store (from the ledger)",
)
async def item_stock(db: DbSession, _: Any_stock_view, item_id: int) -> InventoryItemStock:
    return await masters.item_stock(db, item_id)


@router.get("/items/{item_id}", response_model=InventoryItemRead, summary="One item")
async def get_item(db: DbSession, _: P_item_view, item_id: int) -> InventoryItemRead:
    return await masters.item_read(db, item_id)


@router.patch("/items/{item_id}", response_model=InventoryItemRead, summary="Edit an item")
async def update_item(
    db: DbSession, actor: P_item_edit, item_id: int, body: InventoryItemUpdate
) -> InventoryItemRead:
    return await masters.update_item(db, actor, item_id, body)


@router.delete(
    "/items/{item_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Delete an item (refused once it has stock history)",
)
async def delete_item(db: DbSession, actor: P_item_delete, item_id: int) -> None:
    await masters.delete_item(db, actor, item_id)
