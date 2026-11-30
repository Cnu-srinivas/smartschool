"""Payroll endpoints: salary structures, preview/generate, payslip lifecycle, PDF, report."""

from __future__ import annotations

from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Query
from fastapi.responses import Response

from app.core.deps import CurrentUser, DbSession, require_permission, require_staff_user
from app.core.errors import NotFound
from app.core.pagination import Page, PageParams, page_params
from app.modules.hr import payroll_service
from app.modules.hr.common import require_own_staff_id
from app.modules.hr.models import PayslipStatus
from app.modules.hr.routes_staff import csv_response
from app.modules.hr.schemas import (
    BulkResult,
    PayrollGenerateRequest,
    PayrollGenerateResult,
    PayrollPreview,
    PayrollPreviewRequest,
    PayrollReport,
    PayslipDetail,
    PayslipIds,
    PayslipPayment,
    PayslipRead,
    SalaryStructureRead,
    SalaryStructureUpdate,
    SignedUrl,
)

router = APIRouter(tags=["hr"])
Params = Annotated[PageParams, Depends(page_params)]
PayView = Annotated[CurrentUser, Depends(require_permission("staff_payroll", "view"))]
PayAdd = Annotated[CurrentUser, Depends(require_permission("staff_payroll", "add"))]
PayEdit = Annotated[CurrentUser, Depends(require_permission("staff_payroll", "edit"))]
PayDelete = Annotated[CurrentUser, Depends(require_permission("staff_payroll", "delete"))]
StaffUser = Annotated[CurrentUser, Depends(require_staff_user())]
_PDF = {200: {"content": {"application/pdf": {}}}}


def pdf_response(content: bytes, filename: str) -> Response:
    return Response(
        content=content,
        media_type="application/pdf",
        headers={
            "Content-Disposition": f'inline; filename="{filename}"',
            "Cache-Control": "private, no-store",
        },
    )


@router.get(
    "/staff/{staff_id}/salary-structure",
    response_model=SalaryStructureRead,
    summary="Salary structure of a staff member",
)
async def get_structure(db: DbSession, _: PayView, staff_id: int) -> SalaryStructureRead:
    return await payroll_service.get_structure(db, staff_id)


@router.put(
    "/staff/{staff_id}/salary-structure",
    response_model=SalaryStructureRead,
    summary="Replace the salary structure (and optionally the basic salary)",
)
async def set_structure(
    db: DbSession, actor: PayEdit, staff_id: int, body: SalaryStructureUpdate
) -> SalaryStructureRead:
    return await payroll_service.set_structure(db, actor, staff_id, body)


@router.post(
    "/payroll/preview",
    response_model=PayrollPreview,
    summary="Compute payslips for a month without saving",
)
async def preview(db: DbSession, _: PayView, body: PayrollPreviewRequest) -> PayrollPreview:
    return await payroll_service.preview(db, body)


@router.post(
    "/payroll/generate",
    response_model=PayrollGenerateResult,
    summary="Generate draft payslips (idempotent per staff and month)",
)
async def generate(
    db: DbSession, actor: PayAdd, body: PayrollGenerateRequest
) -> PayrollGenerateResult:
    return await payroll_service.generate(db, actor, body)


@router.get("/payslips", response_model=Page[PayslipRead], summary="Payslips")
async def list_payslips(
    db: DbSession,
    _: PayView,
    params: Params,
    year: Annotated[int | None, Query(ge=2000, le=2100)] = None,
    month: Annotated[int | None, Query(ge=1, le=12)] = None,
    status: PayslipStatus | None = None,
    department_id: int | None = None,
    staff_id: int | None = None,
) -> Page[PayslipRead]:
    return await payroll_service.list_payslips(
        db,
        params,
        year=year,
        month=month,
        status=status,
        department_id=department_id,
        staff_id=staff_id,
    )


@router.get(
    "/payslips/mine", response_model=Page[PayslipRead], summary="My finalized and paid payslips"
)
async def my_payslips(
    db: DbSession,
    actor: StaffUser,
    params: Params,
    year: Annotated[int | None, Query(ge=2000, le=2100)] = None,
) -> Page[PayslipRead]:
    staff_id = require_own_staff_id(actor)
    page = await payroll_service.list_payslips(
        db, params, year=year, month=None, status=None, department_id=None, staff_id=staff_id
    )
    page.items = [p for p in page.items if p.status is not PayslipStatus.DRAFT]
    return page


@router.post(
    "/payslips/bulk-finalize", response_model=BulkResult, summary="Finalize several draft payslips"
)
async def bulk_finalize(db: DbSession, actor: PayEdit, body: PayslipIds) -> BulkResult:
    return await payroll_service.bulk_finalize(db, actor, body.ids)


@router.get(
    "/payslips/mine/{payslip_id}", response_model=PayslipDetail, summary="One of my payslips"
)
async def my_payslip(db: DbSession, actor: StaffUser, payslip_id: int) -> PayslipDetail:
    return await payroll_service.get_my_payslip(db, require_own_staff_id(actor), payslip_id)


@router.get("/payslips/{payslip_id}", response_model=PayslipDetail, summary="Payslip with lines")
async def get_payslip(db: DbSession, _: PayView, payslip_id: int) -> PayslipDetail:
    return await payroll_service.get_payslip(db, payslip_id)


@router.post(
    "/payslips/{payslip_id}/finalize",
    response_model=PayslipDetail,
    summary="Finalize a draft payslip",
)
async def finalize(db: DbSession, actor: PayEdit, payslip_id: int) -> PayslipDetail:
    return await payroll_service.finalize(db, actor, payslip_id)


@router.post(
    "/payslips/{payslip_id}/pay",
    response_model=PayslipDetail,
    summary="Mark a finalized payslip as paid",
)
async def pay(
    db: DbSession, actor: PayEdit, payslip_id: int, body: PayslipPayment
) -> PayslipDetail:
    return await payroll_service.pay(db, actor, payslip_id, body)


@router.post(
    "/payslips/{payslip_id}/revert",
    response_model=PayslipDetail,
    summary="Revert paid -> finalized or finalized -> draft",
)
async def revert(db: DbSession, actor: PayDelete, payslip_id: int) -> PayslipDetail:
    return await payroll_service.revert(db, actor, payslip_id)


@router.delete("/payslips/{payslip_id}", status_code=204, summary="Delete a draft payslip")
async def delete_payslip(db: DbSession, actor: PayDelete, payslip_id: int) -> None:
    await payroll_service.delete_payslip(db, actor, payslip_id)


@router.get(
    "/payslips/{payslip_id}/pdf", response_class=Response, responses=_PDF, summary="Payslip PDF"
)
async def payslip_pdf(db: DbSession, _: PayView, payslip_id: int) -> Response:
    content, filename = await payroll_service.payslip_pdf(db, payslip_id)
    return pdf_response(content, filename)


@router.get(
    "/payslips/{payslip_id}/pdf-link",
    response_model=SignedUrl,
    summary="Short-lived URL to open the payslip PDF in a browser tab",
)
async def payslip_pdf_link(db: DbSession, _: PayView, payslip_id: int) -> SignedUrl:
    return await payroll_service.pdf_link(db, payslip_id)


@router.get(
    "/payslips/{payslip_id}/pdf/signed",
    response_class=Response,
    responses=_PDF,
    summary="Payslip PDF from a signed URL (no auth header)",
)
async def payslip_pdf_signed(
    db: DbSession, payslip_id: int, expires: int, signature: Annotated[str, Query(max_length=200)]
) -> Response:
    if not payroll_service.check_pdf_signature(payslip_id, expires, signature):
        raise NotFound("Link expired or invalid")
    content, filename = await payroll_service.payslip_pdf(db, payslip_id)
    return pdf_response(content, filename)


@router.get(
    "/hr/reports/payroll",
    response_model=PayrollReport,
    summary="Payroll report by month/department (?format=csv)",
    responses={200: {"content": {"text/csv": {}}}},
)
async def payroll_report(
    db: DbSession,
    _: Annotated[CurrentUser, Depends(require_permission("payroll_report", "view"))],
    year: Annotated[int, Query(ge=2000, le=2100)],
    month: Annotated[int | None, Query(ge=1, le=12)] = None,
    department_id: int | None = None,
    status: PayslipStatus | None = None,
    format: Literal["json", "csv"] = "json",
) -> PayrollReport | Response:
    report = await payroll_service.payroll_report(
        db, year=year, month=month, department_id=department_id, status=status
    )
    if format == "csv":
        suffix = f"{year}-{month:02d}" if month else str(year)
        return csv_response(payroll_service.payroll_report_csv(report), f"payroll-{suffix}.csv")
    return report
