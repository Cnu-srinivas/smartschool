"""Income/expense CRUD and finance reports (JSON, or CSV with ``?format=csv``).

No ``from __future__ import annotations`` here: the ledger routes are built in a factory and
their dependency annotations are closure variables, which FastAPI must see evaluated.
"""

from collections.abc import Callable, Sequence
from datetime import date
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, File, Query, UploadFile
from fastapi.responses import Response

from app.core.deps import (
    AcademicYearDep,
    CurrentUser,
    DbSession,
    require_any_permission,
    require_permission,
)
from app.core.pagination import Page, PageParams, page_params
from app.core.storage import Storage, get_storage
from app.modules.fees.models import PaymentMethod, PaymentSource
from app.modules.files import service as file_service
from app.modules.files.schemas import SignedUrlRead
from app.modules.finance import reports, service
from app.modules.finance.schemas import (
    AttachmentRead,
    BalanceReport,
    DailyCollectionReport,
    EntryCreate,
    EntryPage,
    EntryRead,
    EntryUpdate,
    FeeCollectionReport,
    FeeStatement,
    HeadCreate,
    HeadRead,
    HeadUpdate,
    IncomeExpenseReport,
    LedgerReport,
)

router = APIRouter()
Params = Annotated[PageParams, Depends(page_params)]
StorageDep = Annotated[Storage, Depends(get_storage)]
Format = Annotated[Literal["json", "csv"], Query(alias="format")]
_CSV: dict[int | str, dict[str, Any]] = {200: {"content": {"text/csv": {}}}}


def _csv_response(filename: str, headers: Sequence[str], rows: Any) -> Response:
    return Response(
        reports.to_csv(headers, rows),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{filename}.csv"'},
    )


def _ledger_router(kind: Literal["income", "expense"], plural: str) -> APIRouter:
    """Heads + entries for one ledger; identical rules, different permission keys."""
    ledger = service.LEDGERS[kind]
    tag = "finance"
    heads = APIRouter(prefix=f"/{kind}-heads", tags=[tag])
    entries = APIRouter(prefix=f"/{plural}", tags=[tag])

    head_view = Annotated[
        CurrentUser,
        Depends(require_any_permission(f"{kind}_head:view", f"{kind}:view", f"search_{kind}:view")),
    ]
    head_add = Annotated[CurrentUser, Depends(require_permission(f"{kind}_head", "add"))]
    head_edit = Annotated[CurrentUser, Depends(require_permission(f"{kind}_head", "edit"))]
    head_delete = Annotated[CurrentUser, Depends(require_permission(f"{kind}_head", "delete"))]
    entry_view = Annotated[
        CurrentUser, Depends(require_any_permission(f"{kind}:view", f"search_{kind}:view"))
    ]
    entry_add = Annotated[CurrentUser, Depends(require_permission(kind, "add"))]
    entry_edit = Annotated[CurrentUser, Depends(require_permission(kind, "edit"))]
    entry_delete = Annotated[CurrentUser, Depends(require_permission(kind, "delete"))]
    entry_upload = Annotated[
        CurrentUser, Depends(require_any_permission(f"{kind}:add", f"{kind}:edit"))
    ]

    @heads.get("", response_model=Page[HeadRead], summary=f"List {kind} heads")
    async def list_heads(
        db: DbSession, _: head_view, params: Params, is_active: bool | None = None
    ) -> Page[HeadRead]:
        return await service.list_heads(db, ledger, params, is_active)

    @heads.post("", response_model=HeadRead, status_code=201, summary=f"Create a {kind} head")
    async def create_head(db: DbSession, actor: head_add, body: HeadCreate) -> HeadRead:
        return await service.create_head(db, ledger, actor, body)

    @heads.get("/{head_id}", response_model=HeadRead, summary=f"Get a {kind} head")
    async def get_head(db: DbSession, _: head_view, head_id: int) -> HeadRead:
        return await service.get_head(db, ledger, head_id)

    @heads.patch("/{head_id}", response_model=HeadRead, summary=f"Update a {kind} head")
    async def update_head(
        db: DbSession, actor: head_edit, head_id: int, body: HeadUpdate
    ) -> HeadRead:
        return await service.update_head(db, ledger, actor, head_id, body)

    @heads.delete("/{head_id}", status_code=204, summary=f"Delete an unused {kind} head")
    async def delete_head(db: DbSession, actor: head_delete, head_id: int) -> None:
        await service.delete_head(db, ledger, actor, head_id)

    @entries.get("", response_model=EntryPage, summary=f"List / search {kind} entries")
    async def list_entries(
        db: DbSession,
        _: entry_view,
        params: Params,
        head_id: int | None = None,
        date_from: date | None = None,
        date_to: date | None = None,
    ) -> EntryPage:
        return await service.list_entries(
            db, ledger, params, head_id=head_id, date_from=date_from, date_to=date_to
        )

    @entries.post("", response_model=EntryRead, status_code=201, summary=f"Add {kind}")
    async def create_entry(db: DbSession, actor: entry_add, body: EntryCreate) -> EntryRead:
        return await service.create_entry(db, ledger, actor, body)

    @entries.post(
        "/attachments",
        response_model=AttachmentRead,
        status_code=201,
        summary=f"Upload a {kind} attachment (then pass its file_id)",
    )
    async def upload_attachment(
        db: DbSession,
        actor: entry_upload,
        storage: StorageDep,
        file: Annotated[UploadFile, File()],
    ) -> AttachmentRead:
        return await service.upload_attachment(db, ledger, storage, actor, file)

    @entries.get("/{entry_id}", response_model=EntryRead, summary=f"Get a {kind} entry")
    async def get_entry(db: DbSession, _: entry_view, entry_id: int) -> EntryRead:
        return await service.get_entry(db, ledger, entry_id)

    @entries.get(
        "/{entry_id}/attachment", response_class=Response, summary=f"Download {kind} attachment"
    )
    async def download_attachment(
        db: DbSession, _: entry_view, storage: StorageDep, entry_id: int
    ) -> Response:
        stored = await service.attachment_file(db, ledger, entry_id)
        return await file_service.file_response(storage, stored)

    @entries.get(
        "/{entry_id}/attachment-url",
        response_model=SignedUrlRead,
        summary=f"Short-lived signed URL for the {kind} attachment",
    )
    async def attachment_url(db: DbSession, _: entry_view, entry_id: int) -> SignedUrlRead:
        stored = await service.attachment_file(db, ledger, entry_id)
        url, expires_at = file_service.signed_url(stored.id)
        return SignedUrlRead(url=url, expires_at=expires_at)

    @entries.patch("/{entry_id}", response_model=EntryRead, summary=f"Update a {kind} entry")
    async def update_entry(
        db: DbSession, actor: entry_edit, entry_id: int, body: EntryUpdate
    ) -> EntryRead:
        return await service.update_entry(db, ledger, actor, entry_id, body)

    @entries.delete("/{entry_id}", status_code=204, summary=f"Delete a {kind} entry")
    async def delete_entry(db: DbSession, actor: entry_delete, entry_id: int) -> None:
        await service.delete_entry(db, ledger, actor, entry_id)

    combined = APIRouter()
    combined.include_router(heads)
    combined.include_router(entries)
    return combined


router.include_router(_ledger_router("income", "incomes"))
router.include_router(_ledger_router("expense", "expenses"))

# --- Reports -----------------------------------------------------------------------------------

rep = APIRouter(prefix="/finance-reports", tags=["finance-reports"])


def _need(*keys: str) -> Any:
    return Annotated[CurrentUser, Depends(require_any_permission(*keys))]


CanCollection = _need("fees_collection_report:view")
CanDaily = _need("daily_collection_report:view")
CanBalance = _need(
    "balance_fees_report:view",
    "balance_fees_statement:view",
    "balance_fees_report_with_remark:view",
    "search_due_fees:view",
)
CanStatement = _need("fees_statement:view")
CanOnline = _need("online_fees_collection_report:view")
CanIncome = _need("income_report:view", "income_group_report:view")
CanExpense = _need("expense_report:view", "expense_group_report:view")
CanIncomeReport = Annotated[CurrentUser, Depends(require_permission("income_report", "view"))]
CanExpenseReport = Annotated[CurrentUser, Depends(require_permission("expense_report", "view"))]

_COLLECTION_HEADERS = [
    "receipt_no",
    "paid_at",
    "admission_no",
    "student",
    "class",
    "method",
    "source",
    "provider",
    "collected_by",
    "reference",
    "amount",
]


def _collection_csv(report: FeeCollectionReport, name: str) -> Response:
    return _csv_response(
        name,
        _COLLECTION_HEADERS,
        (
            [
                r.receipt_no,
                r.paid_at,
                r.admission_no,
                r.student_name,
                r.class_section_label,
                r.method,
                r.source,
                r.provider,
                r.collected_by,
                r.reference,
                r.amount,
            ]
            for r in report.rows
        ),
    )


@rep.get(
    "/fee-collection",
    response_model=FeeCollectionReport,
    responses=_CSV,
    summary="Fee collection by date range / method / collector / class, with grouping",
)
async def fee_collection(
    db: DbSession,
    _: CanCollection,
    date_from: date,
    date_to: date,
    method: PaymentMethod | None = None,
    collector_id: int | None = None,
    class_section_id: int | None = None,
    source: PaymentSource | None = None,
    group_by: reports.GroupBy = "method",
    fmt: Format = "json",
) -> Any:
    report = await reports.fee_collection(
        db,
        date_from,
        date_to,
        method=method.value if method else None,
        collector_id=collector_id,
        class_section_id=class_section_id,
        source=source,
        group_by=group_by,
    )
    return _collection_csv(report, "fee-collection") if fmt == "csv" else report


@rep.get(
    "/online-collection",
    response_model=FeeCollectionReport,
    responses=_CSV,
    summary="Gateway-verified online collections only (not counter card/UPI/bank transfers)",
)
async def online_collection(
    db: DbSession,
    _: CanOnline,
    date_from: date,
    date_to: date,
    group_by: reports.GroupBy = "day",
    fmt: Format = "json",
) -> Any:
    report = await reports.fee_collection(
        db,
        date_from,
        date_to,
        method=None,
        collector_id=None,
        class_section_id=None,
        source=PaymentSource.ONLINE,
        group_by=group_by,
    )
    return _collection_csv(report, "online-collection") if fmt == "csv" else report


@rep.get(
    "/daily-collection",
    response_model=DailyCollectionReport,
    responses=_CSV,
    summary="Collections per day with a per-method breakdown",
)
async def daily_collection(
    db: DbSession, _: CanDaily, date_from: date, date_to: date, fmt: Format = "json"
) -> Any:
    report = await reports.daily_collection(db, date_from, date_to)
    if fmt == "csv":
        methods = [m.value for m in PaymentMethod]
        return _csv_response(
            "daily-collection",
            ["day", "count", *methods, "total"],
            (
                [r.day, r.count, *[r.by_method.get(m, "0.00") for m in methods], r.total]
                for r in report.rows
            ),
        )
    return report


@rep.get(
    "/balances",
    response_model=BalanceReport,
    responses=_CSV,
    summary="Balance / due fees per student (academic year), with accrued fines as of a date",
)
async def balances(
    db: DbSession,
    _: CanBalance,
    year: AcademicYearDep,
    class_id: int | None = None,
    class_section_id: int | None = None,
    as_of: date | None = None,
    only_with_balance: bool = True,
    fmt: Format = "json",
) -> Any:
    report = await reports.balance_report(
        db,
        year,
        class_id=class_id,
        class_section_id=class_section_id,
        as_of=as_of,
        only_with_balance=only_with_balance,
    )
    if fmt == "csv":
        return _csv_response(
            "balances",
            [
                "admission_no",
                "student",
                "class",
                "total",
                "discount",
                "paid",
                "carried",
                "balance",
                "overdue",
                "accrued_fine",
            ],
            (
                [
                    r.admission_no,
                    r.full_name,
                    r.class_section_label,
                    r.total_amount,
                    r.total_discount,
                    r.total_paid,
                    r.total_carried,
                    r.balance,
                    r.overdue_balance,
                    r.accrued_fine,
                ]
                for r in report.rows
            ),
        )
    return report


@rep.get(
    "/fee-statement/{student_id}",
    response_model=FeeStatement,
    summary="Fee statement for one student (all invoices and payments)",
)
async def fee_statement(
    db: DbSession,
    _: CanStatement,
    student_id: int,
    year: AcademicYearDep,
    as_of: date | None = None,
) -> FeeStatement:
    return await reports.fee_statement(db, student_id, year, as_of)


def _ledger_csv(report: LedgerReport, name: str) -> Response:
    return _csv_response(
        name,
        ["date", "head", "name", "invoice_no", "amount"],
        ([r.entry_date, r.head_name, r.name, r.invoice_no, r.amount] for r in report.rows),
    )


def _ledger_endpoint(kind: Literal["income", "expense"], dep: Any) -> Callable[..., Any]:
    async def endpoint(
        db: DbSession,
        _: dep,
        date_from: date,
        date_to: date,
        head_id: int | None = None,
        fmt: Format = "json",
    ) -> Any:
        report = await reports.ledger_report(db, kind, date_from, date_to, head_id)
        return _ledger_csv(report, kind) if fmt == "csv" else report

    return endpoint


rep.add_api_route(
    "/income",
    _ledger_endpoint("income", CanIncome),
    methods=["GET"],
    response_model=LedgerReport,
    responses=_CSV,
    summary="Income by head and date",
)
rep.add_api_route(
    "/expense",
    _ledger_endpoint("expense", CanExpense),
    methods=["GET"],
    response_model=LedgerReport,
    responses=_CSV,
    summary="Expense by head and date",
)


@rep.get(
    "/income-vs-expense",
    response_model=IncomeExpenseReport,
    responses=_CSV,
    summary="Income (manual + fee collections, labelled separately) vs expense",
)
async def income_vs_expense(
    db: DbSession,
    _income: CanIncomeReport,
    _expense: CanExpenseReport,
    date_from: date,
    date_to: date,
    fmt: Format = "json",
) -> Any:
    report = await reports.income_vs_expense(db, date_from, date_to)
    if fmt == "csv":
        return _csv_response(
            "income-vs-expense",
            ["month", "income", "fee_collections", "expense", "net"],
            ([m.month, m.income, m.fee_collections, m.expense, m.net] for m in report.months),
        )
    return report


router.include_router(rep)
