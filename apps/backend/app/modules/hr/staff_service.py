"""Staff directory: departments, designations, staff CRUD, status, login accounts, documents,
timeline, CSV import and ID-card data.

Rules (fixing legacy HR bugs, see docs/40 §12):
- departments/designations are soft deleted and refused while staff reference them (B3);
- staff are soft deleted, only once disabled, never your own record, and a staff member whose
  login is a super admin can only be edited/disabled/deleted by a super admin;
- login accounts are created through ``users.service`` (password policy, uniqueness, no role
  escalation, super admin role only by a super admin);
- another staff member's full profile needs ``staff_profile_other:view`` (B10).
"""

from __future__ import annotations

import csv
import io
import re
from datetime import date
from decimal import Decimal, InvalidOperation
from typing import Any

from fastapi import UploadFile
from pydantic import TypeAdapter, ValidationError
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import audit
from app.core.db import utcnow
from app.core.deps import CurrentUser, get_school_settings_row
from app.core.errors import Conflict, NotFound, PermissionDenied, ValidationFailed
from app.core.pagination import Page, PageParams, apply_sort, paginate
from app.core.storage import FileKind, Storage, read_upload
from app.modules.core_staff.models import ContractType, Department, Designation, Gender, Staff
from app.modules.core_staff.schemas import DepartmentRead, DesignationRead
from app.modules.custom_fields import hooks as custom_field_hooks
from app.modules.files import service as files_service
from app.modules.files.models import StoredFile
from app.modules.hr import repository as repo
from app.modules.hr.common import (
    accounts_for,
    ensure_profile_access,
    get_hr_settings,
    get_staff_or_404,
    own_staff_id,
    role_ref,
)
from app.modules.hr.models import (
    StaffDocument,
    StaffStatusAction,
    StaffStatusChange,
    StaffTimelineEntry,
)
from app.modules.hr.schemas import (
    DisabledStaffItem,
    ImportRowError,
    MasterCreate,
    MasterRead,
    MasterUpdate,
    SignedUrl,
    StaffAccountCreate,
    StaffAccountInfo,
    StaffAccountUpdate,
    StaffCreate,
    StaffDisable,
    StaffDocumentRead,
    StaffEnable,
    StaffIdCard,
    StaffImportReport,
    StaffListItem,
    StaffRead,
    StaffStatusChangeRead,
    StaffUpdate,
    TimelineCreate,
    TimelineRead,
    TimelineUpdate,
)
from app.modules.users import service as users_service
from app.modules.users.models import User, UserType
from app.modules.users.schemas import UserUpdate

MasterModel = type[Department] | type[Designation]
MASTER_SORTABLE = {"name": "name", "created_at": "created_at", "id": "id"}
STAFF_SORTABLE = {
    "employee_id": Staff.employee_id,
    "first_name": Staff.first_name,
    "full_name": Staff.first_name,
    "date_of_joining": Staff.date_of_joining,
    "created_at": Staff.created_at,
    "id": Staff.id,
}
STAFF_AUDITED = (
    "employee_id", "first_name", "last_name", "email", "phone", "department_id",
    "designation_id", "basic_salary", "contract_type", "date_of_joining", "date_of_leaving",
    "bank_account_no", "is_active",
)  # fmt: skip

# --- Departments / designations ---------------------------------------------------------------


def _entity(model: MasterModel) -> str:
    return "department" if model is Department else "designation"


def _staff_column(model: MasterModel) -> Any:
    return Staff.department_id if model is Department else Staff.designation_id


async def _master_or_404(db: AsyncSession, model: MasterModel, item_id: int) -> Any:
    obj = await db.get(model, item_id)
    if obj is None or obj.deleted_at is not None:
        raise NotFound(f"{_entity(model).capitalize()} not found")
    return obj


async def list_masters(
    db: AsyncSession, model: MasterModel, params: PageParams, is_active: bool | None
) -> Page[MasterRead]:
    stmt = repo.master_list_stmt(model, params.search)
    if is_active is not None:
        stmt = stmt.where(model.is_active.is_(is_active))
    sortable = {k: getattr(model, v) for k, v in MASTER_SORTABLE.items()}
    stmt = apply_sort(stmt, params.sort, sortable, [model.name, model.id])
    rows, total = await paginate(db, stmt, params)
    counts = await repo.staff_counts(db, _staff_column(model), [r.id for r in rows])
    items = [
        MasterRead(id=r.id, name=r.name, is_active=r.is_active, staff_count=counts.get(r.id, 0))
        for r in rows
    ]
    return Page[MasterRead](items=items, total=total, page=params.page, size=params.size)


async def _ensure_master_name(
    db: AsyncSession, model: MasterModel, name: str, exclude_id: int | None
) -> None:
    existing = await repo.master_by_name(db, model, name)
    if existing is not None and existing.id != exclude_id:
        raise Conflict(
            f"A {_entity(model)} with this name already exists", details={"field": "name"}
        )


async def create_master(
    db: AsyncSession, actor: CurrentUser, model: MasterModel, data: MasterCreate
) -> MasterRead:
    await _ensure_master_name(db, model, data.name, None)
    obj = model(name=data.name, is_active=data.is_active)
    db.add(obj)
    await db.flush()
    await audit.record(db, actor, "create", _entity(model), obj.id, data.model_dump())
    await db.commit()
    return MasterRead(id=obj.id, name=obj.name, is_active=obj.is_active)


async def update_master(
    db: AsyncSession, actor: CurrentUser, model: MasterModel, item_id: int, data: MasterUpdate
) -> MasterRead:
    obj = await _master_or_404(db, model, item_id)
    changes = data.model_dump(exclude_unset=True, exclude_none=True)
    if "name" in changes:
        await _ensure_master_name(db, model, changes["name"], obj.id)
    before = audit.snapshot(obj, changes)
    for key, value in changes.items():
        setattr(obj, key, value)
    await audit.record(
        db,
        actor,
        "update",
        _entity(model),
        obj.id,
        audit.diff(before, audit.snapshot(obj, changes)),
    )
    await db.commit()
    counts = await repo.staff_counts(db, _staff_column(model), [obj.id])
    return MasterRead(
        id=obj.id, name=obj.name, is_active=obj.is_active, staff_count=counts.get(obj.id, 0)
    )


async def delete_master(
    db: AsyncSession, actor: CurrentUser, model: MasterModel, item_id: int
) -> None:
    obj = await _master_or_404(db, model, item_id)
    counts = await repo.staff_counts(db, _staff_column(model), [obj.id])
    if counts.get(obj.id):
        raise Conflict(
            f"This {_entity(model)} is assigned to {counts[obj.id]} staff member(s); "
            "reassign them first",
            code="in_use",
            details={"staff_count": counts[obj.id]},
        )
    obj.soft_delete()
    await audit.record(db, actor, "delete", _entity(model), obj.id, {"name": obj.name})
    await db.commit()


# --- Staff read helpers -----------------------------------------------------------------------


def _list_item(staff: Staff, account: User | None) -> dict[str, Any]:
    return {
        "id": staff.id,
        "employee_id": staff.employee_id,
        "first_name": staff.first_name,
        "last_name": staff.last_name,
        "full_name": staff.full_name,
        "email": staff.email,
        "phone": staff.phone,
        "gender": staff.gender,
        "department": DepartmentRead.model_validate(staff.department) if staff.department else None,
        "designation": DesignationRead.model_validate(staff.designation)
        if staff.designation
        else None,
        "date_of_joining": staff.date_of_joining,
        "contract_type": staff.contract_type,
        "photo_file_id": staff.photo_file_id,
        "is_active": staff.is_active,
        "role": role_ref(account),
        "user_id": account.id if account else None,
    }


async def read_staff(db: AsyncSession, staff: Staff) -> StaffRead:
    await db.refresh(staff, attribute_names=["department", "designation"])
    accounts = await accounts_for(db, [staff.id])
    account = accounts.get(staff.id)
    changes = await repo.last_status_changes(db, [staff.id])
    change = changes.get(staff.id)
    data = _list_item(staff, account)
    fields = (
        "father_name", "mother_name", "date_of_birth", "marital_status", "emergency_phone",
        "current_address", "permanent_address", "department_id", "designation_id",
        "qualification", "work_experience", "date_of_leaving", "work_shift", "work_location",
        "basic_salary", "epf_no", "bank_account_name", "bank_account_no", "bank_name",
        "bank_branch", "bank_ifsc", "note", "created_at", "updated_at",
    )  # fmt: skip
    for name in fields:
        data[name] = getattr(staff, name)
    data["social_links"] = staff.social_links or {}
    data["custom_fields"] = staff.custom_fields or {}
    data["account"] = (
        StaffAccountInfo(
            user_id=account.id,
            username=account.username,
            email=account.email,
            is_active=account.is_active,
            role=role_ref(account),
            last_login_at=account.last_login_at,
        )
        if account
        else None
    )
    data["last_status_change"] = StaffStatusChangeRead.model_validate(change) if change else None
    return StaffRead(**data)


async def list_staff(
    db: AsyncSession,
    params: PageParams,
    *,
    is_active: bool | None = True,
    department_id: int | None = None,
    designation_id: int | None = None,
    role_id: int | None = None,
    contract_type: ContractType | None = None,
) -> Page[StaffListItem]:
    stmt = repo.staff_list_stmt(
        search=params.search,
        is_active=is_active,
        department_id=department_id,
        designation_id=designation_id,
        role_id=role_id,
        contract_type=contract_type.value if contract_type else None,
    )
    stmt = apply_sort(stmt, params.sort, STAFF_SORTABLE, [Staff.first_name, Staff.id])
    rows, total = await paginate(db, stmt, params)
    accounts = await accounts_for(db, [s.id for s in rows])
    items = [StaffListItem(**_list_item(s, accounts.get(s.id))) for s in rows]
    return Page[StaffListItem](items=items, total=total, page=params.page, size=params.size)


async def list_disabled_staff(
    db: AsyncSession, params: PageParams, department_id: int | None
) -> Page[DisabledStaffItem]:
    stmt = repo.staff_list_stmt(search=params.search, is_active=False, department_id=department_id)
    stmt = apply_sort(stmt, params.sort, STAFF_SORTABLE, [Staff.first_name, Staff.id])
    rows, total = await paginate(db, stmt, params)
    accounts = await accounts_for(db, [s.id for s in rows])
    changes = await repo.last_status_changes(db, [s.id for s in rows])
    items = []
    for s in rows:
        change = changes.get(s.id)
        disabled = change if change and change.action is StaffStatusAction.DISABLED else None
        items.append(
            DisabledStaffItem(
                **_list_item(s, accounts.get(s.id)),
                disabled_on=disabled.effective_date if disabled else None,
                disable_reason=disabled.reason if disabled else None,
            )
        )
    return Page[DisabledStaffItem](items=items, total=total, page=params.page, size=params.size)


async def get_staff_profile(db: AsyncSession, actor: CurrentUser, staff_id: int) -> StaffRead:
    staff = await get_staff_or_404(db, staff_id)
    ensure_profile_access(actor, staff.id)
    return await read_staff(db, staff)


async def get_my_profile(db: AsyncSession, actor: CurrentUser) -> StaffRead:
    staff_id = own_staff_id(actor)
    if staff_id is None:
        raise NotFound("Your account is not linked to a staff record")
    return await read_staff(db, await get_staff_or_404(db, staff_id))


# --- Staff mutations --------------------------------------------------------------------------


async def _ensure_superadmin_rule(db: AsyncSession, actor: CurrentUser, staff: Staff) -> None:
    """Only a super admin may modify a staff record whose login is a super admin."""
    account = (await accounts_for(db, [staff.id])).get(staff.id)
    if account is not None and account.is_superadmin and not actor.is_superadmin:
        raise PermissionDenied("Only a super admin can modify a super admin's staff record")


async def _validate_refs(
    db: AsyncSession, department_id: int | None, designation_id: int | None
) -> None:
    if department_id is not None:
        dep = await db.get(Department, department_id)
        if dep is None or dep.deleted_at is not None:
            raise ValidationFailed(
                "Department not found", details={"department_id": "Department not found"}
            )
    if designation_id is not None:
        des = await db.get(Designation, designation_id)
        if des is None or des.deleted_at is not None:
            raise ValidationFailed(
                "Designation not found", details={"designation_id": "Designation not found"}
            )


async def _next_employee_id(db: AsyncSession, prefix: str) -> str:
    existing = await repo.employee_ids_with_prefix(db, prefix)
    numbers = [
        int(m.group(1)) for e in existing if (m := re.fullmatch(re.escape(prefix) + r"(\d+)", e))
    ]
    candidate = (max(numbers) if numbers else 0) + 1
    while True:
        value = f"{prefix}{candidate:04d}"
        if not await repo.employee_id_taken(db, value):
            return value
        candidate += 1


async def _check_unique_fields(
    db: AsyncSession, employee_id: str | None, email: str | None, exclude_id: int | None
) -> None:
    if employee_id and await repo.employee_id_taken(db, employee_id, exclude_id):
        raise Conflict(
            "This staff ID is already used",
            details={"employee_id": "This staff ID is already used"},
        )
    if email and await repo.staff_email_taken(db, email, exclude_id):
        raise Conflict(
            "This email is already used by another staff member",
            details={"email": "This email is already used by another staff member"},
        )


def _normalise(changes: dict[str, Any]) -> dict[str, Any]:
    if changes.get("email") is not None:
        changes["email"] = str(changes["email"]).lower()
    return changes


async def create_staff(db: AsyncSession, actor: CurrentUser, data: StaffCreate) -> StaffRead:
    values = _normalise(data.model_dump(exclude_none=True))
    await custom_field_hooks.check_create(db, "staff", values)
    values["custom_fields"] = await custom_field_hooks.clean_values(
        db, "staff", values.get("custom_fields")
    )
    await _validate_refs(db, values.get("department_id"), values.get("designation_id"))
    if not values.get("employee_id"):
        values["employee_id"] = await _next_employee_id(
            db, (await get_hr_settings(db)).employee_id_prefix
        )
    await _check_unique_fields(db, values["employee_id"], values.get("email"), None)
    values.setdefault("social_links", {})
    values.setdefault("custom_fields", {})
    staff = Staff(**values)
    db.add(staff)
    await db.flush()
    await audit.record(db, actor, "create", "staff", staff.id, audit.snapshot(staff, STAFF_AUDITED))
    await db.commit()
    return await read_staff(db, staff)


async def update_staff(
    db: AsyncSession, actor: CurrentUser, staff_id: int, data: StaffUpdate
) -> StaffRead:
    staff = await get_staff_or_404(db, staff_id)
    await _ensure_superadmin_rule(db, actor, staff)
    changes = _normalise(data.model_dump(exclude_unset=True))
    for required in ("employee_id", "first_name"):
        if required in changes and changes[required] is None:
            raise ValidationFailed(f"{required} cannot be empty", details={required: "required"})
    if changes.get("basic_salary", 0) is None:
        changes["basic_salary"] = Decimal("0")
    if "social_links" in changes and changes["social_links"] is None:
        changes["social_links"] = {}
    if "custom_fields" in changes and changes["custom_fields"] is None:
        changes["custom_fields"] = {}
    if "custom_fields" in changes:
        changes["custom_fields"] = await custom_field_hooks.clean_values(
            db, "staff", changes["custom_fields"], existing=staff.custom_fields
        )
    await custom_field_hooks.check_update(db, "staff", changes)
    await _validate_refs(db, changes.get("department_id"), changes.get("designation_id"))
    await _check_unique_fields(db, changes.get("employee_id"), changes.get("email"), staff.id)
    joining = changes.get("date_of_joining", staff.date_of_joining)
    leaving = changes.get("date_of_leaving", staff.date_of_leaving)
    if joining and leaving and leaving < joining:
        raise ValidationFailed(
            "date_of_leaving must be on or after date_of_joining",
            details={"date_of_leaving": "invalid"},
        )
    before = audit.snapshot(staff, STAFF_AUDITED)
    for key, value in changes.items():
        setattr(staff, key, value)
    await db.flush()
    await audit.record(
        db,
        actor,
        "update",
        "staff",
        staff.id,
        audit.diff(before, audit.snapshot(staff, STAFF_AUDITED)),
    )
    await db.commit()
    return await read_staff(db, staff)


async def disable_staff(
    db: AsyncSession, actor: CurrentUser, staff_id: int, data: StaffDisable
) -> StaffRead:
    staff = await get_staff_or_404(db, staff_id)
    if own_staff_id(actor) == staff.id:
        raise Conflict("You cannot disable your own staff record")
    await _ensure_superadmin_rule(db, actor, staff)
    if not staff.is_active:
        raise Conflict("This staff member is already disabled", code="already_disabled")
    staff.is_active = False
    db.add(
        StaffStatusChange(
            staff_id=staff.id,
            action=StaffStatusAction.DISABLED,
            effective_date=data.effective_date,
            reason=data.reason,
            actor_user_id=actor.id,
        )
    )
    await audit.record(
        db,
        actor,
        "disable",
        "staff",
        staff.id,
        {"reason": data.reason, "effective_date": data.effective_date},
    )
    await db.flush()
    account = (await accounts_for(db, [staff.id])).get(staff.id)
    if account is not None and account.is_active:
        # Disabled staff cannot log in: deactivate through the users service (revokes sessions,
        # protects the last super admin); it commits the whole transaction.
        await users_service.update_user(db, actor, account.id, UserUpdate(is_active=False))
    else:
        await db.commit()
    return await read_staff(db, staff)


async def enable_staff(
    db: AsyncSession, actor: CurrentUser, staff_id: int, data: StaffEnable
) -> StaffRead:
    staff = await get_staff_or_404(db, staff_id)
    await _ensure_superadmin_rule(db, actor, staff)
    if staff.is_active:
        raise Conflict("This staff member is already active", code="already_active")
    staff.is_active = True
    effective = data.effective_date or utcnow().date()
    db.add(
        StaffStatusChange(
            staff_id=staff.id,
            action=StaffStatusAction.ENABLED,
            effective_date=effective,
            reason=data.reason,
            actor_user_id=actor.id,
        )
    )
    await audit.record(
        db, actor, "enable", "staff", staff.id, {"reason": data.reason, "effective_date": effective}
    )
    await db.commit()
    # The login account stays inactive: re-enable it explicitly (user_account:edit).
    return await read_staff(db, staff)


async def delete_staff(db: AsyncSession, actor: CurrentUser, staff_id: int) -> None:
    staff = await get_staff_or_404(db, staff_id)
    if own_staff_id(actor) == staff.id:
        raise Conflict("You cannot delete your own staff record")
    await _ensure_superadmin_rule(db, actor, staff)
    if staff.is_active:
        raise Conflict("Disable the staff member before deleting the record", code="staff_active")
    account = (await accounts_for(db, [staff.id])).get(staff.id)
    if account is not None:
        raise Conflict(
            "This staff member still has a login account; delete it first (Users)",
            code="has_account",
            details={"user_id": account.id},
        )
    staff.soft_delete()
    await audit.record(
        db,
        actor,
        "delete",
        "staff",
        staff.id,
        {"employee_id": staff.employee_id, "name": staff.full_name},
    )
    await db.commit()


# --- Login account ----------------------------------------------------------------------------


async def create_account(
    db: AsyncSession, actor: CurrentUser, staff_id: int, data: StaffAccountCreate
) -> StaffRead:
    staff = await get_staff_or_404(db, staff_id)
    if not staff.is_active:
        raise Conflict("Enable the staff member before creating a login", code="staff_disabled")
    email = str(data.email) if data.email else staff.email
    # users.service enforces: unique username/email, password policy, one account per staff
    # member, and role assignment without escalation (super admin role only by a super admin).
    user = await users_service.create_user(
        db,
        actor,
        username=data.username,
        password=data.password,
        user_type=UserType.STAFF,
        email=email,
        role_id=data.role_id,
        staff_id=staff.id,
        must_change_password=data.must_change_password,
    )
    await audit.record(
        db,
        actor,
        "create_account",
        "staff",
        staff.id,
        {"user_id": user.id, "role_id": data.role_id},
    )
    await db.commit()
    return await read_staff(db, staff)


async def update_account(
    db: AsyncSession, actor: CurrentUser, staff_id: int, data: StaffAccountUpdate
) -> StaffRead:
    staff = await get_staff_or_404(db, staff_id)
    account = (await accounts_for(db, [staff.id])).get(staff.id)
    if account is None:
        raise NotFound("This staff member has no login account")
    if data.is_active and not staff.is_active:
        raise Conflict("Enable the staff member before activating the login", code="staff_disabled")
    await users_service.update_user(
        db, actor, account.id, UserUpdate(**data.model_dump(exclude_none=True))
    )
    return await read_staff(db, staff)


# --- Photo / documents ------------------------------------------------------------------------


def _signed(file_id: int) -> SignedUrl:
    url, expires_at = files_service.signed_url(file_id)
    return SignedUrl(url=url, expires_at=expires_at)


async def upload_photo(
    db: AsyncSession, storage: Storage, actor: CurrentUser, staff_id: int, upload: UploadFile
) -> StaffRead:
    staff = await get_staff_or_404(db, staff_id)
    await _ensure_superadmin_rule(db, actor, staff)
    stored = await files_service.save_upload(
        db, storage, actor, upload, kind=FileKind.IMAGE, category="staff_photo"
    )
    old = staff.photo_file_id
    staff.photo_file_id = stored.id
    await audit.record(
        db,
        actor,
        "update_photo",
        "staff",
        staff.id,
        {"photo_file_id": {"from": old, "to": stored.id}},
    )
    await db.commit()
    return await read_staff(db, staff)


async def photo_url(db: AsyncSession, actor: CurrentUser, staff_id: int) -> SignedUrl:
    staff = await get_staff_or_404(db, staff_id)
    if staff.photo_file_id is None:
        raise NotFound("No photo")
    return _signed(staff.photo_file_id)


def _doc_read(doc: StaffDocument, file: StoredFile | None) -> StaffDocumentRead:
    return StaffDocumentRead(
        id=doc.id,
        staff_id=doc.staff_id,
        title=doc.title,
        file_id=doc.file_id,
        original_name=file.original_name if file else "",
        content_type=file.content_type if file else "",
        size_bytes=file.size_bytes if file else 0,
        created_at=doc.created_at,
    )


async def list_documents(
    db: AsyncSession, actor: CurrentUser, staff_id: int
) -> list[StaffDocumentRead]:
    await get_staff_or_404(db, staff_id)
    ensure_profile_access(actor, staff_id)
    stmt = (
        select(StaffDocument, StoredFile)
        .join(StoredFile, StoredFile.id == StaffDocument.file_id)
        .where(StaffDocument.staff_id == staff_id, StaffDocument.deleted_at.is_(None))
        .order_by(StaffDocument.id)
    )
    return [_doc_read(doc, file) for doc, file in (await db.execute(stmt)).all()]


async def add_document(
    db: AsyncSession,
    storage: Storage,
    actor: CurrentUser,
    staff_id: int,
    title: str,
    upload: UploadFile,
) -> StaffDocumentRead:
    staff = await get_staff_or_404(db, staff_id)
    await _ensure_superadmin_rule(db, actor, staff)
    title = title.strip()
    if not title or len(title) > 150:
        raise ValidationFailed(
            "Title is required (max 150 characters)", details={"title": "required"}
        )
    stored = await files_service.save_upload(
        db, storage, actor, upload, kind=FileKind.ANY, category="staff_document"
    )
    doc = StaffDocument(staff_id=staff.id, title=title, file_id=stored.id, uploaded_by_id=actor.id)
    db.add(doc)
    await db.flush()
    await audit.record(
        db, actor, "add_document", "staff", staff.id, {"document_id": doc.id, "title": title}
    )
    await db.commit()
    return _doc_read(doc, stored)


async def _document_or_404(db: AsyncSession, staff_id: int, doc_id: int) -> StaffDocument:
    doc = await db.get(StaffDocument, doc_id)
    if doc is None or doc.staff_id != staff_id or doc.deleted_at is not None:
        raise NotFound("Document not found")
    return doc


async def document_url(
    db: AsyncSession, actor: CurrentUser, staff_id: int, doc_id: int
) -> SignedUrl:
    ensure_profile_access(actor, staff_id)
    doc = await _document_or_404(db, staff_id, doc_id)
    return _signed(doc.file_id)


async def delete_document(db: AsyncSession, actor: CurrentUser, staff_id: int, doc_id: int) -> None:
    staff = await get_staff_or_404(db, staff_id)
    await _ensure_superadmin_rule(db, actor, staff)
    doc = await _document_or_404(db, staff_id, doc_id)
    doc.soft_delete()
    await audit.record(
        db, actor, "delete_document", "staff", staff_id, {"document_id": doc.id, "title": doc.title}
    )
    await db.commit()


# --- Timeline ---------------------------------------------------------------------------------


async def list_timeline(db: AsyncSession, actor: CurrentUser, staff_id: int) -> list[TimelineRead]:
    await get_staff_or_404(db, staff_id)
    stmt = select(StaffTimelineEntry).where(
        StaffTimelineEntry.staff_id == staff_id, StaffTimelineEntry.deleted_at.is_(None)
    )
    # Without staff_timeline:view you only see your own entries flagged visible to you.
    if not actor.has("staff_timeline", "view"):
        if own_staff_id(actor) != staff_id:
            raise PermissionDenied(details={"required": "staff_timeline:view"})
        stmt = stmt.where(StaffTimelineEntry.visible_to_staff.is_(True))
    stmt = stmt.order_by(StaffTimelineEntry.entry_date.desc(), StaffTimelineEntry.id.desc())
    return [TimelineRead.model_validate(e) for e in (await db.execute(stmt)).scalars()]


async def _timeline_or_404(db: AsyncSession, staff_id: int, entry_id: int) -> StaffTimelineEntry:
    entry = await db.get(StaffTimelineEntry, entry_id)
    if entry is None or entry.staff_id != staff_id or entry.deleted_at is not None:
        raise NotFound("Timeline entry not found")
    return entry


async def create_timeline(
    db: AsyncSession,
    storage: Storage,
    actor: CurrentUser,
    staff_id: int,
    data: TimelineCreate,
    upload: UploadFile | None,
) -> TimelineRead:
    await get_staff_or_404(db, staff_id)
    file_id = None
    if upload is not None and upload.filename:
        stored = await files_service.save_upload(
            db, storage, actor, upload, kind=FileKind.ANY, category="staff_timeline"
        )
        file_id = stored.id
    entry = StaffTimelineEntry(
        staff_id=staff_id, file_id=file_id, created_by_id=actor.id, **data.model_dump()
    )
    db.add(entry)
    await db.flush()
    await audit.record(
        db, actor, "create", "staff_timeline", entry.id, {"staff_id": staff_id, "title": data.title}
    )
    await db.commit()
    await db.refresh(entry)
    return TimelineRead.model_validate(entry)


async def update_timeline(
    db: AsyncSession, actor: CurrentUser, staff_id: int, entry_id: int, data: TimelineUpdate
) -> TimelineRead:
    entry = await _timeline_or_404(db, staff_id, entry_id)
    changes = data.model_dump(exclude_unset=True)
    for key in ("title", "entry_date", "visible_to_staff"):
        if key in changes and changes[key] is None:
            changes.pop(key)
    before = audit.snapshot(entry, changes)
    for key, value in changes.items():
        setattr(entry, key, value)
    await db.flush()
    await audit.record(
        db,
        actor,
        "update",
        "staff_timeline",
        entry.id,
        audit.diff(before, audit.snapshot(entry, changes)),
    )
    await db.commit()
    await db.refresh(entry)
    return TimelineRead.model_validate(entry)


async def delete_timeline(
    db: AsyncSession, actor: CurrentUser, staff_id: int, entry_id: int
) -> None:
    entry = await _timeline_or_404(db, staff_id, entry_id)
    entry.soft_delete()
    await audit.record(
        db,
        actor,
        "delete",
        "staff_timeline",
        entry.id,
        {"staff_id": staff_id, "title": entry.title},
    )
    await db.commit()


async def timeline_file_url(
    db: AsyncSession, actor: CurrentUser, staff_id: int, entry_id: int
) -> SignedUrl:
    entries = await list_timeline(db, actor, staff_id)  # applies the visibility rule
    entry = next((e for e in entries if e.id == entry_id), None)
    if entry is None or entry.file_id is None:
        raise NotFound("Attachment not found")
    return _signed(entry.file_id)


# --- CSV import -------------------------------------------------------------------------------

IMPORT_COLUMNS = (
    "employee_id", "first_name", "last_name", "email", "phone", "gender", "date_of_birth",
    "date_of_joining", "department", "designation", "contract_type", "basic_salary",
    "qualification", "work_experience", "father_name", "mother_name", "current_address",
    "permanent_address", "emergency_phone", "epf_no", "bank_account_name", "bank_account_no",
    "bank_name", "bank_branch", "bank_ifsc", "note",
)  # fmt: skip
REQUIRED_IMPORT = ("first_name",)
MAX_IMPORT_ROWS = 2000
_email_adapter: TypeAdapter[Any] = TypeAdapter(StaffCreate.model_fields["email"].annotation)


def import_template() -> str:
    out = io.StringIO()
    writer = csv.writer(out)
    writer.writerow(IMPORT_COLUMNS)
    writer.writerow(
        [
            "EMP9001",
            "Jane",
            "Doe",
            "jane.doe@example.com",
            "+15550100",
            "female",
            "1990-05-01",
            "2024-06-01",
            "Science",
            "Teacher",
            "permanent",
            "25000.00",
        ]
        + [""] * (len(IMPORT_COLUMNS) - 12)
    )
    return out.getvalue()


def _parse_date(value: str) -> date:
    return date.fromisoformat(value)


async def import_staff(
    db: AsyncSession, actor: CurrentUser, upload: UploadFile, *, dry_run: bool
) -> StaffImportReport:
    name = (upload.filename or "").lower()
    if not name.endswith(".csv"):
        raise ValidationFailed(
            "Upload a .csv file", code="file_rejected", details={"file": "Upload a .csv file"}
        )
    raw = await read_upload(upload, 2 * 1024 * 1024)
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise ValidationFailed("The file must be UTF-8 encoded", code="file_rejected") from exc
    reader = csv.DictReader(io.StringIO(text))
    headers = [h.strip().lower() for h in (reader.fieldnames or [])]
    missing = [c for c in REQUIRED_IMPORT if c not in headers]
    if missing:
        raise ValidationFailed(
            "Missing required columns", code="invalid_csv", details={"missing_columns": missing}
        )
    unknown = [h for h in headers if h and h not in IMPORT_COLUMNS]
    reader.fieldnames = headers

    departments = {
        d.name.lower(): d.id
        for d in (
            await db.execute(select(Department).where(Department.deleted_at.is_(None)))
        ).scalars()
    }
    designations = {
        d.name.lower(): d.id
        for d in (
            await db.execute(select(Designation).where(Designation.deleted_at.is_(None)))
        ).scalars()
    }
    errors: list[ImportRowError] = [
        ImportRowError(row=1, field=h, message="Unknown column (ignored)") for h in unknown
    ]
    fatal = 0
    parsed: list[dict[str, Any]] = []
    seen_ids: set[str] = set()
    seen_emails: set[str] = set()
    total = 0
    for index, row in enumerate(reader, start=2):
        total += 1
        if total > MAX_IMPORT_ROWS:
            raise ValidationFailed(f"At most {MAX_IMPORT_ROWS} rows per import", code="invalid_csv")
        values = {k: (v or "").strip() for k, v in row.items() if k in IMPORT_COLUMNS}
        if not any(values.values()):
            total -= 1
            continue
        row_errors: list[ImportRowError] = []

        def err(
            field: str | None,
            message: str,
            _row: int = index,
            _errs: list[ImportRowError] = row_errors,
        ) -> None:
            _errs.append(ImportRowError(row=_row, field=field, message=message))

        record: dict[str, Any] = {}
        for key in IMPORT_COLUMNS:
            value = values.get(key, "")
            if not value:
                continue
            if key in ("date_of_birth", "date_of_joining"):
                try:
                    record[key] = _parse_date(value)
                except ValueError:
                    err(key, "Use the YYYY-MM-DD date format")
            elif key == "gender":
                try:
                    record[key] = Gender(value.lower())
                except ValueError:
                    err(key, "Use male, female or other")
            elif key == "contract_type":
                try:
                    record[key] = ContractType(value.lower())
                except ValueError:
                    err(key, "Unknown contract type")
            elif key == "basic_salary":
                try:
                    amount = Decimal(value)
                    if amount < 0 or amount.as_tuple().exponent < -2:  # type: ignore[operator]
                        raise InvalidOperation
                    record[key] = amount
                except InvalidOperation:
                    err(key, "Enter a non-negative amount with at most 2 decimals")
            elif key == "department":
                if value.lower() in departments:
                    record["department_id"] = departments[value.lower()]
                else:
                    err(key, f"Unknown department '{value}'")
            elif key == "designation":
                if value.lower() in designations:
                    record["designation_id"] = designations[value.lower()]
                else:
                    err(key, f"Unknown designation '{value}'")
            elif key == "email":
                try:
                    record[key] = str(_email_adapter.validate_python(value)).lower()
                except ValidationError:
                    err(key, "Invalid email address")
            else:
                record[key] = value
        for key in REQUIRED_IMPORT:
            if not values.get(key):
                err(key, "Required")
        try:
            StaffCreate.model_validate(
                {k: v for k, v in record.items() if k in StaffCreate.model_fields}
            )
        except ValidationError as exc:
            for e in exc.errors():
                err(".".join(str(p) for p in e["loc"]) or None, e["msg"])
        emp = record.get("employee_id")
        if emp:
            if emp.lower() in seen_ids:
                err("employee_id", "Duplicate staff ID in the file")
            elif await repo.employee_id_taken(db, emp):
                err("employee_id", "This staff ID already exists")
            seen_ids.add(emp.lower())
        email = record.get("email")
        if email:
            if email in seen_emails:
                err("email", "Duplicate email in the file")
            elif await repo.staff_email_taken(db, email):
                err("email", "This email is already used by another staff member")
            seen_emails.add(email)
        if row_errors:
            fatal += 1
            errors.extend(row_errors)
        else:
            parsed.append(record)

    report = StaffImportReport(
        dry_run=dry_run, total_rows=total, valid_rows=len(parsed), created=0, errors=errors
    )
    if dry_run or fatal or not parsed:
        return report
    prefix = (await get_hr_settings(db)).employee_id_prefix
    created: list[Staff] = []
    for record in parsed:
        if not record.get("employee_id"):
            record["employee_id"] = await _next_employee_id(db, prefix)
        staff = Staff(social_links={}, custom_fields={}, **record)
        db.add(staff)
        await db.flush()
        created.append(staff)
    await audit.record(
        db,
        actor,
        "import",
        "staff",
        None,
        {"created": len(created), "ids": [s.id for s in created]},
    )
    await db.commit()
    report.created = len(created)
    report.created_ids = [s.id for s in created]
    return report


# --- ID card ----------------------------------------------------------------------------------


async def id_card(db: AsyncSession, staff_id: int) -> StaffIdCard:
    staff = await get_staff_or_404(db, staff_id)
    await db.refresh(staff, attribute_names=["department", "designation"])
    school = await get_school_settings_row(db)
    return StaffIdCard(
        staff_id=staff.id,
        employee_id=staff.employee_id,
        full_name=staff.full_name,
        designation=staff.designation.name if staff.designation else None,
        department=staff.department.name if staff.department else None,
        phone=staff.phone,
        email=staff.email,
        date_of_joining=staff.date_of_joining,
        photo_url=_signed(staff.photo_file_id).url if staff.photo_file_id else None,
        school_name=school.name if school else "",
        school_address=school.address if school else None,
        school_phone=school.phone if school else None,
        school_logo_url=_signed(school.logo_file_id).url
        if school and school.logo_file_id
        else None,
    )
