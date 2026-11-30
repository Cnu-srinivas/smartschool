"""Fees HTTP API. Thin: parse -> permission -> service -> schema."""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, File, Form, Query, UploadFile, status
from fastapi.responses import HTMLResponse, Response

from app.core import audit
from app.core.deps import (
    AcademicYearDep,
    CurrentUser,
    DbSession,
    require_any_permission,
    require_permission,
    require_portal_user,
)
from app.core.errors import NotFound
from app.core.pagination import Page, PageParams, page_params
from app.core.storage import Storage, get_storage
from app.modules.fees import billing, collection, portal, reminders, service
from app.modules.fees.models import (
    InvoiceStatus,
    OfflineStatus,
    PaymentMethod,
    PaymentSource,
    PaymentStatus,
)
from app.modules.fees.schemas import (
    ApplyDiscount,
    ApproveOffline,
    AssignmentPreview,
    AssignmentRequest,
    AssignmentResult,
    CarryForwardPreview,
    CarryForwardRequest,
    CarryForwardResult,
    CollectPayment,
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
    InvoiceRead,
    InvoiceSummary,
    OfflineSubmissionRead,
    PaymentRead,
    PostFines,
    RejectOffline,
    ReminderRuleRead,
    ReminderRulesUpdate,
    ReminderRunResult,
    ResyncResult,
    ReversePayment,
    StudentFeeAccount,
    StudentFeeSearchRow,
)
from app.modules.files import service as file_service
from app.modules.files.schemas import SignedUrlRead
from app.workers.queue import JobQueue, get_queue

router = APIRouter()
Params = Annotated[PageParams, Depends(page_params)]
StorageDep = Annotated[Storage, Depends(get_storage)]
QueueDep = Annotated[JobQueue, Depends(get_queue)]
_PDF: dict[int | str, dict[str, Any]] = {200: {"content": {"application/pdf": {}, "text/html": {}}}}


def perm(resource: str, action: str) -> Any:
    return Annotated[CurrentUser, Depends(require_permission(resource, action))]


def any_perm(*keys: str) -> Any:
    return Annotated[CurrentUser, Depends(require_any_permission(*keys))]


# Access rules (one alias per permission combination).
Any_fees_type_fees_master_fees_discount = any_perm(
    "fees_type:view", "fees_master:view", "fees_discount:view"
)
P_fees_type_add = perm("fees_type", "add")
P_fees_type_view = perm("fees_type", "view")
P_fees_type_edit = perm("fees_type", "edit")
P_fees_type_delete = perm("fees_type", "delete")
Any_fees_group_fees_master = any_perm("fees_group:view", "fees_master:view")
P_fees_group_add = perm("fees_group", "add")
P_fees_group_view = perm("fees_group", "view")
P_fees_group_edit = perm("fees_group", "edit")
P_fees_group_delete = perm("fees_group", "delete")
Any_fees_master_fees_group_assign = any_perm("fees_master:view", "fees_group_assign:view")
P_fees_master_add = perm("fees_master", "add")
P_fees_master_edit = perm("fees_master", "edit")
P_fees_master_delete = perm("fees_master", "delete")
P_fees_group_assign_edit = perm("fees_group_assign", "edit")
Any_fees_discount_fees_discount_assign_fees_group_assign = any_perm(
    "fees_discount:view", "fees_discount_assign:view", "fees_group_assign:view"
)
P_fees_discount_add = perm("fees_discount", "add")
P_fees_discount_view = perm("fees_discount", "view")
P_fees_discount_edit = perm("fees_discount", "edit")
P_fees_discount_delete = perm("fees_discount", "delete")
P_fees_group_assign_view = perm("fees_group_assign", "view")
P_fees_discount_assign_edit = perm("fees_discount_assign", "edit")
P_collect_fees_add = perm("collect_fees", "add")
P_collect_fees_view = perm("collect_fees", "view")
P_collect_fees_delete = perm("collect_fees", "delete")
P_fees_carry_forward_view = perm("fees_carry_forward", "view")
P_fees_carry_forward_edit = perm("fees_carry_forward", "edit")
P_fees_reminder_view = perm("fees_reminder", "view")
P_fees_reminder_edit = perm("fees_reminder", "edit")
P_offline_bank_payment_view = perm("offline_bank_payment", "view")
P_offline_bank_payment_edit = perm("offline_bank_payment", "edit")


# --- Fee types ---------------------------------------------------------------------------------

types = APIRouter(prefix="/fee-types", tags=["fees"])


@types.get("", response_model=Page[FeeTypeRead], summary="List fee types")
async def list_types(
    db: DbSession,
    _: Any_fees_type_fees_master_fees_discount,
    params: Params,
    is_active: bool | None = None,
) -> Page[FeeTypeRead]:
    return await service.list_types(db, params, is_active)


@types.post("", response_model=FeeTypeRead, status_code=201, summary="Create a fee type")
async def create_type(db: DbSession, actor: P_fees_type_add, body: FeeTypeCreate) -> FeeTypeRead:
    return await service.create_type(db, actor, body)


@types.get("/{type_id}", response_model=FeeTypeRead, summary="Get a fee type")
async def get_type(db: DbSession, _: P_fees_type_view, type_id: int) -> FeeTypeRead:
    return await service.get_type(db, type_id)


@types.patch("/{type_id}", response_model=FeeTypeRead, summary="Update a fee type")
async def update_type(
    db: DbSession, actor: P_fees_type_edit, type_id: int, body: FeeTypeUpdate
) -> FeeTypeRead:
    return await service.update_type(db, actor, type_id, body)


@types.delete("/{type_id}", status_code=204, summary="Delete an unused fee type")
async def delete_type(db: DbSession, actor: P_fees_type_delete, type_id: int) -> None:
    await service.delete_type(db, actor, type_id)


# --- Fee groups --------------------------------------------------------------------------------

groups = APIRouter(prefix="/fee-groups", tags=["fees"])


@groups.get("", response_model=Page[FeeGroupRead], summary="List fee groups")
async def list_groups(
    db: DbSession,
    _: Any_fees_group_fees_master,
    params: Params,
    is_active: bool | None = None,
) -> Page[FeeGroupRead]:
    return await service.list_groups(db, params, is_active)


@groups.post("", response_model=FeeGroupRead, status_code=201, summary="Create a fee group")
async def create_group(
    db: DbSession, actor: P_fees_group_add, body: FeeGroupCreate
) -> FeeGroupRead:
    return await service.create_group(db, actor, body)


@groups.get("/{group_id}", response_model=FeeGroupRead, summary="Get a fee group")
async def get_group(db: DbSession, _: P_fees_group_view, group_id: int) -> FeeGroupRead:
    return await service.get_group(db, group_id)


@groups.patch("/{group_id}", response_model=FeeGroupRead, summary="Update a fee group")
async def update_group(
    db: DbSession, actor: P_fees_group_edit, group_id: int, body: FeeGroupUpdate
) -> FeeGroupRead:
    return await service.update_group(db, actor, group_id, body)


@groups.delete("/{group_id}", status_code=204, summary="Delete an unused fee group")
async def delete_group(db: DbSession, actor: P_fees_group_delete, group_id: int) -> None:
    await service.delete_group(db, actor, group_id)


# --- Fee structures ----------------------------------------------------------------------------

structures = APIRouter(prefix="/fee-structures", tags=["fees"])


@structures.get("", response_model=Page[FeeStructureRead], summary="List fee structures (year)")
async def list_structures(
    db: DbSession,
    _: Any_fees_master_fees_group_assign,
    params: Params,
    year: AcademicYearDep,
    fee_group_id: int | None = None,
    class_id: int | None = None,
    class_section_id: int | None = None,
) -> Page[FeeStructureRead]:
    return await service.list_structures(db, params, year, fee_group_id, class_id, class_section_id)


@structures.post(
    "", response_model=FeeStructureRead, status_code=201, summary="Create a fee structure"
)
async def create_structure(
    db: DbSession,
    actor: P_fees_master_add,
    body: FeeStructureCreate,
    year: AcademicYearDep,
) -> FeeStructureRead:
    return await service.create_structure(db, actor, body, year)


@structures.get("/{structure_id}", response_model=FeeStructureRead, summary="Get a structure")
async def get_structure(
    db: DbSession,
    _: Any_fees_master_fees_group_assign,
    structure_id: int,
) -> FeeStructureRead:
    return await service.get_structure(db, structure_id)


@structures.patch(
    "/{structure_id}",
    response_model=FeeStructureRead,
    summary="Update a structure (existing invoices keep their snapshot)",
)
async def update_structure(
    db: DbSession, actor: P_fees_master_edit, structure_id: int, body: FeeStructureUpdate
) -> FeeStructureRead:
    return await service.update_structure(db, actor, structure_id, body)


@structures.delete("/{structure_id}", status_code=204, summary="Delete an unassigned structure")
async def delete_structure(db: DbSession, actor: P_fees_master_delete, structure_id: int) -> None:
    await service.delete_structure(db, actor, structure_id)


@structures.post(
    "/{structure_id}/resync",
    response_model=ResyncResult,
    summary="Re-sync unpaid invoice lines of every student with the current structure",
)
async def resync_structure(
    db: DbSession, actor: P_fees_group_assign_edit, structure_id: int
) -> ResyncResult:
    return await billing.resync_structure(db, actor, structure_id)


# --- Discounts ---------------------------------------------------------------------------------

discounts = APIRouter(prefix="/fee-discounts", tags=["fees"])


@discounts.get("", response_model=Page[FeeDiscountRead], summary="List fee discounts")
async def list_discounts(
    db: DbSession,
    _: Any_fees_discount_fees_discount_assign_fees_group_assign,
    params: Params,
    is_active: bool | None = None,
) -> Page[FeeDiscountRead]:
    return await service.list_discounts(db, params, is_active)


@discounts.post("", response_model=FeeDiscountRead, status_code=201, summary="Create a discount")
async def create_discount(
    db: DbSession, actor: P_fees_discount_add, body: FeeDiscountCreate
) -> FeeDiscountRead:
    return await service.create_discount(db, actor, body)


@discounts.get("/{discount_id}", response_model=FeeDiscountRead, summary="Get a discount")
async def get_discount(db: DbSession, _: P_fees_discount_view, discount_id: int) -> FeeDiscountRead:
    return await service.get_discount(db, discount_id)


@discounts.patch("/{discount_id}", response_model=FeeDiscountRead, summary="Update a discount")
async def update_discount(
    db: DbSession, actor: P_fees_discount_edit, discount_id: int, body: FeeDiscountUpdate
) -> FeeDiscountRead:
    return await service.update_discount(db, actor, discount_id, body)


@discounts.delete("/{discount_id}", status_code=204, summary="Delete an unused discount")
async def delete_discount(db: DbSession, actor: P_fees_discount_delete, discount_id: int) -> None:
    await service.delete_discount(db, actor, discount_id)


# --- Assignment / invoices ---------------------------------------------------------------------

invoices = APIRouter(tags=["fees"])
InvoiceViewer = any_perm("collect_fees:view", "search_due_fees:view", "fees_group_assign:view")


@invoices.post(
    "/fee-assignments/preview",
    response_model=AssignmentPreview,
    summary="Preview which enrolled students a structure would be assigned to",
)
async def preview_assignment(
    db: DbSession, _: P_fees_group_assign_view, body: AssignmentRequest
) -> AssignmentPreview:
    return await billing.preview_assignment(db, body)


@invoices.post(
    "/fee-assignments",
    response_model=AssignmentResult,
    summary="Assign a structure: one invoice (snapshot) per enrolled student; idempotent",
)
async def assign(
    db: DbSession, actor: P_fees_group_assign_edit, body: AssignmentRequest
) -> AssignmentResult:
    return await billing.assign(db, actor, body)


@invoices.get("/fee-invoices", response_model=Page[InvoiceSummary], summary="List invoices")
async def list_invoices(
    db: DbSession,
    _: InvoiceViewer,
    params: Params,
    academic_year_id: int | None = None,
    student_id: int | None = None,
    class_section_id: int | None = None,
    fee_structure_id: int | None = None,
    invoice_status: Annotated[InvoiceStatus | None, Query(alias="status")] = None,
    only_due: bool = False,
) -> Page[InvoiceSummary]:
    return await billing.list_invoices(
        db,
        params,
        academic_year_id=academic_year_id,
        student_id=student_id,
        class_section_id=class_section_id,
        fee_structure_id=fee_structure_id,
        status=invoice_status,
        only_due=only_due,
    )


@invoices.get("/fee-invoices/{invoice_id}", response_model=InvoiceRead, summary="Get an invoice")
async def get_invoice(
    db: DbSession, _: InvoiceViewer, invoice_id: int, as_of: date | None = None
) -> InvoiceRead:
    return await billing.get_invoice(db, invoice_id, as_of)


@invoices.delete(
    "/fee-invoices/{invoice_id}", status_code=204, summary="Cancel an invoice without payments"
)
async def cancel_invoice(db: DbSession, actor: P_fees_group_assign_edit, invoice_id: int) -> None:
    await billing.cancel_invoice(db, actor, invoice_id)


@invoices.post(
    "/fee-invoices/{invoice_id}/resync",
    response_model=ResyncResult,
    summary="Re-sync unpaid lines of this invoice with its structure",
)
async def resync_invoice(
    db: DbSession, actor: P_fees_group_assign_edit, invoice_id: int
) -> ResyncResult:
    return await billing.resync_invoice(db, actor, invoice_id)


@invoices.post(
    "/fee-invoices/{invoice_id}/discounts",
    response_model=InvoiceRead,
    summary="Apply a discount (amounts computed by the server)",
)
async def apply_discount(
    db: DbSession, actor: P_fees_discount_assign_edit, invoice_id: int, body: ApplyDiscount
) -> InvoiceRead:
    return await billing.apply_discount(db, actor, invoice_id, body)


@invoices.delete(
    "/fee-invoices/{invoice_id}/discounts/{application_id}",
    response_model=InvoiceRead,
    summary="Remove an applied discount",
)
async def remove_discount(
    db: DbSession,
    actor: P_fees_discount_assign_edit,
    invoice_id: int,
    application_id: int,
) -> InvoiceRead:
    return await billing.remove_discount(db, actor, invoice_id, application_id)


@invoices.post(
    "/fee-invoices/{invoice_id}/fines",
    response_model=InvoiceRead,
    summary="Post accrued fines (as of a date) as fine lines",
)
async def post_fines(
    db: DbSession, actor: P_collect_fees_add, invoice_id: int, body: PostFines
) -> InvoiceRead:
    return await billing.post_fines(db, actor, invoice_id, body)


# --- Collection --------------------------------------------------------------------------------

collect = APIRouter(tags=["fees"])
PaymentViewer = any_perm("search_fees_payment:view", "collect_fees:view")


@collect.get(
    "/fee-collection/students",
    response_model=Page[StudentFeeSearchRow],
    summary="Search students with their outstanding balance",
)
async def search_students(
    db: DbSession,
    _: P_collect_fees_view,
    params: Params,
    year: AcademicYearDep,
    class_section_id: int | None = None,
) -> Page[StudentFeeSearchRow]:
    return await billing.search_students(db, params, year, class_section_id)


@collect.get(
    "/fee-collection/students/{student_id}",
    response_model=StudentFeeAccount,
    summary="A student's invoices, balances and accrued fines as of a date",
)
async def student_account(
    db: DbSession,
    _: P_collect_fees_view,
    student_id: int,
    year: AcademicYearDep,
    as_of: date | None = None,
) -> StudentFeeAccount:
    return await billing.student_account(db, student_id, year, as_of)


@collect.post(
    "/fee-payments", response_model=PaymentRead, status_code=201, summary="Collect a payment"
)
async def collect_payment(
    db: DbSession, actor: P_collect_fees_add, queue: QueueDep, body: CollectPayment
) -> PaymentRead:
    return await collection.collect(db, actor, body, queue)


@collect.get("/fee-payments", response_model=Page[PaymentRead], summary="Search payments")
async def list_payments(
    db: DbSession,
    _: PaymentViewer,
    params: Params,
    date_from: date | None = None,
    date_to: date | None = None,
    method: PaymentMethod | None = None,
    source: PaymentSource | None = None,
    payment_status: Annotated[PaymentStatus | None, Query(alias="status")] = None,
    collector_id: int | None = None,
    student_id: int | None = None,
) -> Page[PaymentRead]:
    return await collection.list_payments(
        db,
        params,
        date_from=date_from,
        date_to=date_to,
        method=method,
        source=source,
        status=payment_status,
        collector_id=collector_id,
        student_id=student_id,
    )


@collect.get("/fee-payments/{payment_id}", response_model=PaymentRead, summary="Get a payment")
async def get_payment(db: DbSession, _: PaymentViewer, payment_id: int) -> PaymentRead:
    return await collection.get_payment(db, payment_id)


async def _receipt_response(
    db: DbSession, payment_id: int, fmt: Literal["pdf", "html"]
) -> Response:
    context = await collection.receipt_context(db, payment_id)
    if fmt == "html":
        return HTMLResponse(collection.render_receipt_html(context))
    content = await collection.render_receipt_pdf(context)
    filename = f"receipt-{context['payment'].receipt_no.replace('/', '-')}.pdf"
    return Response(
        content,
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@collect.get(
    "/fee-payments/{payment_id}/receipt",
    response_class=Response,
    responses=_PDF,
    summary="Receipt (PDF, or printable HTML) - also used for reprints",
)
async def receipt(
    db: DbSession,
    _: PaymentViewer,
    payment_id: int,
    fmt: Annotated[Literal["pdf", "html"], Query(alias="format")] = "pdf",
) -> Response:
    return await _receipt_response(db, payment_id, fmt)


@collect.post(
    "/fee-payments/{payment_id}/reverse",
    response_model=PaymentRead,
    summary="Reverse a payment (never deleted); needs a reason",
)
async def reverse_payment(
    db: DbSession, actor: P_collect_fees_delete, payment_id: int, body: ReversePayment
) -> PaymentRead:
    return await collection.reverse_payment(db, actor, payment_id, body)


# --- Carry forward -----------------------------------------------------------------------------

carry = APIRouter(prefix="/fee-carry-forward", tags=["fees"])


@carry.post("/preview", response_model=CarryForwardPreview, summary="Preview balances to carry")
async def preview_carry_forward(
    db: DbSession, _: P_fees_carry_forward_view, body: CarryForwardRequest
) -> CarryForwardPreview:
    return await billing.preview_carry_forward(db, body)


@carry.post(
    "",
    response_model=CarryForwardResult,
    summary="Carry balances into opening-balance invoices (idempotent)",
)
async def carry_forward(
    db: DbSession, actor: P_fees_carry_forward_edit, body: CarryForwardRequest
) -> CarryForwardResult:
    return await billing.carry_forward(db, actor, body)


# --- Reminders ---------------------------------------------------------------------------------

reminder = APIRouter(prefix="/fee-reminders", tags=["fees"])


@reminder.get("/rules", response_model=list[ReminderRuleRead], summary="Reminder rules")
async def list_rules(db: DbSession, _: P_fees_reminder_view) -> list[ReminderRuleRead]:
    return await service.list_reminder_rules(db)


@reminder.put("/rules", response_model=list[ReminderRuleRead], summary="Replace reminder rules")
async def replace_rules(
    db: DbSession, actor: P_fees_reminder_edit, body: ReminderRulesUpdate
) -> list[ReminderRuleRead]:
    return await service.replace_reminder_rules(db, actor, body)


@reminder.post("/run", response_model=ReminderRunResult, summary="Send today's reminders now")
async def run_now(db: DbSession, actor: P_fees_reminder_edit, queue: QueueDep) -> ReminderRunResult:
    result = await reminders.run_reminders(db, queue, billing.today())
    await audit.record(db, actor, "run", "fee_reminders", None, result.model_dump(mode="json"))
    await db.commit()
    return result


# --- Offline payments (staff) ------------------------------------------------------------------

offline = APIRouter(prefix="/offline-payments", tags=["fees"])


@offline.get("", response_model=Page[OfflineSubmissionRead], summary="Offline payment queue")
async def list_offline(
    db: DbSession,
    _: P_offline_bank_payment_view,
    params: Params,
    submission_status: Annotated[OfflineStatus | None, Query(alias="status")] = None,
) -> Page[OfflineSubmissionRead]:
    return await collection.list_offline(db, params, submission_status)


@offline.get(
    "/{submission_id}", response_model=OfflineSubmissionRead, summary="Get an offline payment"
)
async def get_offline(
    db: DbSession, _: P_offline_bank_payment_view, submission_id: int
) -> OfflineSubmissionRead:
    row = await collection.get_offline(db, submission_id)
    return (await collection.offline_reads(db, [row]))[0]


@offline.get(
    "/{submission_id}/slip",
    response_class=Response,
    summary="Download the uploaded bank slip",
)
async def offline_slip(
    db: DbSession,
    _: P_offline_bank_payment_view,
    storage: StorageDep,
    submission_id: int,
) -> Response:
    row = await collection.get_offline(db, submission_id)
    stored = await file_service.repo.get(db, row.slip_file_id)
    if stored is None:
        raise NotFound("Slip not found")
    return await file_service.file_response(storage, stored, inline=True)


@offline.get(
    "/{submission_id}/slip-url",
    response_model=SignedUrlRead,
    summary="Short-lived signed URL for the bank slip (for <img>/<a> in the browser)",
)
async def offline_slip_url(
    db: DbSession, _: P_offline_bank_payment_view, submission_id: int
) -> SignedUrlRead:
    row = await collection.get_offline(db, submission_id)
    url, expires_at = file_service.signed_url(row.slip_file_id)
    return SignedUrlRead(url=url, expires_at=expires_at)


@offline.post(
    "/{submission_id}/approve",
    response_model=OfflineSubmissionRead,
    summary="Approve: posts exactly one payment (409 if already reviewed)",
)
async def approve_offline(
    db: DbSession,
    actor: P_offline_bank_payment_edit,
    queue: QueueDep,
    submission_id: int,
    body: ApproveOffline,
) -> OfflineSubmissionRead:
    return await collection.approve_offline(db, actor, submission_id, body, queue)


@offline.post(
    "/{submission_id}/reject", response_model=OfflineSubmissionRead, summary="Reject a submission"
)
async def reject_offline(
    db: DbSession,
    actor: P_offline_bank_payment_edit,
    submission_id: int,
    body: RejectOffline,
) -> OfflineSubmissionRead:
    return await collection.reject_offline(db, actor, submission_id, body)


# --- Portal ------------------------------------------------------------------------------------

portal_router = APIRouter(prefix="/portal/fees", tags=["portal"])
PortalUser = Annotated[CurrentUser, Depends(require_portal_user())]


@portal_router.get(
    "/students/{student_id}/account",
    response_model=StudentFeeAccount,
    summary="My (my child's) invoices and balances",
)
async def portal_account(db: DbSession, current: PortalUser, student_id: int) -> StudentFeeAccount:
    return await portal.account(db, current, student_id)


@portal_router.get(
    "/students/{student_id}/payments",
    response_model=Page[PaymentRead],
    summary="My (my child's) payments",
)
async def portal_payments(
    db: DbSession, current: PortalUser, student_id: int, params: Params
) -> Page[PaymentRead]:
    return await portal.payments(db, current, student_id, params)


@portal_router.get(
    "/payments/{payment_id}/receipt",
    response_class=Response,
    responses=_PDF,
    summary="Receipt of one of my payments",
)
async def portal_receipt(
    db: DbSession,
    current: PortalUser,
    payment_id: int,
    fmt: Annotated[Literal["pdf", "html"], Query(alias="format")] = "pdf",
) -> Response:
    await portal.payment_for_receipt(db, current, payment_id)
    return await _receipt_response(db, payment_id, fmt)


@portal_router.get(
    "/students/{student_id}/offline-payments",
    response_model=Page[OfflineSubmissionRead],
    summary="My offline (bank slip) submissions",
)
async def portal_offline_list(
    db: DbSession, current: PortalUser, student_id: int, params: Params
) -> Page[OfflineSubmissionRead]:
    return await portal.offline_list(db, current, student_id, params)


@portal_router.post(
    "/students/{student_id}/offline-payments",
    response_model=OfflineSubmissionRead,
    status_code=status.HTTP_201_CREATED,
    summary="Submit a bank slip for staff approval",
)
async def portal_offline_submit(
    db: DbSession,
    current: PortalUser,
    storage: StorageDep,
    student_id: int,
    file: Annotated[UploadFile, File()],
    amount: Annotated[Decimal, Form(gt=0, max_digits=12, decimal_places=2)],
    paid_on: Annotated[date, Form()],
    reference: Annotated[str, Form(min_length=1, max_length=100)],
    lines: Annotated[str, Form(max_length=20000, description="JSON [{line_id, amount}]")],
    bank_from: Annotated[str | None, Form(max_length=150)] = None,
    bank_account_to: Annotated[str | None, Form(max_length=150)] = None,
    note: Annotated[str | None, Form(max_length=1000)] = None,
) -> OfflineSubmissionRead:
    await portal.check_student(db, current, student_id)
    return await collection.submit_offline(
        db,
        storage,
        current,
        student_id=student_id,
        amount=amount,
        paid_on=paid_on,
        reference=reference.strip(),
        bank_from=bank_from,
        bank_account_to=bank_account_to,
        note=note,
        lines_json=lines,
        upload=file,
    )


@portal_router.get(
    "/offline-payments/{submission_id}/slip",
    response_class=Response,
    summary="Download my uploaded bank slip",
)
async def portal_offline_slip(
    db: DbSession, current: PortalUser, storage: StorageDep, submission_id: int
) -> Response:
    row = await portal.offline_slip(db, current, submission_id)
    stored = await file_service.repo.get(db, row.slip_file_id)
    if stored is None:
        raise NotFound("Slip not found")
    return await file_service.file_response(storage, stored, inline=True)


for sub in (
    types, groups, structures, discounts, invoices, collect, carry, reminder, offline,
    portal_router,
):  # fmt: skip
    router.include_router(sub)
