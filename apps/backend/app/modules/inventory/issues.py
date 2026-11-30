"""Issuing items to staff, students or departments; returns (partial allowed) and
cancellation. Every change is a ledger movement posted under the item/store lock."""

from __future__ import annotations

from datetime import date
from typing import Any

from sqlalchemy import func
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import audit
from app.core.deps import CurrentUser
from app.core.errors import Conflict, NotFound, ValidationFailed
from app.core.pagination import Page, PageParams, apply_sort, paginate
from app.modules.core_staff.models import Department, Staff
from app.modules.core_students.models import Student
from app.modules.inventory import repository as repo
from app.modules.inventory.common import check_range, today
from app.modules.inventory.models import (
    InventoryIssue,
    InventoryIssueStatus,
    InventoryItem,
    InventoryMovementType,
    InventoryRecipientType,
)
from app.modules.inventory.schemas import (
    InventoryIssueCreate,
    InventoryIssueRead,
    InventoryIssueReturn,
)
from app.modules.inventory.stock import active_item, active_store, post_movement

ISSUE_SORT: dict[str, Any] = {
    "issued_on": InventoryIssue.issued_on,
    "expected_return_on": InventoryIssue.expected_return_on,
    "quantity": InventoryIssue.quantity,
    "item_name": func.lower(InventoryItem.name),
    "status": InventoryIssue.status,
}
TARGET_COLUMN = {
    InventoryRecipientType.STAFF: "staff_id",
    InventoryRecipientType.STUDENT: "student_id",
    InventoryRecipientType.DEPARTMENT: "department_id",
}


def is_overdue(issue: InventoryIssue, on: date) -> bool:
    return (
        issue.status is InventoryIssueStatus.ISSUED
        and issue.expected_return_on is not None
        and issue.expected_return_on < on
    )


def _recipient_name(row: Any) -> str:
    issue: InventoryIssue = row[0]
    staff_first, staff_last, employee_id = row[5:8]
    s_first, s_middle, s_last, admission_no = row[8:12]
    department = row[12]
    if issue.recipient_type is InventoryRecipientType.STAFF:
        name = " ".join(p for p in (staff_first, staff_last) if p)
        return f"{name} ({employee_id})" if employee_id else name
    if issue.recipient_type is InventoryRecipientType.STUDENT:
        name = " ".join(p for p in (s_first, s_middle, s_last) if p)
        return f"{name} ({admission_no})" if admission_no else name
    return str(department or "")


def issue_read(row: Any, on: date) -> InventoryIssueRead:
    issue: InventoryIssue = row[0]
    item_name, unit, category_name, store_name = row[1:5]
    recipient_id = getattr(issue, TARGET_COLUMN[issue.recipient_type])
    return InventoryIssueRead(
        id=issue.id,
        item_id=issue.item_id,
        item_name=item_name,
        unit=unit,
        category_name=category_name,
        store_id=issue.store_id,
        store_name=store_name,
        quantity=issue.quantity,
        returned_quantity=issue.returned_quantity,
        outstanding=(
            issue.quantity - issue.returned_quantity
            if issue.status is not InventoryIssueStatus.CANCELLED
            else 0
        ),
        recipient_type=issue.recipient_type,
        recipient_id=recipient_id,
        recipient_name=_recipient_name(row),
        issued_on=issue.issued_on,
        expected_return_on=issue.expected_return_on,
        returned_on=issue.returned_on,
        status=issue.status,
        overdue=is_overdue(issue, on),
        note=issue.note,
        issued_by=row[13],
        created_at=issue.created_at,
    )


def issues_filtered(
    search: str | None,
    *,
    status: InventoryIssueStatus | None = None,
    item_id: int | None = None,
    store_id: int | None = None,
    category_id: int | None = None,
    recipient_type: InventoryRecipientType | None = None,
    date_from: date | None = None,
    date_to: date | None = None,
    overdue_on: date | None = None,
) -> Any:
    check_range(date_from, date_to)
    stmt = repo.issues_stmt()
    for column, value in (
        (InventoryIssue.status, status),
        (InventoryIssue.item_id, item_id),
        (InventoryIssue.store_id, store_id),
        (InventoryItem.category_id, category_id),
        (InventoryIssue.recipient_type, recipient_type),
    ):
        if value is not None:
            stmt = stmt.where(column == value)
    if date_from:
        stmt = stmt.where(InventoryIssue.issued_on >= date_from)
    if date_to:
        stmt = stmt.where(InventoryIssue.issued_on <= date_to)
    if overdue_on is not None:
        stmt = stmt.where(
            InventoryIssue.status == InventoryIssueStatus.ISSUED,
            InventoryIssue.expected_return_on < overdue_on,
        )
    if search:
        stmt = stmt.where(repo.issue_search(search))
    return stmt


async def list_issues(
    db: AsyncSession, params: PageParams, *, overdue: bool = False, **filters: Any
) -> Page[InventoryIssueRead]:
    on = await today(db)
    stmt = issues_filtered(params.search, overdue_on=on if overdue else None, **filters)
    stmt = apply_sort(stmt, params.sort or "-issued_on", ISSUE_SORT, [InventoryIssue.id.desc()])
    rows, total = await paginate(db, stmt, params, scalars=False)
    return Page[InventoryIssueRead](
        items=[issue_read(r, on) for r in rows], total=total, page=params.page, size=params.size
    )


async def get_issue(db: AsyncSession, issue_id: int) -> InventoryIssueRead:
    row = (await db.execute(repo.issues_stmt().where(InventoryIssue.id == issue_id))).one_or_none()
    if row is None:
        raise NotFound("Issue not found")
    return issue_read(row, await today(db))


async def _check_recipient(db: AsyncSession, kind: InventoryRecipientType, target_id: int) -> None:
    model: Any = {
        InventoryRecipientType.STAFF: Staff,
        InventoryRecipientType.STUDENT: Student,
        InventoryRecipientType.DEPARTMENT: Department,
    }[kind]
    target = await db.get(model, target_id)
    if target is None or target.deleted_at is not None:
        raise ValidationFailed(
            f"Unknown {kind.value}", details={"recipient_id": f"Unknown {kind.value}"}
        )
    if not target.is_active:
        raise ValidationFailed(
            f"This {kind.value} is inactive", details={"recipient_id": f"Inactive {kind.value}"}
        )


async def issue_locked(
    db: AsyncSession, actor: CurrentUser | None, data: InventoryIssueCreate, on: date
) -> InventoryIssue:
    """Validates, posts the ``issue`` movement under the balance lock (flushes only)."""
    if data.issued_on > on:
        raise ValidationFailed(
            "The issue date cannot be in the future", details={"issued_on": "Future"}
        )
    await active_item(db, data.item_id)
    await active_store(db, data.store_id)
    await _check_recipient(db, data.recipient_type, data.recipient_id)
    issue = InventoryIssue(
        item_id=data.item_id,
        store_id=data.store_id,
        quantity=data.quantity,
        returned_quantity=0,
        recipient_type=data.recipient_type,
        issued_on=data.issued_on,
        expected_return_on=data.expected_return_on,
        status=InventoryIssueStatus.ISSUED,
        note=data.note,
        issued_by_id=actor.id if actor else None,
        **{TARGET_COLUMN[data.recipient_type]: data.recipient_id},
    )
    # One savepoint for the document and its movement: a refused issue leaves nothing behind.
    async with db.begin_nested():
        db.add(issue)
        await db.flush()
        await post_movement(
            db,
            actor,
            item_id=data.item_id,
            store_id=data.store_id,
            movement_type=InventoryMovementType.ISSUE,
            quantity=-data.quantity,
            on=data.issued_on,
            issue_id=issue.id,
        )
    await audit.record(db, actor, "issue", "inventory_issue", issue.id, data.model_dump())
    return issue


async def create_issue(
    db: AsyncSession, actor: CurrentUser, data: InventoryIssueCreate
) -> InventoryIssueRead:
    issue = await issue_locked(db, actor, data, await today(db))
    await db.commit()
    return await get_issue(db, issue.id)


async def _open_issue(db: AsyncSession, issue_id: int) -> InventoryIssue:
    issue = await repo.lock_issue(db, issue_id)
    if issue is None:
        raise NotFound("Issue not found")
    if issue.status is not InventoryIssueStatus.ISSUED:
        raise Conflict(f"This issue is already {issue.status.value}", code="issue_closed")
    return issue


async def return_issue(
    db: AsyncSession, actor: CurrentUser, issue_id: int, data: InventoryIssueReturn
) -> InventoryIssueRead:
    on = await today(db)
    issue = await _open_issue(db, issue_id)
    outstanding = issue.quantity - issue.returned_quantity
    quantity = data.quantity or outstanding
    if quantity > outstanding:
        raise ValidationFailed(
            f"Only {outstanding} still out", details={"quantity": f"At most {outstanding}"}
        )
    returned_on = data.returned_on or on
    if returned_on > on or returned_on < issue.issued_on:
        raise ValidationFailed(
            "The return date must be between the issue date and today",
            details={"returned_on": "Out of range"},
        )
    await post_movement(
        db,
        actor,
        item_id=issue.item_id,
        store_id=issue.store_id,
        movement_type=InventoryMovementType.RETURN,
        quantity=quantity,
        on=returned_on,
        issue_id=issue.id,
        note=data.note,
    )
    issue.returned_quantity += quantity
    issue.returned_on = returned_on
    if issue.returned_quantity == issue.quantity:
        issue.status = InventoryIssueStatus.RETURNED
    await audit.record(
        db,
        actor,
        "return",
        "inventory_issue",
        issue.id,
        {"quantity": quantity, "returned_on": returned_on, "status": issue.status.value},
    )
    await db.commit()
    return await get_issue(db, issue.id)


async def cancel_issue(db: AsyncSession, actor: CurrentUser, issue_id: int) -> None:
    """For an issue entered by mistake: puts the stock back with an adjustment."""
    on = await today(db)
    issue = await _open_issue(db, issue_id)
    if issue.returned_quantity:
        raise Conflict(
            "Part of this issue was returned; return the rest instead", code="issue_partly_returned"
        )
    await post_movement(
        db,
        actor,
        item_id=issue.item_id,
        store_id=issue.store_id,
        movement_type=InventoryMovementType.ADJUSTMENT,
        quantity=issue.quantity,
        on=on,
        issue_id=issue.id,
        note=f"Issue #{issue.id} cancelled",
    )
    issue.status = InventoryIssueStatus.CANCELLED
    await audit.record(
        db, actor, "cancel", "inventory_issue", issue.id, {"quantity": issue.quantity}
    )
    await db.commit()
