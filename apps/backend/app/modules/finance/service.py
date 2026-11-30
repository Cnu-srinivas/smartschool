"""Income and expense: heads and entries (one generic implementation for both ledgers)."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Any, Literal

from fastapi import UploadFile
from sqlalchemy import Select, exists, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import audit
from app.core.deps import CurrentUser
from app.core.errors import Conflict, NotFound, ValidationFailed
from app.core.pagination import Page, PageParams, apply_sort, like_pattern, paginate
from app.core.storage import FileKind, Storage
from app.modules.files import service as file_service
from app.modules.files.models import StoredFile
from app.modules.finance.models import Expense, ExpenseHead, Income, IncomeHead
from app.modules.finance.schemas import (
    AttachmentRead,
    EntryCreate,
    EntryPage,
    EntryRead,
    EntryUpdate,
    HeadCreate,
    HeadRead,
    HeadUpdate,
)

Kind = Literal["income", "expense"]
ATTACHMENT_EXTENSIONS = {"pdf", "jpg", "jpeg", "png", "webp", "doc", "docx", "xls", "xlsx", "csv"}
HEAD_FIELDS = ("name", "description", "is_active")
ENTRY_FIELDS = (
    "head_id",
    "name",
    "invoice_no",
    "entry_date",
    "amount",
    "note",
    "attachment_file_id",
)


@dataclass(frozen=True, slots=True)
class Ledger:
    kind: Kind
    head: type[IncomeHead] | type[ExpenseHead]
    entry: type[Income] | type[Expense]

    @property
    def head_entity(self) -> str:
        return f"{self.kind}_head"


LEDGERS: dict[Kind, Ledger] = {
    "income": Ledger("income", IncomeHead, Income),
    "expense": Ledger("expense", ExpenseHead, Expense),
}


# --- Heads -------------------------------------------------------------------------------------


async def _head_or_404(db: AsyncSession, ledger: Ledger, head_id: int) -> Any:
    head = await db.get(ledger.head, head_id)
    if head is None or head.deleted_at is not None:
        raise NotFound(f"{ledger.kind.title()} head not found")
    return head


async def _head_name_taken(
    db: AsyncSession, ledger: Ledger, name: str, exclude_id: int | None = None
) -> bool:
    model = ledger.head
    stmt = select(model.id).where(
        func.lower(model.name) == name.lower(), model.deleted_at.is_(None)
    )
    if exclude_id:
        stmt = stmt.where(model.id != exclude_id)
    return (await db.execute(stmt.limit(1))).first() is not None


async def list_heads(
    db: AsyncSession, ledger: Ledger, params: PageParams, is_active: bool | None
) -> Page[HeadRead]:
    model = ledger.head
    stmt = select(model).where(model.deleted_at.is_(None))
    if params.search:
        stmt = stmt.where(model.name.ilike(like_pattern(params.search), escape="\\"))
    if is_active is not None:
        stmt = stmt.where(model.is_active.is_(is_active))
    stmt = apply_sort(
        stmt, params.sort, {"name": model.name, "created_at": model.created_at}, [model.name]
    )
    rows, total = await paginate(db, stmt, params)
    return Page[HeadRead](
        items=[HeadRead.model_validate(r) for r in rows],
        total=total,
        page=params.page,
        size=params.size,
    )


async def get_head(db: AsyncSession, ledger: Ledger, head_id: int) -> HeadRead:
    return HeadRead.model_validate(await _head_or_404(db, ledger, head_id))


async def create_head(
    db: AsyncSession, ledger: Ledger, actor: CurrentUser, data: HeadCreate
) -> HeadRead:
    if await _head_name_taken(db, ledger, data.name):
        raise Conflict("A head with this name already exists", code="duplicate_name")
    head = ledger.head(**data.model_dump())
    db.add(head)
    await db.flush()
    await audit.record(
        db, actor, "create", ledger.head_entity, head.id, audit.snapshot(head, HEAD_FIELDS)
    )
    await db.commit()
    return HeadRead.model_validate(head)


async def update_head(
    db: AsyncSession, ledger: Ledger, actor: CurrentUser, head_id: int, data: HeadUpdate
) -> HeadRead:
    head = await _head_or_404(db, ledger, head_id)
    changes = data.model_dump(exclude_unset=True)
    for key in ("name", "is_active"):
        if key in changes and changes[key] is None:
            raise ValidationFailed(f"{key} cannot be null")
    if "name" in changes and await _head_name_taken(db, ledger, changes["name"], head.id):
        raise Conflict("A head with this name already exists", code="duplicate_name")
    before = audit.snapshot(head, HEAD_FIELDS)
    for key, value in changes.items():
        setattr(head, key, value)
    await audit.record(
        db,
        actor,
        "update",
        ledger.head_entity,
        head.id,
        audit.diff(before, audit.snapshot(head, HEAD_FIELDS)),
    )
    await db.commit()
    return HeadRead.model_validate(head)


async def delete_head(db: AsyncSession, ledger: Ledger, actor: CurrentUser, head_id: int) -> None:
    head = await _head_or_404(db, ledger, head_id)
    entry = ledger.entry
    used = await db.scalar(
        select(exists().where(entry.head_id == head.id, entry.deleted_at.is_(None)))
    )
    if used:
        raise Conflict(
            "This head has entries; move or delete them first, or deactivate the head",
            code="in_use",
        )
    head.soft_delete()
    await audit.record(db, actor, "delete", ledger.head_entity, head.id, {"name": head.name})
    await db.commit()


# --- Entries -----------------------------------------------------------------------------------


def entries_stmt(
    ledger: Ledger,
    *,
    search: str | None,
    head_id: int | None,
    date_from: date | None,
    date_to: date | None,
) -> Select[Any]:
    entry, head = ledger.entry, ledger.head
    stmt = select(entry).join(head, head.id == entry.head_id).where(entry.deleted_at.is_(None))
    if head_id:
        stmt = stmt.where(entry.head_id == head_id)
    if date_from:
        stmt = stmt.where(entry.entry_date >= date_from)
    if date_to:
        stmt = stmt.where(entry.entry_date <= date_to)
    if search:
        pattern = like_pattern(search)
        stmt = stmt.where(
            or_(
                entry.name.ilike(pattern, escape="\\"),
                entry.invoice_no.ilike(pattern, escape="\\"),
                entry.note.ilike(pattern, escape="\\"),
                head.name.ilike(pattern, escape="\\"),
            )
        )
    return stmt


async def _entry_reads(db: AsyncSession, ledger: Ledger, rows: list[Any]) -> list[EntryRead]:
    head_ids = {r.head_id for r in rows}
    heads = (
        {
            h.id: h.name
            for h in (await db.execute(select(ledger.head).where(ledger.head.id.in_(head_ids))))
            .scalars()
            .all()
        }
        if head_ids
        else {}
    )
    file_ids = {r.attachment_file_id for r in rows if r.attachment_file_id}
    files = (
        {
            f.id: f.original_name
            for f in (await db.execute(select(StoredFile).where(StoredFile.id.in_(file_ids))))
            .scalars()
            .all()
        }
        if file_ids
        else {}
    )
    result = []
    for r in rows:
        read = EntryRead.model_validate(r)
        read.head_name = heads.get(r.head_id, "")
        read.attachment_name = files.get(r.attachment_file_id) if r.attachment_file_id else None
        result.append(read)
    return result


async def list_entries(
    db: AsyncSession,
    ledger: Ledger,
    params: PageParams,
    *,
    head_id: int | None,
    date_from: date | None,
    date_to: date | None,
) -> EntryPage:
    if date_from and date_to and date_from > date_to:
        raise ValidationFailed("date_from must be on or before date_to")
    entry = ledger.entry
    base = entries_stmt(
        ledger, search=params.search, head_id=head_id, date_from=date_from, date_to=date_to
    )
    total_amount = await db.scalar(
        select(func.coalesce(func.sum(base.subquery().c.amount), Decimal("0.00")))
    )
    stmt = apply_sort(
        base,
        params.sort,
        {"entry_date": entry.entry_date, "amount": entry.amount, "name": entry.name},
        [entry.entry_date.desc(), entry.id.desc()],
    )
    rows, total = await paginate(db, stmt, params)
    return EntryPage(
        items=await _entry_reads(db, ledger, rows),
        total=total,
        page=params.page,
        size=params.size,
        total_amount=total_amount or Decimal("0.00"),
    )


async def _entry_or_404(db: AsyncSession, ledger: Ledger, entry_id: int) -> Any:
    obj = await db.get(ledger.entry, entry_id)
    if obj is None or obj.deleted_at is not None:
        raise NotFound(f"{ledger.kind.title()} entry not found")
    return obj


async def get_entry(db: AsyncSession, ledger: Ledger, entry_id: int) -> EntryRead:
    return (await _entry_reads(db, ledger, [await _entry_or_404(db, ledger, entry_id)]))[0]


async def _check_refs(
    db: AsyncSession, ledger: Ledger, actor: CurrentUser, changes: dict[str, Any]
) -> None:
    if "head_id" in changes:
        head = await db.get(ledger.head, changes["head_id"])
        if head is None or head.deleted_at is not None:
            raise ValidationFailed("Unknown head", details={"head_id": changes["head_id"]})
        if not head.is_active:
            raise ValidationFailed("This head is inactive", code="head_inactive")
    file_id = changes.get("attachment_file_id")
    if file_id is not None:
        stored = await db.get(StoredFile, file_id)
        if (
            stored is None
            or stored.deleted_at is not None
            or stored.category != f"{ledger.kind}_attachment"
            or (stored.uploaded_by_id != actor.id and not actor.has(ledger.kind, "view"))
        ):
            raise ValidationFailed("Unknown attachment", details={"attachment_file_id": file_id})


async def create_entry(
    db: AsyncSession, ledger: Ledger, actor: CurrentUser, data: EntryCreate
) -> EntryRead:
    values = data.model_dump()
    await _check_refs(db, ledger, actor, values)
    obj = ledger.entry(**values, created_by_id=actor.id)
    db.add(obj)
    await db.flush()
    await audit.record(db, actor, "create", ledger.kind, obj.id, audit.snapshot(obj, ENTRY_FIELDS))
    await db.commit()
    return await get_entry(db, ledger, obj.id)


async def update_entry(
    db: AsyncSession, ledger: Ledger, actor: CurrentUser, entry_id: int, data: EntryUpdate
) -> EntryRead:
    obj = await _entry_or_404(db, ledger, entry_id)
    changes = data.model_dump(exclude_unset=True)
    for key in ("head_id", "name", "entry_date", "amount"):
        if key in changes and changes[key] is None:
            raise ValidationFailed(f"{key} cannot be null")
    await _check_refs(db, ledger, actor, changes)
    before = audit.snapshot(obj, ENTRY_FIELDS)
    for key, value in changes.items():
        setattr(obj, key, value)
    await audit.record(
        db,
        actor,
        "update",
        ledger.kind,
        obj.id,
        audit.diff(before, audit.snapshot(obj, ENTRY_FIELDS)),
    )
    await db.commit()
    return await get_entry(db, ledger, obj.id)


async def delete_entry(db: AsyncSession, ledger: Ledger, actor: CurrentUser, entry_id: int) -> None:
    obj = await _entry_or_404(db, ledger, entry_id)
    obj.soft_delete()
    await audit.record(
        db, actor, "delete", ledger.kind, obj.id, {"name": obj.name, "amount": obj.amount}
    )
    await db.commit()


async def upload_attachment(
    db: AsyncSession, ledger: Ledger, storage: Storage, actor: CurrentUser, upload: UploadFile
) -> AttachmentRead:
    stored = await file_service.save_upload(
        db,
        storage,
        actor,
        upload,
        kind=FileKind.ANY,
        category=f"{ledger.kind}_attachment",
        allowed_extensions=ATTACHMENT_EXTENSIONS,
    )
    await db.commit()
    return AttachmentRead(
        file_id=stored.id,
        original_name=stored.original_name,
        size_bytes=stored.size_bytes,
        content_type=stored.content_type,
    )


async def attachment_file(db: AsyncSession, ledger: Ledger, entry_id: int) -> StoredFile:
    obj = await _entry_or_404(db, ledger, entry_id)
    if obj.attachment_file_id is None:
        raise NotFound("This entry has no attachment")
    stored = await db.get(StoredFile, obj.attachment_file_id)
    if stored is None or stored.deleted_at is not None:
        raise NotFound("Attachment not found")
    return stored


# --- System entries (posted by other modules) ---------------------------------------------------

SALARY_HEAD_NAME = "Salaries"


async def expense_head_usable(db: AsyncSession, head_id: int) -> bool:
    head = await db.get(ExpenseHead, head_id)
    return head is not None and head.deleted_at is None and head.is_active


async def ensure_expense_head(
    db: AsyncSession, name: str = SALARY_HEAD_NAME, description: str | None = None
) -> ExpenseHead:
    """Active, non-deleted expense head with this name (case-insensitive); created if missing.
    No commit."""
    head = (
        await db.execute(
            select(ExpenseHead).where(
                func.lower(ExpenseHead.name) == name.lower(), ExpenseHead.deleted_at.is_(None)
            )
        )
    ).scalar_one_or_none()
    if head is None:
        head = ExpenseHead(name=name, description=description, is_active=True)
        db.add(head)
        await db.flush()
    return head


async def record_system_expense(
    db: AsyncSession,
    actor: CurrentUser | None,
    *,
    head_id: int,
    name: str,
    amount: Decimal,
    entry_date: date,
    invoice_no: str | None = None,
    note: str | None = None,
) -> Expense:
    """Post an expense on behalf of another module (e.g. a paid payslip). Validates the head
    and amount, audits, flushes; the caller commits in its own transaction."""
    if amount <= 0:
        raise ValidationFailed("An expense amount must be positive", code="invalid_amount")
    head = await db.get(ExpenseHead, head_id)
    if head is None or head.deleted_at is not None or not head.is_active:
        raise ValidationFailed(
            "The expense head is missing or inactive",
            code="head_inactive",
            details={"head_id": head_id},
        )
    obj = Expense(
        head_id=head_id,
        name=name[:150],
        invoice_no=invoice_no[:50] if invoice_no else None,
        entry_date=entry_date,
        amount=amount,
        note=note,
        created_by_id=actor.id if actor else None,
    )
    db.add(obj)
    await db.flush()
    await audit.record(db, actor, "create", "expense", obj.id, audit.snapshot(obj, ENTRY_FIELDS))
    return obj


async def void_system_expense(
    db: AsyncSession, actor: CurrentUser | None, expense_id: int, reason: str
) -> bool:
    """Soft-delete an expense posted by :func:`record_system_expense` (no commit). Returns
    False when it was already deleted."""
    obj = await db.get(Expense, expense_id)
    if obj is None or obj.deleted_at is not None:
        return False
    obj.soft_delete()
    await audit.record(
        db, actor, "delete", "expense", obj.id, {"name": obj.name, "amount": obj.amount,
                                                "reason": reason}
    )  # fmt: skip
    return True
