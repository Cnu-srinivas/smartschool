"""Pydantic request/response models for the inventory module (names prefixed ``Inventory``)."""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from typing import Annotated

from pydantic import BaseModel, EmailStr, Field, model_validator

from app.core.schemas import InputModel, ORMModel
from app.modules.inventory.models import (
    InventoryIssueStatus,
    InventoryMovementType,
    InventoryRecipientType,
)

Money = Annotated[Decimal, Field(ge=0, max_digits=12, decimal_places=2)]
Quantity = Annotated[int, Field(ge=1, le=1_000_000)]
Name = Annotated[str, Field(min_length=1, max_length=100)]
Text = Annotated[str, Field(max_length=2000)]

# --- Masters ----------------------------------------------------------------------------------


class InventoryCategoryCreate(InputModel):
    name: Name
    description: Text | None = None
    is_active: bool = True


class InventoryCategoryUpdate(InputModel):
    name: Name | None = None
    description: Text | None = None
    is_active: bool | None = None


class InventoryCategoryRead(ORMModel):
    id: int
    name: str
    description: str | None
    is_active: bool
    item_count: int = 0


class InventoryStoreCreate(InputModel):
    name: Name
    code: str = Field(min_length=1, max_length=50, pattern=r"^[A-Za-z0-9][A-Za-z0-9_\-]*$")
    description: Text | None = None
    is_active: bool = True


class InventoryStoreUpdate(InputModel):
    name: Name | None = None
    code: str | None = Field(
        None, min_length=1, max_length=50, pattern=r"^[A-Za-z0-9][A-Za-z0-9_\-]*$"
    )
    description: Text | None = None
    is_active: bool | None = None


class InventoryStoreRead(ORMModel):
    id: int
    name: str
    code: str
    description: str | None
    is_active: bool


class _SupplierFields(InputModel):
    phone: str | None = Field(None, max_length=30)
    email: EmailStr | None = None
    address: Text | None = None
    contact_person_name: str | None = Field(None, max_length=150)
    contact_person_phone: str | None = Field(None, max_length=30)
    contact_person_email: EmailStr | None = None
    description: Text | None = None


class InventorySupplierCreate(_SupplierFields):
    name: str = Field(min_length=1, max_length=150)
    is_active: bool = True


class InventorySupplierUpdate(_SupplierFields):
    name: str | None = Field(None, min_length=1, max_length=150)
    is_active: bool | None = None


class InventorySupplierRead(ORMModel):
    id: int
    name: str
    phone: str | None
    email: str | None
    address: str | None
    contact_person_name: str | None
    contact_person_phone: str | None
    contact_person_email: str | None
    description: str | None
    is_active: bool


class InventoryItemCreate(InputModel):
    category_id: int = Field(ge=1)
    name: str = Field(min_length=1, max_length=150)
    unit: str = Field(min_length=1, max_length=30)
    reorder_level: int = Field(0, ge=0, le=1_000_000)
    description: Text | None = None
    is_active: bool = True


class InventoryItemUpdate(InputModel):
    category_id: int | None = Field(None, ge=1)
    name: str | None = Field(None, min_length=1, max_length=150)
    unit: str | None = Field(None, min_length=1, max_length=30)
    reorder_level: int | None = Field(None, ge=0, le=1_000_000)
    description: Text | None = None
    is_active: bool | None = None


class InventoryItemRead(BaseModel):
    id: int
    category_id: int
    category_name: str
    name: str
    unit: str
    reorder_level: int
    description: str | None
    is_active: bool
    # Current stock across all stores (sum of the ledger).
    quantity: int
    low_stock: bool


class InventoryStoreStock(BaseModel):
    store_id: int
    store_name: str
    store_code: str
    quantity: int


class InventoryItemStock(BaseModel):
    item_id: int
    item_name: str
    unit: str
    reorder_level: int
    quantity: int
    low_stock: bool
    stores: list[InventoryStoreStock]


class InventoryLookupOption(BaseModel):
    id: int
    name: str
    code: str | None = None


class InventoryLookups(BaseModel):
    categories: list[InventoryLookupOption]
    stores: list[InventoryLookupOption]
    suppliers: list[InventoryLookupOption]


class InventoryItemOption(BaseModel):
    id: int
    name: str
    unit: str
    category_id: int
    category_name: str
    # Stock in the requested store (or all stores when no store is given).
    available: int


class InventoryRecipientOption(BaseModel):
    id: int
    label: str
    description: str | None = None


# --- Stock ------------------------------------------------------------------------------------


class InventoryStockEntryCreate(InputModel):
    item_id: int = Field(ge=1)
    store_id: int = Field(ge=1)
    supplier_id: int | None = Field(None, ge=1)
    quantity: Quantity
    unit_price: Money
    entry_date: date
    reference: str | None = Field(None, max_length=100)
    description: Text | None = None


class InventoryStockEntryUpdate(InputModel):
    """Item, store and quantity are fixed; to change them reverse the entry and re-enter."""

    supplier_id: int | None = Field(None, ge=1)
    unit_price: Money | None = None
    entry_date: date | None = None
    reference: str | None = Field(None, max_length=100)
    description: Text | None = None


class InventoryStockEntryRead(BaseModel):
    id: int
    item_id: int
    item_name: str
    unit: str
    category_name: str
    store_id: int
    store_name: str
    supplier_id: int | None
    supplier_name: str | None
    quantity: int
    unit_price: Decimal
    total_amount: Decimal
    entry_date: date
    reference: str | None
    description: str | None
    attachment_file_id: int | None
    attachment_name: str | None
    created_at: datetime


class InventoryAdjustmentCreate(InputModel):
    item_id: int = Field(ge=1)
    store_id: int = Field(ge=1)
    # Signed: negative writes stock off, positive adds found stock.
    quantity: int = Field(ge=-1_000_000, le=1_000_000)
    adjustment_date: date
    reason: str = Field(min_length=1, max_length=500)

    @model_validator(mode="after")
    def _non_zero(self) -> InventoryAdjustmentCreate:
        if self.quantity == 0:
            raise ValueError("The quantity cannot be zero")
        return self


class InventoryMovementRead(BaseModel):
    id: int
    item_id: int
    item_name: str
    store_id: int
    store_name: str
    movement_type: InventoryMovementType
    quantity: int
    movement_date: date
    stock_entry_id: int | None
    issue_id: int | None
    note: str | None
    created_by: str | None
    created_at: datetime


# --- Issues -----------------------------------------------------------------------------------


class InventoryIssueCreate(InputModel):
    item_id: int = Field(ge=1)
    store_id: int = Field(ge=1)
    quantity: Quantity
    recipient_type: InventoryRecipientType
    recipient_id: int = Field(ge=1)
    issued_on: date
    expected_return_on: date | None = None
    note: str | None = Field(None, max_length=500)

    @model_validator(mode="after")
    def _dates(self) -> InventoryIssueCreate:
        if self.expected_return_on and self.expected_return_on < self.issued_on:
            raise ValueError("The expected return date cannot be before the issue date")
        return self


class InventoryIssueReturn(InputModel):
    # Defaults to everything still out.
    quantity: Quantity | None = None
    returned_on: date | None = None
    note: str | None = Field(None, max_length=500)


class InventoryIssueRead(BaseModel):
    id: int
    item_id: int
    item_name: str
    unit: str
    category_name: str
    store_id: int
    store_name: str
    quantity: int
    returned_quantity: int
    outstanding: int
    recipient_type: InventoryRecipientType
    recipient_id: int
    recipient_name: str
    issued_on: date
    expected_return_on: date | None
    returned_on: date | None
    status: InventoryIssueStatus
    overdue: bool
    note: str | None
    issued_by: str | None
    created_at: datetime


# --- Reports ----------------------------------------------------------------------------------


class InventoryStockReportRow(BaseModel):
    item_id: int
    item_name: str
    category_name: str
    unit: str
    reorder_level: int
    opening: int
    stock_in: int
    issued: int
    returned: int
    adjusted: int
    closing: int
    low_stock: bool
