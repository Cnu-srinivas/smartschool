"""Inventory queries only (no HTTP, no business rules). Search input is always escaped."""

from __future__ import annotations

from collections.abc import Iterable
from typing import Any

from sqlalchemy import ColumnElement, Select, func, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.pagination import like_pattern
from app.modules.core_staff.models import Department, Staff
from app.modules.core_students.models import Student
from app.modules.files.models import StoredFile
from app.modules.inventory.models import (
    InventoryCategory,
    InventoryIssue,
    InventoryItem,
    InventoryStockBalance,
    InventoryStockEntry,
    InventoryStockMovement,
    InventoryStore,
    InventorySupplier,
)
from app.modules.users.models import User

Master = InventoryCategory | InventoryStore | InventorySupplier | InventoryItem


def ilike(column: Any, term: str) -> ColumnElement[bool]:
    return column.ilike(like_pattern(term), escape="\\")


async def get_live(db: AsyncSession, model: type[Any], obj_id: int) -> Any:
    obj = await db.get(model, obj_id)
    return None if obj is None or obj.deleted_at is not None else obj


async def name_taken(
    db: AsyncSession,
    model: type[Any],
    name: str,
    *,
    exclude_id: int | None = None,
    category_id: int | None = None,
) -> bool:
    stmt = select(model.id).where(
        func.lower(model.name) == name.strip().lower(), model.deleted_at.is_(None)
    )
    if category_id is not None:
        stmt = stmt.where(model.category_id == category_id)
    if exclude_id is not None:
        stmt = stmt.where(model.id != exclude_id)
    return (await db.execute(stmt.limit(1))).scalar_one_or_none() is not None


async def store_code_taken(db: AsyncSession, code: str, exclude_id: int | None = None) -> bool:
    stmt = select(InventoryStore.id).where(
        func.lower(InventoryStore.code) == code.strip().lower(), InventoryStore.deleted_at.is_(None)
    )
    if exclude_id is not None:
        stmt = stmt.where(InventoryStore.id != exclude_id)
    return (await db.execute(stmt.limit(1))).scalar_one_or_none() is not None


async def exists_where(db: AsyncSession, column: Any, value: int, *extra: Any) -> bool:
    stmt = select(column).where(column == value, *extra).limit(1)
    return (await db.execute(stmt)).scalar_one_or_none() is not None


async def category_item_counts(db: AsyncSession, ids: Iterable[int]) -> dict[int, int]:
    ids = list(ids)
    if not ids:
        return {}
    stmt = (
        select(InventoryItem.category_id, func.count())
        .where(InventoryItem.category_id.in_(ids), InventoryItem.deleted_at.is_(None))
        .group_by(InventoryItem.category_id)
    )
    return {cid: int(n) for cid, n in (await db.execute(stmt)).all()}


# --- Ledger -----------------------------------------------------------------------------------


def stock_by_item_subquery(store_id: int | None = None) -> Any:
    stmt = select(
        InventoryStockMovement.item_id.label("item_id"),
        func.sum(InventoryStockMovement.quantity).label("quantity"),
    ).group_by(InventoryStockMovement.item_id)
    if store_id is not None:
        stmt = stmt.where(InventoryStockMovement.store_id == store_id)
    return stmt.subquery()


async def ledger_quantity(db: AsyncSession, item_id: int, store_id: int) -> int:
    stmt = select(func.coalesce(func.sum(InventoryStockMovement.quantity), 0)).where(
        InventoryStockMovement.item_id == item_id, InventoryStockMovement.store_id == store_id
    )
    return int((await db.execute(stmt)).scalar_one())


async def lock_balance(db: AsyncSession, item_id: int, store_id: int) -> InventoryStockBalance:
    """Creates the item/store balance row if missing, then locks it (``FOR UPDATE``)."""
    await db.execute(
        pg_insert(InventoryStockBalance)
        .values(item_id=item_id, store_id=store_id, quantity=0)
        .on_conflict_do_nothing(index_elements=["item_id", "store_id"])
    )
    stmt = (
        select(InventoryStockBalance)
        .where(InventoryStockBalance.item_id == item_id, InventoryStockBalance.store_id == store_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    return (await db.execute(stmt)).scalar_one()


async def store_stock(db: AsyncSession, item_id: int) -> list[Any]:
    stmt = (
        select(InventoryStore, func.coalesce(func.sum(InventoryStockMovement.quantity), 0))
        .join(InventoryStockMovement, InventoryStockMovement.store_id == InventoryStore.id)
        .where(InventoryStockMovement.item_id == item_id)
        .group_by(InventoryStore.id)
        .order_by(InventoryStore.name)
    )
    return list((await db.execute(stmt)).all())


def items_stmt(
    search: str | None,
    *,
    category_id: int | None = None,
    is_active: bool | None = None,
    store_id: int | None = None,
) -> tuple[Select[Any], Any]:
    stock = stock_by_item_subquery(store_id)
    quantity = func.coalesce(stock.c.quantity, 0)
    stmt = (
        select(InventoryItem, InventoryCategory.name, quantity.label("quantity"))
        .join(InventoryCategory, InventoryCategory.id == InventoryItem.category_id)
        .outerjoin(stock, stock.c.item_id == InventoryItem.id)
        .where(InventoryItem.deleted_at.is_(None))
    )
    if category_id is not None:
        stmt = stmt.where(InventoryItem.category_id == category_id)
    if is_active is not None:
        stmt = stmt.where(InventoryItem.is_active.is_(is_active))
    if search:
        stmt = stmt.where(ilike(InventoryItem.name, search) | ilike(InventoryCategory.name, search))
    return stmt, quantity


async def lock_issue(db: AsyncSession, issue_id: int) -> InventoryIssue | None:
    stmt = (
        select(InventoryIssue)
        .where(InventoryIssue.id == issue_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    return (await db.execute(stmt)).scalar_one_or_none()


# --- Documents with labels --------------------------------------------------------------------


def entries_stmt() -> Select[Any]:
    return (
        select(
            InventoryStockEntry,
            InventoryItem.name,
            InventoryItem.unit,
            InventoryCategory.name,
            InventoryStore.name,
            InventorySupplier.name,
            StoredFile.original_name,
        )
        .join(InventoryItem, InventoryItem.id == InventoryStockEntry.item_id)
        .join(InventoryCategory, InventoryCategory.id == InventoryItem.category_id)
        .join(InventoryStore, InventoryStore.id == InventoryStockEntry.store_id)
        .outerjoin(InventorySupplier, InventorySupplier.id == InventoryStockEntry.supplier_id)
        .outerjoin(StoredFile, StoredFile.id == InventoryStockEntry.attachment_file_id)
        .where(InventoryStockEntry.deleted_at.is_(None))
    )


def issues_stmt() -> Select[Any]:
    return (
        select(
            InventoryIssue,
            InventoryItem.name,
            InventoryItem.unit,
            InventoryCategory.name,
            InventoryStore.name,
            Staff.first_name,
            Staff.last_name,
            Staff.employee_id,
            Student.first_name,
            Student.middle_name,
            Student.last_name,
            Student.admission_no,
            Department.name,
            User.username,
        )
        .join(InventoryItem, InventoryItem.id == InventoryIssue.item_id)
        .join(InventoryCategory, InventoryCategory.id == InventoryItem.category_id)
        .join(InventoryStore, InventoryStore.id == InventoryIssue.store_id)
        .outerjoin(Staff, Staff.id == InventoryIssue.staff_id)
        .outerjoin(Student, Student.id == InventoryIssue.student_id)
        .outerjoin(Department, Department.id == InventoryIssue.department_id)
        .outerjoin(User, User.id == InventoryIssue.issued_by_id)
    )


def issue_search(term: str) -> ColumnElement[bool]:
    return (
        ilike(InventoryItem.name, term)
        | ilike(Staff.first_name, term)
        | ilike(Staff.last_name, term)
        | ilike(Staff.employee_id, term)
        | ilike(Student.first_name, term)
        | ilike(Student.last_name, term)
        | ilike(Student.admission_no, term)
        | ilike(Department.name, term)
    )


def movements_stmt() -> Select[Any]:
    return (
        select(InventoryStockMovement, InventoryItem.name, InventoryStore.name, User.username)
        .join(InventoryItem, InventoryItem.id == InventoryStockMovement.item_id)
        .join(InventoryStore, InventoryStore.id == InventoryStockMovement.store_id)
        .outerjoin(User, User.id == InventoryStockMovement.created_by_id)
    )


async def entry_movement(db: AsyncSession, entry_id: int) -> InventoryStockMovement | None:
    stmt = (
        select(InventoryStockMovement)
        .where(
            InventoryStockMovement.stock_entry_id == entry_id,
            InventoryStockMovement.quantity > 0,
        )
        .order_by(InventoryStockMovement.id)
        .limit(1)
    )
    return (await db.execute(stmt)).scalar_one_or_none()
