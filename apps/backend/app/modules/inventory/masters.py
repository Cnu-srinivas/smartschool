"""Inventory masters: categories, stores, suppliers and items; pickers for the forms."""

from __future__ import annotations

from typing import Any

from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import audit
from app.core.deps import CurrentUser, resolve_academic_year
from app.core.errors import Conflict, NotFound, ValidationFailed
from app.core.pagination import Page, PageParams, apply_sort, paginate
from app.modules.core_academics.models import ClassSection
from app.modules.core_staff.models import Department, Staff
from app.modules.core_students.models import Enrollment, Student
from app.modules.inventory import calc
from app.modules.inventory import repository as repo
from app.modules.inventory.models import (
    InventoryCategory,
    InventoryItem,
    InventoryRecipientType,
    InventoryStockEntry,
    InventoryStockMovement,
    InventoryStore,
    InventorySupplier,
)
from app.modules.inventory.schemas import (
    InventoryCategoryCreate,
    InventoryCategoryRead,
    InventoryCategoryUpdate,
    InventoryItemCreate,
    InventoryItemOption,
    InventoryItemRead,
    InventoryItemStock,
    InventoryItemUpdate,
    InventoryLookupOption,
    InventoryLookups,
    InventoryRecipientOption,
    InventoryStoreCreate,
    InventoryStoreRead,
    InventoryStoreStock,
    InventoryStoreUpdate,
    InventorySupplierCreate,
    InventorySupplierRead,
    InventorySupplierUpdate,
)

ENTITY = {
    InventoryCategory: "inventory_category",
    InventoryStore: "inventory_store",
    InventorySupplier: "inventory_supplier",
    InventoryItem: "inventory_item",
}
LABEL = {
    InventoryCategory: "Category",
    InventoryStore: "Store",
    InventorySupplier: "Supplier",
    InventoryItem: "Item",
}


def _name_conflict(model: type[Any]) -> Conflict:
    return Conflict(
        f"{LABEL[model]} with this name already exists",
        code="name_taken",
        details={"name": "Already exists"},
    )


async def get_or_404(db: AsyncSession, model: type[Any], obj_id: int) -> Any:
    obj = await repo.get_live(db, model, obj_id)
    if obj is None:
        raise NotFound(f"{LABEL[model]} not found")
    return obj


async def _create(
    db: AsyncSession, actor: CurrentUser, model: type[Any], values: dict[str, Any]
) -> Any:
    obj = model(**values)
    db.add(obj)
    await db.flush()
    await audit.record(db, actor, "create", ENTITY[model], obj.id, values)
    return obj


async def _update(db: AsyncSession, actor: CurrentUser, obj: Any, changes: dict[str, Any]) -> None:
    before = audit.snapshot(obj, changes)
    for key, value in changes.items():
        setattr(obj, key, value)
    await audit.record(
        db,
        actor,
        "update",
        ENTITY[type(obj)],
        obj.id,
        audit.diff(before, audit.snapshot(obj, changes)),
    )


def _required(changes: dict[str, Any], *keys: str) -> None:
    for key in keys:
        if key in changes and changes[key] is None:
            raise ValidationFailed(f"{key} cannot be empty", details={key: "Required"})


async def _soft_delete(db: AsyncSession, actor: CurrentUser, obj: Any) -> None:
    obj.soft_delete()
    await audit.record(db, actor, "delete", ENTITY[type(obj)], obj.id, {"name": obj.name})
    await db.commit()


def _sort_name(model: type[Any]) -> dict[str, Any]:
    return {"name": func.lower(model.name), "created_at": model.created_at}


async def _list(
    db: AsyncSession, model: type[Any], params: PageParams, is_active: bool | None, *extra: Any
) -> tuple[list[Any], int]:
    stmt = select(model).where(model.deleted_at.is_(None))
    if is_active is not None:
        stmt = stmt.where(model.is_active.is_(is_active))
    if params.search:
        columns = [model.name, *extra]
        stmt = stmt.where(or_(*(repo.ilike(c, params.search) for c in columns)))
    sortable = {**_sort_name(model), **({"code": model.code} if model is InventoryStore else {})}
    stmt = apply_sort(stmt, params.sort or "name", sortable, [model.id])
    return await paginate(db, stmt, params)


# --- Categories -------------------------------------------------------------------------------


async def list_categories(
    db: AsyncSession, params: PageParams, is_active: bool | None
) -> Page[InventoryCategoryRead]:
    rows, total = await _list(
        db, InventoryCategory, params, is_active, InventoryCategory.description
    )
    counts = await repo.category_item_counts(db, [r.id for r in rows])
    items = []
    for row in rows:
        read = InventoryCategoryRead.model_validate(row)
        read.item_count = counts.get(row.id, 0)
        items.append(read)
    return Page[InventoryCategoryRead](items=items, total=total, page=params.page, size=params.size)


async def create_category(
    db: AsyncSession, actor: CurrentUser, data: InventoryCategoryCreate
) -> InventoryCategoryRead:
    if await repo.name_taken(db, InventoryCategory, data.name):
        raise _name_conflict(InventoryCategory)
    obj = await _create(db, actor, InventoryCategory, data.model_dump())
    await db.commit()
    return InventoryCategoryRead.model_validate(obj)


async def update_category(
    db: AsyncSession, actor: CurrentUser, category_id: int, data: InventoryCategoryUpdate
) -> InventoryCategoryRead:
    obj = await get_or_404(db, InventoryCategory, category_id)
    changes = data.model_dump(exclude_unset=True)
    _required(changes, "name", "is_active")
    if changes.get("name") and await repo.name_taken(
        db, InventoryCategory, changes["name"], exclude_id=obj.id
    ):
        raise _name_conflict(InventoryCategory)
    await _update(db, actor, obj, changes)
    await db.commit()
    read = InventoryCategoryRead.model_validate(obj)
    read.item_count = (await repo.category_item_counts(db, [obj.id])).get(obj.id, 0)
    return read


async def delete_category(db: AsyncSession, actor: CurrentUser, category_id: int) -> None:
    obj = await get_or_404(db, InventoryCategory, category_id)
    if await repo.exists_where(
        db, InventoryItem.category_id, obj.id, InventoryItem.deleted_at.is_(None)
    ):
        raise Conflict("This category still has items", code="in_use")
    await _soft_delete(db, actor, obj)


# --- Stores -----------------------------------------------------------------------------------


async def list_stores(
    db: AsyncSession, params: PageParams, is_active: bool | None
) -> Page[InventoryStoreRead]:
    rows, total = await _list(db, InventoryStore, params, is_active, InventoryStore.code)
    return Page[InventoryStoreRead](
        items=[InventoryStoreRead.model_validate(r) for r in rows],
        total=total,
        page=params.page,
        size=params.size,
    )


async def _check_store(
    db: AsyncSession, name: str | None, code: str | None, exclude_id: int | None = None
) -> None:
    if name and await repo.name_taken(db, InventoryStore, name, exclude_id=exclude_id):
        raise _name_conflict(InventoryStore)
    if code and await repo.store_code_taken(db, code, exclude_id):
        raise Conflict(
            "A store with this code already exists",
            code="code_taken",
            details={"code": "Already exists"},
        )


async def create_store(
    db: AsyncSession, actor: CurrentUser, data: InventoryStoreCreate
) -> InventoryStoreRead:
    await _check_store(db, data.name, data.code)
    obj = await _create(db, actor, InventoryStore, data.model_dump())
    await db.commit()
    return InventoryStoreRead.model_validate(obj)


async def update_store(
    db: AsyncSession, actor: CurrentUser, store_id: int, data: InventoryStoreUpdate
) -> InventoryStoreRead:
    obj = await get_or_404(db, InventoryStore, store_id)
    changes = data.model_dump(exclude_unset=True)
    _required(changes, "name", "code", "is_active")
    await _check_store(db, changes.get("name"), changes.get("code"), obj.id)
    await _update(db, actor, obj, changes)
    await db.commit()
    return InventoryStoreRead.model_validate(obj)


async def delete_store(db: AsyncSession, actor: CurrentUser, store_id: int) -> None:
    obj = await get_or_404(db, InventoryStore, store_id)
    if await repo.exists_where(db, InventoryStockMovement.store_id, obj.id):
        raise Conflict("This store has stock history; deactivate it instead", code="in_use")
    await _soft_delete(db, actor, obj)


# --- Suppliers --------------------------------------------------------------------------------


async def list_suppliers(
    db: AsyncSession, params: PageParams, is_active: bool | None
) -> Page[InventorySupplierRead]:
    rows, total = await _list(
        db,
        InventorySupplier,
        params,
        is_active,
        InventorySupplier.contact_person_name,
        InventorySupplier.phone,
        InventorySupplier.email,
    )
    return Page[InventorySupplierRead](
        items=[InventorySupplierRead.model_validate(r) for r in rows],
        total=total,
        page=params.page,
        size=params.size,
    )


def _supplier_values(
    data: InventorySupplierCreate | InventorySupplierUpdate, *, unset: bool
) -> dict[str, Any]:
    values = data.model_dump(exclude_unset=unset)
    for key in ("email", "contact_person_email"):
        if values.get(key) is not None:
            values[key] = str(values[key]).lower()
    return values


async def create_supplier(
    db: AsyncSession, actor: CurrentUser, data: InventorySupplierCreate
) -> InventorySupplierRead:
    if await repo.name_taken(db, InventorySupplier, data.name):
        raise _name_conflict(InventorySupplier)
    obj = await _create(db, actor, InventorySupplier, _supplier_values(data, unset=False))
    await db.commit()
    return InventorySupplierRead.model_validate(obj)


async def update_supplier(
    db: AsyncSession, actor: CurrentUser, supplier_id: int, data: InventorySupplierUpdate
) -> InventorySupplierRead:
    obj = await get_or_404(db, InventorySupplier, supplier_id)
    changes = _supplier_values(data, unset=True)
    _required(changes, "name", "is_active")
    if changes.get("name") and await repo.name_taken(
        db, InventorySupplier, changes["name"], exclude_id=obj.id
    ):
        raise _name_conflict(InventorySupplier)
    await _update(db, actor, obj, changes)
    await db.commit()
    return InventorySupplierRead.model_validate(obj)


async def delete_supplier(db: AsyncSession, actor: CurrentUser, supplier_id: int) -> None:
    obj = await get_or_404(db, InventorySupplier, supplier_id)
    if await repo.exists_where(db, InventoryStockEntry.supplier_id, obj.id):
        raise Conflict("This supplier has stock entries; deactivate it instead", code="in_use")
    await _soft_delete(db, actor, obj)


# --- Items ------------------------------------------------------------------------------------

ITEM_SORT: dict[str, Any] = {
    "name": func.lower(InventoryItem.name),
    "category_name": func.lower(InventoryCategory.name),
    "reorder_level": InventoryItem.reorder_level,
    "created_at": InventoryItem.created_at,
}


def _item_read(item: InventoryItem, category_name: str, quantity: int) -> InventoryItemRead:
    return InventoryItemRead(
        id=item.id,
        category_id=item.category_id,
        category_name=category_name,
        name=item.name,
        unit=item.unit,
        reorder_level=item.reorder_level,
        description=item.description,
        is_active=item.is_active,
        quantity=int(quantity),
        low_stock=calc.is_low_stock(int(quantity), item.reorder_level),
    )


async def list_items(
    db: AsyncSession,
    params: PageParams,
    *,
    category_id: int | None = None,
    is_active: bool | None = None,
    low_stock: bool = False,
) -> Page[InventoryItemRead]:
    stmt, quantity = repo.items_stmt(params.search, category_id=category_id, is_active=is_active)
    if low_stock:
        stmt = stmt.where(InventoryItem.reorder_level > 0, quantity <= InventoryItem.reorder_level)
    stmt = apply_sort(
        stmt, params.sort or "name", {**ITEM_SORT, "quantity": quantity}, [InventoryItem.id]
    )
    rows, total = await paginate(db, stmt, params, scalars=False)
    return Page[InventoryItemRead](
        items=[_item_read(*r) for r in rows], total=total, page=params.page, size=params.size
    )


async def item_read(db: AsyncSession, item_id: int) -> InventoryItemRead:
    stmt, _ = repo.items_stmt(None)
    row = (await db.execute(stmt.where(InventoryItem.id == item_id))).one_or_none()
    if row is None:
        raise NotFound("Item not found")
    return _item_read(*row)


async def _check_category(db: AsyncSession, category_id: int) -> None:
    category = await repo.get_live(db, InventoryCategory, category_id)
    if category is None:
        raise ValidationFailed("Unknown category", details={"category_id": "Unknown category"})
    if not category.is_active:
        raise ValidationFailed(
            "This category is inactive", details={"category_id": "Inactive category"}
        )


async def create_item(
    db: AsyncSession, actor: CurrentUser, data: InventoryItemCreate
) -> InventoryItemRead:
    await _check_category(db, data.category_id)
    if await repo.name_taken(db, InventoryItem, data.name, category_id=data.category_id):
        raise _name_conflict(InventoryItem)
    obj = await _create(db, actor, InventoryItem, data.model_dump())
    await db.commit()
    return await item_read(db, obj.id)


async def update_item(
    db: AsyncSession, actor: CurrentUser, item_id: int, data: InventoryItemUpdate
) -> InventoryItemRead:
    obj = await get_or_404(db, InventoryItem, item_id)
    changes = data.model_dump(exclude_unset=True)
    _required(changes, "category_id", "name", "unit", "reorder_level", "is_active")
    if "category_id" in changes and changes["category_id"] != obj.category_id:
        await _check_category(db, changes["category_id"])
    name = changes.get("name", obj.name)
    category_id = changes.get("category_id", obj.category_id)
    if ("name" in changes or "category_id" in changes) and await repo.name_taken(
        db, InventoryItem, name, exclude_id=obj.id, category_id=category_id
    ):
        raise _name_conflict(InventoryItem)
    await _update(db, actor, obj, changes)
    await db.commit()
    return await item_read(db, obj.id)


async def delete_item(db: AsyncSession, actor: CurrentUser, item_id: int) -> None:
    obj = await get_or_404(db, InventoryItem, item_id)
    if await repo.exists_where(db, InventoryStockMovement.item_id, obj.id):
        raise Conflict("This item has stock history; deactivate it instead", code="in_use")
    await _soft_delete(db, actor, obj)


async def item_stock(db: AsyncSession, item_id: int) -> InventoryItemStock:
    item = await get_or_404(db, InventoryItem, item_id)
    stores = [
        InventoryStoreStock(
            store_id=store.id, store_name=store.name, store_code=store.code, quantity=int(q)
        )
        for store, q in await repo.store_stock(db, item.id)
    ]
    total = sum(s.quantity for s in stores)
    return InventoryItemStock(
        item_id=item.id,
        item_name=item.name,
        unit=item.unit,
        reorder_level=item.reorder_level,
        quantity=total,
        low_stock=calc.is_low_stock(total, item.reorder_level),
        stores=stores,
    )


# --- Pickers ----------------------------------------------------------------------------------


async def lookups(db: AsyncSession) -> InventoryLookups:
    async def options(model: type[Any]) -> list[InventoryLookupOption]:
        stmt = (
            select(model)
            .where(model.deleted_at.is_(None), model.is_active.is_(True))
            .order_by(func.lower(model.name))
        )
        return [
            InventoryLookupOption(id=o.id, name=o.name, code=getattr(o, "code", None))
            for o in (await db.execute(stmt)).scalars()
        ]

    return InventoryLookups(
        categories=await options(InventoryCategory),
        stores=await options(InventoryStore),
        suppliers=await options(InventorySupplier),
    )


async def item_options(
    db: AsyncSession,
    params: PageParams,
    *,
    category_id: int | None,
    store_id: int | None,
    in_stock_only: bool,
) -> Page[InventoryItemOption]:
    stmt, quantity = repo.items_stmt(
        params.search, category_id=category_id, is_active=True, store_id=store_id
    )
    if in_stock_only:
        stmt = stmt.where(quantity > 0)
    stmt = apply_sort(stmt, params.sort or "name", ITEM_SORT, [InventoryItem.id])
    rows, total = await paginate(db, stmt, params, scalars=False)
    items = [
        InventoryItemOption(
            id=item.id,
            name=item.name,
            unit=item.unit,
            category_id=item.category_id,
            category_name=category_name,
            available=int(q),
        )
        for item, category_name, q in rows
    ]
    return Page[InventoryItemOption](items=items, total=total, page=params.page, size=params.size)


async def recipient_options(
    db: AsyncSession, params: PageParams, kind: InventoryRecipientType
) -> Page[InventoryRecipientOption]:
    term = params.search
    if kind is InventoryRecipientType.STAFF:
        stmt = select(Staff).where(Staff.deleted_at.is_(None), Staff.is_active.is_(True))
        if term:
            stmt = stmt.where(
                repo.ilike(Staff.first_name, term)
                | repo.ilike(Staff.last_name, term)
                | repo.ilike(Staff.employee_id, term)
            )
        stmt = stmt.order_by(func.lower(Staff.first_name), Staff.id)
        rows, total = await paginate(db, stmt, params)
        items = [
            InventoryRecipientOption(id=s.id, label=s.full_name, description=s.employee_id)
            for s in rows
        ]
    elif kind is InventoryRecipientType.STUDENT:
        year = await resolve_academic_year(db, None)
        stmt = (
            select(Student, ClassSection)
            .outerjoin(
                Enrollment,
                (Enrollment.student_id == Student.id) & (Enrollment.academic_year_id == year.id),
            )
            .outerjoin(ClassSection, ClassSection.id == Enrollment.class_section_id)
            .where(Student.deleted_at.is_(None), Student.is_active.is_(True))
        )
        if term:
            stmt = stmt.where(
                repo.ilike(Student.first_name, term)
                | repo.ilike(Student.last_name, term)
                | repo.ilike(Student.admission_no, term)
            )
        stmt = stmt.order_by(func.lower(Student.first_name), Student.id)
        rows, total = await paginate(db, stmt, params, scalars=False)
        items = [
            InventoryRecipientOption(
                id=s.id,
                label=s.full_name,
                description=" · ".join(p for p in (s.admission_no, cs.label if cs else None) if p),
            )
            for s, cs in rows
        ]
    else:
        stmt = select(Department).where(
            Department.deleted_at.is_(None), Department.is_active.is_(True)
        )
        if term:
            stmt = stmt.where(repo.ilike(Department.name, term))
        stmt = stmt.order_by(func.lower(Department.name), Department.id)
        rows, total = await paginate(db, stmt, params)
        items = [InventoryRecipientOption(id=d.id, label=d.name) for d in rows]
    return Page[InventoryRecipientOption](
        items=items, total=total, page=params.page, size=params.size
    )
