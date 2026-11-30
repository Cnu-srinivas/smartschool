"""Fee setup: fee types, fee groups, fee structures (+ lines), discounts and reminder rules.

Also the public API for modules that bill through fees (transport, hostel):
``sync_external_lines`` / ``external_line_states`` (see the last section).
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Any

from pydantic import ValidationError
from sqlalchemy import delete, exists, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import audit
from app.core.db import utcnow
from app.core.deps import CurrentUser
from app.core.errors import Conflict, NotFound, ValidationFailed
from app.core.pagination import Page, PageParams, apply_sort, paginate
from app.modules.academic_years.models import AcademicYear
from app.modules.core_academics.models import ClassSection, SchoolClass
from app.modules.core_students.models import Enrollment
from app.modules.fees import calc
from app.modules.fees import repository as repo
from app.modules.fees.models import (
    ZERO,
    FeeDiscount,
    FeeDiscountApplication,
    FeeDiscountFeeType,
    FeeGroup,
    FeeInvoice,
    FeeInvoiceLine,
    FeePaymentAllocation,
    FeeReminderLog,
    FeeReminderRule,
    FeeStructure,
    FeeStructureLine,
    FeeType,
    InvoiceKind,
    InvoiceStatus,
    LineKind,
)
from app.modules.fees.schemas import (
    FeeDiscountCreate,
    FeeDiscountRead,
    FeeDiscountUpdate,
    FeeGroupCreate,
    FeeGroupRead,
    FeeGroupUpdate,
    FeeStructureCreate,
    FeeStructureRead,
    FeeStructureUpdate,
    FeeTypeCreate,
    FeeTypeRead,
    FeeTypeUpdate,
    ReminderRuleRead,
    ReminderRulesUpdate,
    StructureLineInput,
    StructureLineRead,
)

TYPE_FIELDS = ("name", "code", "description", "is_active")
GROUP_FIELDS = ("name", "description", "is_active")
DISCOUNT_FIELDS = (
    "name", "code", "description", "kind", "value", "valid_from", "valid_until", "max_uses",
    "is_active",
)  # fmt: skip

# --- Fee types ---------------------------------------------------------------------------------

TYPE_SORT = {"name": FeeType.name, "code": FeeType.code, "created_at": FeeType.created_at}


async def _type_or_404(db: AsyncSession, type_id: int) -> FeeType:
    obj = await repo.get_type(db, type_id)
    if obj is None:
        raise NotFound("Fee type not found")
    return obj


async def list_types(
    db: AsyncSession, params: PageParams, is_active: bool | None
) -> Page[FeeTypeRead]:
    stmt = apply_sort(
        repo.list_types_stmt(params.search, is_active), params.sort, TYPE_SORT, [FeeType.name]
    )
    rows, total = await paginate(db, stmt, params)
    return Page[FeeTypeRead](
        items=[FeeTypeRead.model_validate(r) for r in rows],
        total=total,
        page=params.page,
        size=params.size,
    )


async def get_type(db: AsyncSession, type_id: int) -> FeeTypeRead:
    return FeeTypeRead.model_validate(await _type_or_404(db, type_id))


async def create_type(db: AsyncSession, actor: CurrentUser, data: FeeTypeCreate) -> FeeTypeRead:
    if await repo.type_code_taken(db, data.code):
        raise Conflict("A fee type with this code already exists", code="duplicate_code")
    obj = FeeType(**data.model_dump())
    db.add(obj)
    await db.flush()
    await audit.record(db, actor, "create", "fee_type", obj.id, audit.snapshot(obj, TYPE_FIELDS))
    await db.commit()
    return FeeTypeRead.model_validate(obj)


async def update_type(
    db: AsyncSession, actor: CurrentUser, type_id: int, data: FeeTypeUpdate
) -> FeeTypeRead:
    obj = await _type_or_404(db, type_id)
    changes = data.model_dump(exclude_unset=True)
    for key in ("name", "code", "is_active"):
        if key in changes and changes[key] is None:
            raise ValidationFailed(f"{key} cannot be null")
    if "code" in changes and await repo.type_code_taken(db, changes["code"], obj.id):
        raise Conflict("A fee type with this code already exists", code="duplicate_code")
    before = audit.snapshot(obj, TYPE_FIELDS)
    for key, value in changes.items():
        setattr(obj, key, value)
    await audit.record(
        db,
        actor,
        "update",
        "fee_type",
        obj.id,
        audit.diff(before, audit.snapshot(obj, TYPE_FIELDS)),
    )
    await db.commit()
    return FeeTypeRead.model_validate(obj)


async def delete_type(db: AsyncSession, actor: CurrentUser, type_id: int) -> None:
    obj = await _type_or_404(db, type_id)
    if await repo.type_in_use(db, obj.id):
        raise Conflict(
            "This fee type is used by fee structures or invoices; deactivate it instead",
            code="in_use",
        )
    obj.soft_delete()
    await audit.record(db, actor, "delete", "fee_type", obj.id, {"code": obj.code})
    await db.commit()


# --- Fee groups --------------------------------------------------------------------------------

GROUP_SORT = {"name": FeeGroup.name, "created_at": FeeGroup.created_at}


async def _group_or_404(db: AsyncSession, group_id: int) -> FeeGroup:
    obj = await repo.get_group(db, group_id)
    if obj is None:
        raise NotFound("Fee group not found")
    return obj


async def list_groups(
    db: AsyncSession, params: PageParams, is_active: bool | None
) -> Page[FeeGroupRead]:
    stmt = apply_sort(
        repo.list_groups_stmt(params.search, is_active), params.sort, GROUP_SORT, [FeeGroup.name]
    )
    rows, total = await paginate(db, stmt, params)
    return Page[FeeGroupRead](
        items=[FeeGroupRead.model_validate(r) for r in rows],
        total=total,
        page=params.page,
        size=params.size,
    )


async def get_group(db: AsyncSession, group_id: int) -> FeeGroupRead:
    return FeeGroupRead.model_validate(await _group_or_404(db, group_id))


async def create_group(db: AsyncSession, actor: CurrentUser, data: FeeGroupCreate) -> FeeGroupRead:
    if await repo.group_name_taken(db, data.name):
        raise Conflict("A fee group with this name already exists", code="duplicate_name")
    obj = FeeGroup(**data.model_dump())
    db.add(obj)
    await db.flush()
    await audit.record(db, actor, "create", "fee_group", obj.id, audit.snapshot(obj, GROUP_FIELDS))
    await db.commit()
    return FeeGroupRead.model_validate(obj)


async def update_group(
    db: AsyncSession, actor: CurrentUser, group_id: int, data: FeeGroupUpdate
) -> FeeGroupRead:
    obj = await _group_or_404(db, group_id)
    changes = data.model_dump(exclude_unset=True)
    for key in ("name", "is_active"):
        if key in changes and changes[key] is None:
            raise ValidationFailed(f"{key} cannot be null")
    if "name" in changes and await repo.group_name_taken(db, changes["name"], obj.id):
        raise Conflict("A fee group with this name already exists", code="duplicate_name")
    before = audit.snapshot(obj, GROUP_FIELDS)
    for key, value in changes.items():
        setattr(obj, key, value)
    await audit.record(
        db,
        actor,
        "update",
        "fee_group",
        obj.id,
        audit.diff(before, audit.snapshot(obj, GROUP_FIELDS)),
    )
    await db.commit()
    return FeeGroupRead.model_validate(obj)


async def delete_group(db: AsyncSession, actor: CurrentUser, group_id: int) -> None:
    obj = await _group_or_404(db, group_id)
    if await repo.group_in_use(db, obj.id):
        raise Conflict(
            "This fee group has fee structures or invoices; deactivate it instead", code="in_use"
        )
    obj.soft_delete()
    await audit.record(db, actor, "delete", "fee_group", obj.id, {"name": obj.name})
    await db.commit()


# --- Fee structures ----------------------------------------------------------------------------

STRUCTURE_SORT = {"created_at": FeeStructure.created_at, "fee_group": FeeGroup.name}


async def _structure_or_404(db: AsyncSession, structure_id: int) -> FeeStructure:
    obj = await repo.get_structure(db, structure_id)
    if obj is None:
        raise NotFound("Fee structure not found")
    return obj


async def _target_label(db: AsyncSession, structure: FeeStructure) -> str:
    if structure.class_section_id:
        labels = await repo.class_section_labels(db, [structure.class_section_id])
        return labels.get(structure.class_section_id, "")
    school_class = await db.get(SchoolClass, structure.class_id)
    return school_class.name if school_class else ""


async def structure_reads(db: AsyncSession, rows: list[FeeStructure]) -> list[FeeStructureRead]:
    type_ids = {line.fee_type_id for s in rows for line in s.lines}
    types = await repo.type_names(db, type_ids)
    groups = await repo.group_names(db, {s.fee_group_id for s in rows})
    counts = await repo.assigned_counts(db, [s.id for s in rows])
    result = []
    for s in rows:
        lines = [
            StructureLineRead(
                id=line.id,
                fee_type_id=line.fee_type_id,
                fee_type_name=types.get(line.fee_type_id, ""),
                amount=line.amount,
                due_date=line.due_date,
                fine_rule=calc.parse_rule(line.fine_rule),
            )
            for line in s.lines
        ]
        result.append(
            FeeStructureRead(
                id=s.id,
                fee_group_id=s.fee_group_id,
                fee_group_name=groups.get(s.fee_group_id, ""),
                academic_year_id=s.academic_year_id,
                class_id=s.class_id,
                class_section_id=s.class_section_id,
                target_label=await _target_label(db, s),
                is_active=s.is_active,
                total_amount=calc.total(line.amount for line in s.lines),
                assigned_count=counts.get(s.id, 0),
                lines=lines,
                created_at=s.created_at,
            )
        )
    return result


async def list_structures(
    db: AsyncSession,
    params: PageParams,
    year: AcademicYear,
    fee_group_id: int | None,
    class_id: int | None,
    class_section_id: int | None,
) -> Page[FeeStructureRead]:
    stmt = repo.list_structures_stmt(
        year.id, fee_group_id, class_id, class_section_id, params.search
    )
    stmt = apply_sort(stmt, params.sort, STRUCTURE_SORT, [FeeGroup.name, FeeStructure.id])
    rows, total = await paginate(db, stmt, params)
    return Page[FeeStructureRead](
        items=await structure_reads(db, rows), total=total, page=params.page, size=params.size
    )


async def get_structure(db: AsyncSession, structure_id: int) -> FeeStructureRead:
    obj = await _structure_or_404(db, structure_id)
    return (await structure_reads(db, [obj]))[0]


async def _validate_lines(db: AsyncSession, lines: list[StructureLineInput]) -> None:
    for line in lines:
        fee_type = await repo.get_type(db, line.fee_type_id)
        if fee_type is None:
            raise ValidationFailed("Unknown fee type", details={"fee_type_id": line.fee_type_id})


def _line_snapshot(lines: list[StructureLineInput]) -> list[dict[str, Any]]:
    return [line.model_dump(mode="json") for line in lines]


async def create_structure(
    db: AsyncSession, actor: CurrentUser, data: FeeStructureCreate, year: AcademicYear
) -> FeeStructureRead:
    year_id = data.academic_year_id or year.id
    if await db.get(AcademicYear, year_id) is None:
        raise ValidationFailed("Unknown academic year", details={"academic_year_id": year_id})
    group = await repo.get_group(db, data.fee_group_id)
    if group is None:
        raise ValidationFailed("Unknown fee group", details={"fee_group_id": data.fee_group_id})
    if data.class_id and await db.get(SchoolClass, data.class_id) is None:
        raise ValidationFailed("Unknown class", details={"class_id": data.class_id})
    if data.class_section_id and await db.get(ClassSection, data.class_section_id) is None:
        raise ValidationFailed(
            "Unknown class section", details={"class_section_id": data.class_section_id}
        )
    await _validate_lines(db, data.lines)
    if await repo.structure_exists(db, group.id, year_id, data.class_id, data.class_section_id):
        raise Conflict(
            "This fee group already has a structure for that class in this academic year",
            code="duplicate_structure",
        )
    structure = FeeStructure(
        fee_group_id=group.id,
        academic_year_id=year_id,
        class_id=data.class_id,
        class_section_id=data.class_section_id,
        is_active=data.is_active,
    )
    db.add(structure)
    await db.flush()
    for line in data.lines:
        db.add(
            FeeStructureLine(
                fee_structure_id=structure.id,
                fee_type_id=line.fee_type_id,
                amount=line.amount,
                due_date=line.due_date,
                fine_rule=calc.dump_rule(line.fine_rule),
            )
        )
    await db.flush()
    await db.refresh(structure, attribute_names=["lines"])
    await audit.record(
        db,
        actor,
        "create",
        "fee_structure",
        structure.id,
        {
            "fee_group_id": group.id,
            "academic_year_id": year_id,
            "class_id": data.class_id,
            "class_section_id": data.class_section_id,
            "lines": _line_snapshot(data.lines),
        },
    )
    await db.commit()
    return await get_structure(db, structure.id)


async def update_structure(
    db: AsyncSession, actor: CurrentUser, structure_id: int, data: FeeStructureUpdate
) -> FeeStructureRead:
    """Edits the template only. Existing invoices keep their snapshot until re-synced."""
    structure = await _structure_or_404(db, structure_id)
    changes: dict[str, Any] = {}
    if data.is_active is not None and data.is_active != structure.is_active:
        changes["is_active"] = {"from": structure.is_active, "to": data.is_active}
        structure.is_active = data.is_active
    if data.lines is not None:
        await _validate_lines(db, data.lines)
        before = [
            {
                "fee_type_id": line.fee_type_id,
                "amount": str(line.amount),
                "due_date": str(line.due_date),
            }
            for line in structure.lines
        ]
        existing = {line.fee_type_id: line for line in structure.lines}
        wanted = {line.fee_type_id for line in data.lines}
        for fee_type_id, line in existing.items():
            if fee_type_id not in wanted:
                await db.delete(line)
        for item in data.lines:
            current = existing.get(item.fee_type_id)
            if current is None:
                db.add(
                    FeeStructureLine(
                        fee_structure_id=structure.id,
                        fee_type_id=item.fee_type_id,
                        amount=item.amount,
                        due_date=item.due_date,
                        fine_rule=calc.dump_rule(item.fine_rule),
                    )
                )
            else:
                current.amount = item.amount
                current.due_date = item.due_date
                current.fine_rule = calc.dump_rule(item.fine_rule)
        changes["lines"] = {"from": before, "to": _line_snapshot(data.lines)}
    await db.flush()
    await db.refresh(structure, attribute_names=["lines"])
    await audit.record(db, actor, "update", "fee_structure", structure.id, changes)
    await db.commit()
    return await get_structure(db, structure.id)


async def delete_structure(db: AsyncSession, actor: CurrentUser, structure_id: int) -> None:
    structure = await _structure_or_404(db, structure_id)
    assigned = await db.scalar(
        select(
            exists().where(
                FeeInvoice.fee_structure_id == structure.id,
                FeeInvoice.status == InvoiceStatus.ACTIVE,
            )
        )
    )
    if assigned:
        raise Conflict(
            "This structure is assigned to students; cancel those invoices first", code="in_use"
        )
    structure.soft_delete()
    await audit.record(db, actor, "delete", "fee_structure", structure.id, None)
    await db.commit()


# --- Discounts ---------------------------------------------------------------------------------

DISCOUNT_SORT = {
    "name": FeeDiscount.name,
    "code": FeeDiscount.code,
    "valid_until": FeeDiscount.valid_until,
    "created_at": FeeDiscount.created_at,
}


async def _discount_or_404(db: AsyncSession, discount_id: int) -> FeeDiscount:
    obj = await repo.get_discount(db, discount_id)
    if obj is None:
        raise NotFound("Fee discount not found")
    return obj


async def _discount_reads(db: AsyncSession, rows: list[FeeDiscount]) -> list[FeeDiscountRead]:
    counts = await repo.discount_used_counts(db, [d.id for d in rows])
    result = []
    for d in rows:
        read = FeeDiscountRead.model_validate(d)
        read.used_count = counts.get(d.id, 0)
        result.append(read)
    return result


async def list_discounts(
    db: AsyncSession, params: PageParams, is_active: bool | None
) -> Page[FeeDiscountRead]:
    stmt = apply_sort(
        repo.list_discounts_stmt(params.search, is_active),
        params.sort,
        DISCOUNT_SORT,
        [FeeDiscount.name],
    )
    rows, total = await paginate(db, stmt, params)
    return Page[FeeDiscountRead](
        items=await _discount_reads(db, rows), total=total, page=params.page, size=params.size
    )


async def get_discount(db: AsyncSession, discount_id: int) -> FeeDiscountRead:
    return (await _discount_reads(db, [await _discount_or_404(db, discount_id)]))[0]


async def _check_type_ids(db: AsyncSession, ids: list[int]) -> list[int]:
    unique = sorted(set(ids))
    for type_id in unique:
        if await repo.get_type(db, type_id) is None:
            raise ValidationFailed("Unknown fee type", details={"fee_type_id": type_id})
    return unique


async def create_discount(
    db: AsyncSession, actor: CurrentUser, data: FeeDiscountCreate
) -> FeeDiscountRead:
    if await repo.discount_code_taken(db, data.code):
        raise Conflict("A discount with this code already exists", code="duplicate_code")
    type_ids = await _check_type_ids(db, data.fee_type_ids)
    obj = FeeDiscount(**data.model_dump(exclude={"fee_type_ids"}))
    obj.fee_type_links = [FeeDiscountFeeType(fee_type_id=t) for t in type_ids]
    db.add(obj)
    await db.flush()
    snap = audit.snapshot(obj, DISCOUNT_FIELDS) | {"fee_type_ids": type_ids}
    await audit.record(db, actor, "create", "fee_discount", obj.id, snap)
    await db.commit()
    return await get_discount(db, obj.id)


async def update_discount(
    db: AsyncSession, actor: CurrentUser, discount_id: int, data: FeeDiscountUpdate
) -> FeeDiscountRead:
    obj = await _discount_or_404(db, discount_id)
    changes = data.model_dump(exclude_unset=True)
    for key in ("name", "code", "kind", "value", "is_active", "fee_type_ids"):
        if key in changes and changes[key] is None:
            raise ValidationFailed(f"{key} cannot be null")
    if "code" in changes and await repo.discount_code_taken(db, changes["code"], obj.id):
        raise Conflict("A discount with this code already exists", code="duplicate_code")
    kind = changes.get("kind", obj.kind)
    value: Decimal = changes.get("value", obj.value)
    if kind == "percentage" and value > 100:
        raise ValidationFailed("A percentage discount cannot exceed 100")
    valid_from = changes.get("valid_from", obj.valid_from)
    valid_until = changes.get("valid_until", obj.valid_until)
    if valid_from and valid_until and valid_from > valid_until:
        raise ValidationFailed("valid_from must be on or before valid_until")
    before = audit.snapshot(obj, DISCOUNT_FIELDS) | {"fee_type_ids": obj.fee_type_ids}
    if "fee_type_ids" in changes:
        type_ids = await _check_type_ids(db, changes.pop("fee_type_ids"))
        obj.fee_type_links = [FeeDiscountFeeType(fee_type_id=t) for t in type_ids]
    for key, val in changes.items():
        setattr(obj, key, val)
    await db.flush()
    after = audit.snapshot(obj, DISCOUNT_FIELDS) | {"fee_type_ids": obj.fee_type_ids}
    await audit.record(db, actor, "update", "fee_discount", obj.id, audit.diff(before, after))
    await db.commit()
    return await get_discount(db, obj.id)


async def delete_discount(db: AsyncSession, actor: CurrentUser, discount_id: int) -> None:
    obj = await _discount_or_404(db, discount_id)
    used = await db.scalar(select(exists().where(FeeDiscountApplication.fee_discount_id == obj.id)))
    if used:
        raise Conflict(
            "This discount has been applied to invoices; deactivate it instead", code="in_use"
        )
    obj.soft_delete()
    await audit.record(db, actor, "delete", "fee_discount", obj.id, {"code": obj.code})
    await db.commit()


# --- Reminder rules ----------------------------------------------------------------------------


async def list_reminder_rules(db: AsyncSession) -> list[ReminderRuleRead]:
    stmt = (
        select(FeeReminderRule)
        .order_by(FeeReminderRule.kind, FeeReminderRule.days)
        .execution_options(populate_existing=True)
    )
    rows = (await db.execute(stmt)).scalars()
    return [ReminderRuleRead.model_validate(r) for r in rows]


async def replace_reminder_rules(
    db: AsyncSession, actor: CurrentUser, data: ReminderRulesUpdate
) -> list[ReminderRuleRead]:
    existing = {(r.kind, r.days): r for r in (await db.execute(select(FeeReminderRule))).scalars()}
    wanted = {(r.kind, r.days): r for r in data.rules}
    for key, row in existing.items():
        if key not in wanted:
            # Logs cascade: removing a rule forgets what it already sent.
            await db.execute(delete(FeeReminderRule).where(FeeReminderRule.id == row.id))
    for key, rule in wanted.items():
        row = existing.get(key)
        if row is None:
            db.add(FeeReminderRule(**rule.model_dump()))
        else:
            row.is_active = rule.is_active
            row.send_email = rule.send_email
            row.send_sms = rule.send_sms
    await db.flush()
    await audit.record(
        db,
        actor,
        "update",
        "fee_reminder_rules",
        None,
        {"rules": [r.model_dump(mode="json") for r in data.rules]},
    )
    await db.commit()
    return await list_reminder_rules(db)


# --- External lines (transport, hostel, ...) --------------------------------------------------
#
# Modules that bill through fees decide *what* is billed; fees keeps the money rules. Their lines
# live on one "external" invoice per enrollment and source:
#   fee_invoices.fee_structure_id IS NULL, kind = regular, fee_group = the source's group
#   ("Transport fees"), and every line has the source's fee type (code = the source key).
# So reports can group or filter them by fee type, discounts and fines work as usual, and the
# collect screen and portal show them like any other invoice. The caller stores the line ids it
# gets back and passes them to later calls. Only *untouched* lines (no payment allocation, even a
# reversed one, no discount, no posted fine, nothing carried forward) can be changed or removed;
# anything else raises Conflict ``line_locked``. Lines on an invoice that staff cancelled are
# never touched: an update of such a line creates a new line instead.

EXTERNAL_SOURCES: dict[str, str] = {"transport": "Transport fees", "hostel": "Hostel fees"}


@dataclass(frozen=True, slots=True)
class ExternalLine:
    """A line to create (``line_id=None``) or update on a source's invoice."""

    description: str
    amount: Decimal
    due_date: date
    fine_rule: Mapping[str, Any]
    line_id: int | None = None


@dataclass(frozen=True, slots=True)
class ExternalLineState:
    line_id: int
    invoice_id: int
    invoice_active: bool
    description: str
    amount: Decimal
    discount_amount: Decimal
    paid_amount: Decimal
    carried_forward_amount: Decimal
    balance: Decimal
    due_date: date
    fine_rule: dict[str, Any]
    locked: bool

    @property
    def status(self) -> str:
        """``void`` (invoice cancelled), ``paid``, ``partial`` or ``unpaid``."""
        if not self.invoice_active:
            return "void"
        if self.balance <= 0:
            return "paid"
        settled = self.paid_amount + self.discount_amount + self.carried_forward_amount
        return "partial" if settled > 0 else "unpaid"


def _external_label(source: str) -> str:
    label = EXTERNAL_SOURCES.get(source)
    if label is None:  # programming error in the calling module
        raise ValueError(f"Unknown external fee source {source!r}")
    return label


async def _touched_line_ids(db: AsyncSession, lines: Sequence[FeeInvoiceLine]) -> set[int]:
    touched = {
        line.id
        for line in lines
        if line.paid_amount > 0 or line.discount_amount > 0 or line.carried_forward_amount > 0
    }
    ids = [line.id for line in lines]
    if ids:
        fined = select(FeeInvoiceLine.parent_line_id).where(FeeInvoiceLine.parent_line_id.in_(ids))
        allocated = select(FeePaymentAllocation.invoice_line_id).where(
            FeePaymentAllocation.invoice_line_id.in_(ids)
        )
        touched |= {i for i in (await db.execute(fined)).scalars() if i is not None}
        touched |= set((await db.execute(allocated)).scalars())
    return touched


async def external_line_states(
    db: AsyncSession, line_ids: Iterable[int]
) -> dict[int, ExternalLineState]:
    """Fresh money state of lines previously returned by :func:`sync_external_lines`."""
    ids = sorted(set(line_ids))
    if not ids:
        return {}
    stmt = (
        select(FeeInvoiceLine, FeeInvoice.status)
        .join(FeeInvoice, FeeInvoice.id == FeeInvoiceLine.invoice_id)
        .where(FeeInvoiceLine.id.in_(ids))
        .execution_options(populate_existing=True)
    )
    rows = (await db.execute(stmt)).all()
    touched = await _touched_line_ids(db, [row[0] for row in rows])
    return {
        line.id: ExternalLineState(
            line_id=line.id,
            invoice_id=line.invoice_id,
            invoice_active=status is InvoiceStatus.ACTIVE,
            description=line.description,
            amount=line.amount,
            discount_amount=line.discount_amount,
            paid_amount=line.paid_amount,
            carried_forward_amount=line.carried_forward_amount,
            balance=line.balance,
            due_date=line.due_date,
            fine_rule=dict(line.fine_rule),
            locked=line.id in touched,
        )
        for line, status in rows
    }


async def _external_setup(
    db: AsyncSession, actor: CurrentUser | None, source: str
) -> tuple[FeeGroup, FeeType]:
    """The source's fee group and fee type (code = source), created on first use."""
    label = _external_label(source)
    await db.execute(select(func.pg_advisory_xact_lock(func.hashtext(f"fees.external:{source}"))))
    group = await db.scalar(
        select(FeeGroup).where(
            func.lower(FeeGroup.name) == label.lower(), FeeGroup.deleted_at.is_(None)
        )
    )
    fee_type = await db.scalar(
        select(FeeType).where(func.lower(FeeType.code) == source, FeeType.deleted_at.is_(None))
    )
    note = f"Created automatically for {source} billing."
    if group is None:
        group = FeeGroup(name=label, description=note, is_active=True)
        db.add(group)
        await db.flush()
        await audit.record(db, actor, "create", "fee_group", group.id, {"name": label})
    if fee_type is None:
        fee_type = FeeType(name=label, code=source, description=note, is_active=True)
        db.add(fee_type)
        await db.flush()
        await audit.record(db, actor, "create", "fee_type", fee_type.id, {"code": source})
    return group, fee_type


def _checked_rule(raw: Mapping[str, Any]) -> dict[str, Any]:
    try:
        return calc.dump_rule(calc.parse_rule(raw))
    except ValidationError as exc:
        raise ValidationFailed("Invalid fine rule", code="invalid_fine_rule") from exc


async def sync_external_lines(
    db: AsyncSession,
    actor: CurrentUser | None,
    *,
    enrollment_id: int,
    source: str,
    lines: Sequence[ExternalLine] = (),
    remove_line_ids: Sequence[int] = (),
) -> list[int]:
    """Create / update lines on the enrollment's ``source`` invoice and delete unpaid lines.

    Returns the line id for each item of ``lines`` (same order). The lines are locked
    ``FOR UPDATE``; a line that is no longer untouched raises Conflict ``line_locked`` (nothing
    is written then). Removing the last line cancels the empty invoice. Audited; the caller
    commits.
    """
    _external_label(source)
    enrollment = await db.get(Enrollment, enrollment_id)
    if enrollment is None:
        raise NotFound("Enrollment not found")
    await db.execute(
        select(func.pg_advisory_xact_lock(func.hashtext(f"fees.external:{source}:{enrollment_id}")))
    )
    known_ids = sorted({x.line_id for x in lines if x.line_id} | set(remove_line_ids))
    locked = {line.id: line for line in await repo.lock_lines_by_id(db, known_ids)}
    invoices = {
        inv.id: inv
        for inv in (
            await db.execute(
                select(FeeInvoice)
                .where(FeeInvoice.id.in_({line.invoice_id for line in locked.values()}))
                .execution_options(populate_existing=True)
            )
        ).scalars()
    }
    foreign = [
        line_id
        for line_id in known_ids
        if line_id not in locked
        or locked[line_id].kind is not LineKind.FEE
        or invoices[locked[line_id].invoice_id].enrollment_id != enrollment_id
        or invoices[locked[line_id].invoice_id].fee_structure_id is not None
    ]
    if foreign:
        raise ValidationFailed(
            "Lines do not belong to this enrollment's external invoice",
            code="unknown_lines",
            details={"line_ids": foreign},
        )
    touched = await _touched_line_ids(db, list(locked.values()))

    def active(line: FeeInvoiceLine) -> bool:
        return invoices[line.invoice_id].status is InvoiceStatus.ACTIVE

    blocked: list[int] = []
    for item in lines:
        line = locked.get(item.line_id) if item.line_id else None
        if line is None or not active(line) or line.id not in touched:
            continue
        same = (
            line.amount == item.amount
            and line.due_date == item.due_date
            and line.fine_rule == _checked_rule(item.fine_rule)
            and line.description == item.description[:200]
        )
        if not same:
            blocked.append(line.id)
    blocked += [i for i in remove_line_ids if active(locked[i]) and i in touched]
    if blocked:
        raise Conflict(
            "Some fee lines already have payments, discounts or fines and cannot be changed",
            code="line_locked",
            details={"line_ids": sorted(set(blocked))},
        )

    target: FeeInvoice | None = next(
        (invoices[line.invoice_id] for line in locked.values() if active(line)), None
    )
    fee_type: FeeType | None = None

    async def target_invoice() -> FeeInvoice:
        nonlocal target, fee_type
        group, fee_type = await _external_setup(db, actor, source)
        if target is None:
            target = await db.scalar(
                select(FeeInvoice).where(
                    FeeInvoice.enrollment_id == enrollment_id,
                    FeeInvoice.fee_structure_id.is_(None),
                    FeeInvoice.kind == InvoiceKind.REGULAR,
                    FeeInvoice.fee_group_id == group.id,
                    FeeInvoice.status == InvoiceStatus.ACTIVE,
                )
            )
        if target is None:
            target = FeeInvoice(
                student_id=enrollment.student_id,
                enrollment_id=enrollment.id,
                academic_year_id=enrollment.academic_year_id,
                kind=InvoiceKind.REGULAR,
                fee_group_id=group.id,
                title=group.name,
                created_by_id=actor.id if actor else None,
            )
            db.add(target)
            await db.flush()
        return target

    result: list[int] = []
    created: list[int] = []
    updated: list[int] = []
    for item in lines:
        rule = _checked_rule(item.fine_rule)
        line = locked.get(item.line_id) if item.line_id else None
        if line is not None and active(line):
            if line.id not in touched:
                changed = (
                    line.amount != item.amount
                    or line.due_date != item.due_date
                    or line.fine_rule != rule
                    or line.description != item.description[:200]
                )
                line.amount = item.amount
                line.due_date = item.due_date
                line.fine_rule = rule
                line.description = item.description[:200]
                if changed:
                    updated.append(line.id)
            result.append(line.id)
            continue
        invoice = await target_invoice()
        assert fee_type is not None  # noqa: S101 - set by target_invoice()
        new_line = FeeInvoiceLine(
            invoice_id=invoice.id,
            kind=LineKind.FEE,
            fee_type_id=fee_type.id,
            description=item.description[:200],
            amount=item.amount,
            due_date=item.due_date,
            fine_rule=rule,
        )
        db.add(new_line)
        await db.flush()
        created.append(new_line.id)
        result.append(new_line.id)

    removed: list[int] = []
    emptied: set[int] = set()
    for line_id in remove_line_ids:
        line = locked[line_id]
        if not active(line):
            continue
        await db.execute(delete(FeeReminderLog).where(FeeReminderLog.invoice_line_id == line_id))
        try:
            async with db.begin_nested():
                await db.delete(line)
                await db.flush()
        except IntegrityError as exc:  # referenced elsewhere (e.g. a pending online checkout)
            raise Conflict(
                "A fee line is in use and cannot be removed",
                code="line_locked",
                details={"line_ids": [line_id]},
            ) from exc
        removed.append(line_id)
        emptied.add(line.invoice_id)
    for invoice_id in emptied:
        remaining = await db.scalar(
            select(func.count())
            .select_from(FeeInvoiceLine)
            .where(FeeInvoiceLine.invoice_id == invoice_id)
        )
        if not remaining:
            invoice = invoices[invoice_id]
            invoice.status = InvoiceStatus.CANCELLED
            invoice.cancelled_at = utcnow()
    await db.flush()
    if created or updated or removed:
        await audit.record(
            db,
            actor,
            "external_sync",
            "fee_invoice",
            target.id if target else None,
            {
                "source": source,
                "enrollment_id": enrollment_id,
                "created": created,
                "updated": updated,
                "removed": removed,
                "total": str(sum((x.amount for x in lines), ZERO)),
            },
        )
    return result
