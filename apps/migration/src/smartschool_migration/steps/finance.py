"""Step ``finance``: income/expense heads and entries.

Legacy soft deletes (``is_deleted = 'yes'``) become ``deleted_at`` (the migration time).
Attachments (``documents``) are files and are not copied.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from smartschool_migration import convert as cv
from smartschool_migration.context import Context
from smartschool_migration.steps.common import existing_by_lower, unique_name

STEP = "finance"
PLAN = [
    ("income_head", "income_heads", "is_deleted -> deleted_at"),
    ("income", "incomes", "amount > 0 only"),
    ("expense_head", "expense_heads", "is_deleted -> deleted_at"),
    ("expenses", "expenses", "amount > 0 only"),
]


async def run(ctx: Context) -> None:
    from app.modules.finance.models import Expense, ExpenseHead, Income, IncomeHead

    now = datetime.now(UTC)
    await _heads(ctx, "income_head", "income_head", "income_category", IncomeHead, now)
    await _entries(ctx, "income", "income", "income_head_id", "income_head", Income, now)
    await _heads(ctx, "expense_head", "expense_head", "exp_category", ExpenseHead, now)
    await _entries(ctx, "expense", "expenses", "exp_head_id", "expense_head", Expense, now)
    await ctx.commit()


async def _heads(
    ctx: Context, entity: str, table: str, column: str, model: Any, now: datetime
) -> None:
    live = await existing_by_lower(ctx, model)
    mapping = await ctx.idmap.load(entity)
    taken = {k for k, v in live.items() if v not in mapping.values()}
    items = []
    for row in ctx.legacy.all(table):
        name = cv.text(row.get(column), 100)
        if not name:
            ctx.skip(entity, table, row["id"], "missing_name", "Empty head name")
            continue
        deleted = cv.yes(row.get("is_deleted"))
        if not deleted:
            # live names are unique (case-insensitive); deleted heads may repeat a name
            if name.lower() in taken:
                ctx.warn(entity, table, row["id"], "name_changed", "Duplicate head name; suffixed")
            name = unique_name(name, taken, 100)
        items.append(
            (
                row["id"],
                {
                    "name": name,
                    "description": cv.text(row.get("description")),
                    "is_active": cv.yes(row.get("is_active") or "yes"),
                    "deleted_at": now if deleted else None,
                },
            )
        )
    await ctx.upsert(entity, model, items)


async def _entries(
    ctx: Context,
    entity: str,
    table: str,
    head_col: str,
    head_entity: str,
    model: Any,
    now: datetime,
) -> None:
    for batch in ctx.legacy.batches(table, ctx.batch_size):
        items = []
        for row in batch:
            head = await ctx.idmap.get(head_entity, row.get(head_col))
            amount = cv.money(row.get("amount"))
            day = cv.to_date(row.get("date"))
            if head is None or amount <= 0 or day is None:
                ctx.skip(
                    entity,
                    table,
                    row["id"],
                    "invalid_row",
                    "Head not migrated, amount <= 0 or missing date",
                )
                continue
            if cv.text(row.get("documents")):
                ctx.issue(
                    entity, table, row["id"], "files_not_migrated", "Attachment not copied", "info"
                )
            if cv.truncated(row.get("invoice_no"), 50):
                ctx.warn(entity, table, row["id"], "truncated", "Invoice number cut to 50 chars")
            items.append(
                (
                    row["id"],
                    {
                        "head_id": head,
                        "name": cv.text(row.get("name"), 150) or "(no name)",
                        "invoice_no": cv.text(row.get("invoice_no"), 50),
                        "entry_date": day,
                        "amount": amount,
                        "note": cv.text(row.get("note")),
                        "attachment_file_id": None,
                        "created_by_id": None,
                        "deleted_at": now if cv.yes(row.get("is_deleted")) else None,
                    },
                )
            )
        await ctx.upsert(entity, model, items)
        await ctx.commit()
