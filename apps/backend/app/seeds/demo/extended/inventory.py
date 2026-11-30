"""Inventory: categories, stores, suppliers, items (some below reorder), stock-in, issues."""

from __future__ import annotations

from datetime import timedelta
from decimal import Decimal

from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.inventory import issues, masters, stock
from app.modules.inventory.models import InventoryRecipientType
from app.modules.inventory.schemas import (
    InventoryCategoryCreate,
    InventoryIssueCreate,
    InventoryIssueReturn,
    InventoryItemCreate,
    InventoryStockEntryCreate,
    InventoryStoreCreate,
    InventorySupplierCreate,
)
from app.seeds.demo.context import DemoContext
from app.seeds.demo.extended._common import admin_actor
from app.seeds.demo.extended._people import all_staff, demo_staff_id, pupils

CATEGORIES = {
    "Stationery": [
        ("A4 paper ream", "ream", 20, "260"),
        ("Whiteboard marker", "piece", 50, "35"),
        ("Chalk box", "box", 30, "45"),
        ("Register (200 pages)", "piece", 25, "90"),
    ],
    "Lab equipment": [
        ("Glass beaker 250 ml", "piece", 15, "120"),
        ("Test tube", "piece", 100, "12"),
        ("Bunsen burner", "piece", 5, "850"),
    ],
    "Sports": [
        ("Football", "piece", 6, "650"),
        ("Cricket bat", "piece", 4, "1800"),
        ("Badminton shuttle (tube)", "tube", 10, "420"),
    ],
    "Cleaning": [("Floor cleaner 5 L", "can", 8, "540"), ("Hand wash 1 L", "bottle", 20, "160")],
    "IT & electronics": [
        ("USB keyboard", "piece", 3, "650"),
        ("Projector lamp", "piece", 2, "7200"),
        ("HDMI cable 3 m", "piece", 4, "350"),
    ],
}
STORES = [("Main Store", "MAIN"), ("Science Lab Store", "LAB"), ("Sports Room", "SPORTS")]
SUPPLIERS = [
    ("Sharma Stationers", "+91 98110 22001", "orders@sharma-stationers.example"),
    ("Scientific Supplies Co.", "+91 98110 22002", "sales@scisupplies.example"),
    ("Champion Sports", "+91 98110 22003", "hello@championsports.example"),
    ("CleanCare Distributors", "+91 98110 22004", None),
]
# Items left below their reorder level after the issues (stock-in < reorder level).
LOW_STOCK = {"Chalk box", "Bunsen burner", "Projector lamp", "Hand wash 1 L"}


async def seed_inventory(db: AsyncSession, ctx: DemoContext) -> dict[str, int]:
    actor = await admin_actor(db, ctx)
    on = ctx.today
    cats = {}
    for name in CATEGORIES:
        cats[name] = await masters.create_category(
            db, actor, InventoryCategoryCreate(name=name, description=f"{name} for school use")
        )
    stores = [
        await masters.create_store(db, actor, InventoryStoreCreate(name=n, code=c))
        for n, c in STORES
    ]
    suppliers = [
        await masters.create_supplier(
            db,
            actor,
            InventorySupplierCreate(
                name=n,
                phone=p,
                email=e,
                address="Industrial Area, New Delhi",
                contact_person_name="Sales desk",
            ),
        )
        for n, p, e in SUPPLIERS
    ]
    store_for = {"Lab equipment": 1, "Sports": 2}
    supplier_for = {"Stationery": 0, "Lab equipment": 1, "Sports": 2, "Cleaning": 3}

    items: dict[str, tuple[int, int, int]] = {}  # name -> (item id, store id, units in)
    entries = 0
    for cat_name, specs in CATEGORIES.items():
        store = stores[store_for.get(cat_name, 0)]
        supplier = suppliers[supplier_for.get(cat_name, 0)]
        for name, unit, reorder, price in specs:
            item = await masters.create_item(
                db,
                actor,
                InventoryItemCreate(
                    category_id=cats[cat_name].id, name=name, unit=unit, reorder_level=reorder
                ),
            )
            # Three monthly deliveries; low-stock items get a single small delivery.
            batches = [max(1, reorder // 2)] if name in LOW_STOCK else [reorder, reorder, reorder]
            total = 0
            for b, qty in enumerate(batches):
                await stock.create_entry(
                    db,
                    actor,
                    InventoryStockEntryCreate(
                        item_id=item.id,
                        store_id=store.id,
                        supplier_id=supplier.id,
                        quantity=qty,
                        unit_price=Decimal(price),
                        entry_date=on - timedelta(days=85 - b * 30),
                        reference=f"INV-{1000 + entries}",
                    ),
                )
                entries += 1
                total += qty
            items[name] = (item.id, store.id, total)

    # --- Issues ------------------------------------------------------------------------------
    staff = await all_staff(db, ctx)
    teacher_staff = demo_staff_id(ctx, "demo.teacher") or (staff[0].id if staff else None)
    rows = await pupils(db, ctx)
    dept_ids = list(ctx.department_ids.values())
    counts = {"issues": 0, "partially_returned": 0, "cancelled": 0, "returned": 0}

    async def give(
        name: str,
        qty: int,
        kind: InventoryRecipientType,
        rid: int,
        days_ago: int,
        back_in: int | None = None,
        note: str | None = None,
    ) -> int:
        item_id, store_id, _ = items[name]
        issued_on = on - timedelta(days=days_ago)
        read = await issues.create_issue(
            db,
            actor,
            InventoryIssueCreate(
                item_id=item_id,
                store_id=store_id,
                quantity=qty,
                recipient_type=kind,
                recipient_id=rid,
                issued_on=issued_on,
                expected_return_on=issued_on + timedelta(days=back_in) if back_in else None,
                note=note,
            ),
        )
        counts["issues"] += 1
        return read.id

    if teacher_staff:
        await give("A4 paper ream", 4, InventoryRecipientType.STAFF, teacher_staff, 20)
        await give("Whiteboard marker", 10, InventoryRecipientType.STAFF, teacher_staff, 12)
        # Partly returned: a projector-room loan of keyboards.
        partial = await give("USB keyboard", 3, InventoryRecipientType.STAFF, teacher_staff, 15, 7)
        await issues.return_issue(
            db,
            actor,
            partial,
            InventoryIssueReturn(quantity=2, returned_on=on - timedelta(days=6), note="One kept"),
        )
        counts["partially_returned"] += 1
    for s in staff[1:4]:
        await give("Register (200 pages)", 2, InventoryRecipientType.STAFF, s.id, 30)
    if rows:
        sports = await give(
            "Football",
            2,
            InventoryRecipientType.STUDENT,
            rows[0].student_id,
            10,
            5,
            "Inter-house match",
        )
        await issues.return_issue(
            db, actor, sports, InventoryIssueReturn(returned_on=on - timedelta(days=4))
        )
        counts["returned"] += 1
        # Overdue: cricket bat due back last week.
        await give(
            "Cricket bat",
            1,
            InventoryRecipientType.STUDENT,
            rows[1].student_id,
            14,
            7,
            "Practice session",
        )
    if dept_ids:
        await give("Glass beaker 250 ml", 10, InventoryRecipientType.DEPARTMENT, dept_ids[0], 25)
        await give("Floor cleaner 5 L", 6, InventoryRecipientType.DEPARTMENT, dept_ids[-1], 18)
        await give("Hand wash 1 L", 8, InventoryRecipientType.DEPARTMENT, dept_ids[-1], 9)
        cancelled = await give(
            "Test tube",
            40,
            InventoryRecipientType.DEPARTMENT,
            dept_ids[0],
            3,
            note="Entered twice by mistake",
        )
        await issues.cancel_issue(db, actor, cancelled)
        counts["cancelled"] += 1
    await db.commit()
    return {
        "categories": len(cats),
        "stores": len(stores),
        "suppliers": len(suppliers),
        "items": len(items),
        "stock_entries": entries,
        "low_stock_items": len(LOW_STOCK),
        **counts,
    }
