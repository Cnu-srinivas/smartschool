"""The stock ledger: posting movements under a per item/store lock, stock-in entries
(purchases) with attachments, adjustments and the movement log."""

from __future__ import annotations

from datetime import date
from typing import Any

from fastapi import UploadFile
from fastapi.responses import Response
from sqlalchemy import func
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import audit
from app.core.deps import CurrentUser
from app.core.errors import Conflict, NotFound, PermissionDenied, ValidationFailed
from app.core.pagination import Page, PageParams, apply_sort, paginate
from app.core.storage import FileKind, Storage
from app.modules.files import service as files_service
from app.modules.files.models import StoredFile
from app.modules.inventory import calc
from app.modules.inventory import repository as repo
from app.modules.inventory.common import check_range, today
from app.modules.inventory.models import (
    InventoryItem,
    InventoryMovementType,
    InventoryStockEntry,
    InventoryStockMovement,
    InventoryStore,
    InventorySupplier,
)
from app.modules.inventory.schemas import (
    InventoryAdjustmentCreate,
    InventoryMovementRead,
    InventoryStockEntryCreate,
    InventoryStockEntryRead,
    InventoryStockEntryUpdate,
)

ATTACHMENT_EXTENSIONS = {"pdf", "jpg", "jpeg", "png", "webp", "doc", "docx", "xls", "xlsx"}
ENTRY_SORT: dict[str, Any] = {
    "entry_date": InventoryStockEntry.entry_date,
    "quantity": InventoryStockEntry.quantity,
    "total_amount": InventoryStockEntry.total_amount,
    "item_name": func.lower(InventoryItem.name),
    "created_at": InventoryStockEntry.created_at,
}
MOVEMENT_SORT: dict[str, Any] = {
    "movement_date": InventoryStockMovement.movement_date,
    "created_at": InventoryStockMovement.created_at,
    "quantity": InventoryStockMovement.quantity,
}


# --- Posting ----------------------------------------------------------------------------------


async def post_movement(
    db: AsyncSession,
    actor: CurrentUser | None,
    *,
    item_id: int,
    store_id: int,
    movement_type: InventoryMovementType,
    quantity: int,
    on: date,
    stock_entry_id: int | None = None,
    issue_id: int | None = None,
    note: str | None = None,
) -> InventoryStockMovement:
    """Lock the item/store balance, check the ledger, then write one movement (flushes).

    The current stock is the ledger sum, re-read under the lock, so concurrent issues of the
    same item/store are serialised and can never take the stock below zero.
    """
    balance = await repo.lock_balance(db, item_id, store_id)
    available = await repo.ledger_quantity(db, item_id, store_id)
    try:
        new_quantity = calc.apply_delta(available, quantity)
    except calc.InsufficientStockError as exc:
        raise Conflict(
            f"Not enough stock: {exc.available} available, {exc.requested} requested",
            code="insufficient_stock",
            details={"available": exc.available, "requested": exc.requested},
        ) from exc
    movement = InventoryStockMovement(
        item_id=item_id,
        store_id=store_id,
        movement_type=movement_type,
        quantity=quantity,
        movement_date=on,
        stock_entry_id=stock_entry_id,
        issue_id=issue_id,
        note=note,
        created_by_id=actor.id if actor else None,
    )
    db.add(movement)
    balance.quantity = new_quantity
    await db.flush()
    return movement


async def active_item(db: AsyncSession, item_id: int) -> InventoryItem:
    item = await repo.get_live(db, InventoryItem, item_id)
    if item is None:
        raise ValidationFailed("Unknown item", details={"item_id": "Unknown item"})
    if not item.is_active:
        raise ValidationFailed("This item is inactive", details={"item_id": "Inactive item"})
    return item


async def active_store(db: AsyncSession, store_id: int) -> InventoryStore:
    store = await repo.get_live(db, InventoryStore, store_id)
    if store is None:
        raise ValidationFailed("Unknown store", details={"store_id": "Unknown store"})
    if not store.is_active:
        raise ValidationFailed("This store is inactive", details={"store_id": "Inactive store"})
    return store


async def _active_supplier(db: AsyncSession, supplier_id: int | None) -> None:
    if supplier_id is None:
        return
    supplier = await repo.get_live(db, InventorySupplier, supplier_id)
    if supplier is None or not supplier.is_active:
        raise ValidationFailed(
            "Unknown or inactive supplier", details={"supplier_id": "Unknown or inactive"}
        )


def _not_future(value: date, on: date, field: str) -> None:
    if value > on:
        raise ValidationFailed("The date cannot be in the future", details={field: "Future date"})


# --- Stock-in entries -------------------------------------------------------------------------


def entry_row(row: Any) -> InventoryStockEntryRead:
    entry: InventoryStockEntry = row[0]
    item_name, unit, category_name, store_name, supplier_name, attachment_name = row[1:7]
    return InventoryStockEntryRead(
        id=entry.id,
        item_id=entry.item_id,
        item_name=item_name,
        unit=unit,
        category_name=category_name,
        store_id=entry.store_id,
        store_name=store_name,
        supplier_id=entry.supplier_id,
        supplier_name=supplier_name,
        quantity=entry.quantity,
        unit_price=entry.unit_price,
        total_amount=entry.total_amount,
        entry_date=entry.entry_date,
        reference=entry.reference,
        description=entry.description,
        attachment_file_id=entry.attachment_file_id,
        attachment_name=attachment_name,
        created_at=entry.created_at,
    )


def entries_filtered(
    search: str | None,
    *,
    item_id: int | None = None,
    store_id: int | None = None,
    supplier_id: int | None = None,
    category_id: int | None = None,
    date_from: date | None = None,
    date_to: date | None = None,
) -> Any:
    check_range(date_from, date_to)
    stmt = repo.entries_stmt()
    for column, value in (
        (InventoryStockEntry.item_id, item_id),
        (InventoryStockEntry.store_id, store_id),
        (InventoryStockEntry.supplier_id, supplier_id),
        (InventoryItem.category_id, category_id),
    ):
        if value is not None:
            stmt = stmt.where(column == value)
    if date_from:
        stmt = stmt.where(InventoryStockEntry.entry_date >= date_from)
    if date_to:
        stmt = stmt.where(InventoryStockEntry.entry_date <= date_to)
    if search:
        stmt = stmt.where(
            repo.ilike(InventoryItem.name, search)
            | repo.ilike(InventoryStockEntry.reference, search)
            | repo.ilike(InventorySupplier.name, search)
        )
    return stmt


async def list_entries(
    db: AsyncSession, params: PageParams, **filters: Any
) -> Page[InventoryStockEntryRead]:
    stmt = entries_filtered(params.search, **filters)
    stmt = apply_sort(
        stmt, params.sort or "-entry_date", ENTRY_SORT, [InventoryStockEntry.id.desc()]
    )
    rows, total = await paginate(db, stmt, params, scalars=False)
    return Page[InventoryStockEntryRead](
        items=[entry_row(r) for r in rows], total=total, page=params.page, size=params.size
    )


async def entry_read(db: AsyncSession, entry_id: int) -> InventoryStockEntryRead:
    stmt = repo.entries_stmt().where(InventoryStockEntry.id == entry_id)
    row = (await db.execute(stmt)).one_or_none()
    if row is None:
        raise NotFound("Stock entry not found")
    return entry_row(row)


async def _entry_or_404(db: AsyncSession, entry_id: int) -> InventoryStockEntry:
    entry = await repo.get_live(db, InventoryStockEntry, entry_id)
    if entry is None:
        raise NotFound("Stock entry not found")
    return entry


async def create_entry(
    db: AsyncSession, actor: CurrentUser, data: InventoryStockEntryCreate
) -> InventoryStockEntryRead:
    on = await today(db)
    _not_future(data.entry_date, on, "entry_date")
    await active_item(db, data.item_id)
    await active_store(db, data.store_id)
    await _active_supplier(db, data.supplier_id)
    entry = InventoryStockEntry(
        **data.model_dump(),
        total_amount=calc.line_total(data.quantity, data.unit_price),
        created_by_id=actor.id,
    )
    db.add(entry)
    await db.flush()
    await post_movement(
        db,
        actor,
        item_id=entry.item_id,
        store_id=entry.store_id,
        movement_type=InventoryMovementType.IN,
        quantity=entry.quantity,
        on=entry.entry_date,
        stock_entry_id=entry.id,
        note=entry.reference,
    )
    await audit.record(
        db,
        actor,
        "create",
        "inventory_stock_entry",
        entry.id,
        {**data.model_dump(), "total_amount": entry.total_amount},
    )
    await db.commit()
    return await entry_read(db, entry.id)


async def update_entry(
    db: AsyncSession, actor: CurrentUser, entry_id: int, data: InventoryStockEntryUpdate
) -> InventoryStockEntryRead:
    on = await today(db)
    entry = await _entry_or_404(db, entry_id)
    changes = data.model_dump(exclude_unset=True)
    for key in ("unit_price", "entry_date"):
        if key in changes and changes[key] is None:
            raise ValidationFailed(f"{key} cannot be empty", details={key: "Required"})
    if "supplier_id" in changes:
        await _active_supplier(db, changes["supplier_id"])
    if "entry_date" in changes:
        _not_future(changes["entry_date"], on, "entry_date")
    movement = await repo.entry_movement(db, entry.id)
    before = audit.snapshot(entry, [*changes, "total_amount"])
    for key, value in changes.items():
        setattr(entry, key, value)
    entry.total_amount = calc.line_total(entry.quantity, entry.unit_price)
    if movement is not None and "entry_date" in changes:
        # The receipt's ledger row follows its date (quantity/item/store never change).
        movement.movement_date = entry.entry_date
    await audit.record(
        db,
        actor,
        "update",
        "inventory_stock_entry",
        entry.id,
        audit.diff(before, audit.snapshot(entry, [*changes, "total_amount"])),
    )
    await db.commit()
    return await entry_read(db, entry.id)


async def reverse_entry(db: AsyncSession, actor: CurrentUser, entry_id: int) -> None:
    """Delete = reverse: a negative adjustment cancels the receipt (refused if the units
    have already been issued), then the entry is soft deleted."""
    on = await today(db)
    entry = await _entry_or_404(db, entry_id)
    await post_movement(
        db,
        actor,
        item_id=entry.item_id,
        store_id=entry.store_id,
        movement_type=InventoryMovementType.ADJUSTMENT,
        quantity=-entry.quantity,
        on=on,
        stock_entry_id=entry.id,
        note=f"Stock entry #{entry.id} reversed",
    )
    entry.soft_delete()
    await audit.record(
        db, actor, "delete", "inventory_stock_entry", entry.id, {"quantity": entry.quantity}
    )
    await db.commit()


# --- Attachments ------------------------------------------------------------------------------


async def upload_attachment(
    db: AsyncSession, storage: Storage, actor: CurrentUser, entry_id: int, upload: UploadFile
) -> InventoryStockEntryRead:
    entry = await _entry_or_404(db, entry_id)
    if entry.attachment_file_id is not None and not actor.has("item_stock", "edit"):
        raise PermissionDenied(
            "Replacing an attachment needs item_stock:edit",
            details={"required": "item_stock:edit"},
        )
    stored = await files_service.save_upload(
        db,
        storage,
        actor,
        upload,
        kind=FileKind.ANY,
        category="inventory_stock",
        allowed_extensions=ATTACHMENT_EXTENSIONS,
    )
    old = entry.attachment_file_id
    entry.attachment_file_id = stored.id
    await audit.record(
        db,
        actor,
        "attach",
        "inventory_stock_entry",
        entry.id,
        {"file_id": stored.id, "replaced_file_id": old},
    )
    await db.commit()
    return await entry_read(db, entry.id)


async def attachment_response(db: AsyncSession, storage: Storage, entry_id: int) -> Response:
    entry = await _entry_or_404(db, entry_id)
    stored = (
        await db.get(StoredFile, entry.attachment_file_id) if entry.attachment_file_id else None
    )
    if stored is None or stored.deleted_at is not None:
        raise NotFound("This entry has no attachment")
    return await files_service.file_response(storage, stored)


async def remove_attachment(db: AsyncSession, actor: CurrentUser, entry_id: int) -> None:
    entry = await _entry_or_404(db, entry_id)
    if entry.attachment_file_id is None:
        raise NotFound("This entry has no attachment")
    old = entry.attachment_file_id
    entry.attachment_file_id = None
    await audit.record(db, actor, "detach", "inventory_stock_entry", entry.id, {"file_id": old})
    await db.commit()


# --- Adjustments and the ledger ---------------------------------------------------------------


async def adjust(
    db: AsyncSession, actor: CurrentUser, data: InventoryAdjustmentCreate
) -> InventoryMovementRead:
    on = await today(db)
    _not_future(data.adjustment_date, on, "adjustment_date")
    await active_item(db, data.item_id)
    if await repo.get_live(db, InventoryStore, data.store_id) is None:
        raise ValidationFailed("Unknown store", details={"store_id": "Unknown store"})
    movement = await post_movement(
        db,
        actor,
        item_id=data.item_id,
        store_id=data.store_id,
        movement_type=InventoryMovementType.ADJUSTMENT,
        quantity=data.quantity,
        on=data.adjustment_date,
        note=data.reason,
    )
    await audit.record(
        db, actor, "adjust", "inventory_stock_movement", movement.id, data.model_dump()
    )
    await db.commit()
    return await movement_read(db, movement.id)


def _movement_read(row: Any) -> InventoryMovementRead:
    movement: InventoryStockMovement = row[0]
    return InventoryMovementRead(
        id=movement.id,
        item_id=movement.item_id,
        item_name=row[1],
        store_id=movement.store_id,
        store_name=row[2],
        movement_type=movement.movement_type,
        quantity=movement.quantity,
        movement_date=movement.movement_date,
        stock_entry_id=movement.stock_entry_id,
        issue_id=movement.issue_id,
        note=movement.note,
        created_by=row[3],
        created_at=movement.created_at,
    )


async def movement_read(db: AsyncSession, movement_id: int) -> InventoryMovementRead:
    stmt = repo.movements_stmt().where(InventoryStockMovement.id == movement_id)
    return _movement_read((await db.execute(stmt)).one())


async def list_movements(
    db: AsyncSession,
    params: PageParams,
    *,
    item_id: int | None,
    store_id: int | None,
    movement_type: InventoryMovementType | None,
    date_from: date | None,
    date_to: date | None,
) -> Page[InventoryMovementRead]:
    check_range(date_from, date_to)
    stmt = repo.movements_stmt()
    if item_id is not None:
        stmt = stmt.where(InventoryStockMovement.item_id == item_id)
    if store_id is not None:
        stmt = stmt.where(InventoryStockMovement.store_id == store_id)
    if movement_type is not None:
        stmt = stmt.where(InventoryStockMovement.movement_type == movement_type)
    if date_from:
        stmt = stmt.where(InventoryStockMovement.movement_date >= date_from)
    if date_to:
        stmt = stmt.where(InventoryStockMovement.movement_date <= date_to)
    if params.search:
        stmt = stmt.where(
            repo.ilike(InventoryItem.name, params.search)
            | repo.ilike(InventoryStockMovement.note, params.search)
        )
    stmt = apply_sort(
        stmt, params.sort or "-movement_date", MOVEMENT_SORT, [InventoryStockMovement.id.desc()]
    )
    rows, total = await paginate(db, stmt, params, scalars=False)
    return Page[InventoryMovementRead](
        items=[_movement_read(r) for r in rows], total=total, page=params.page, size=params.size
    )
