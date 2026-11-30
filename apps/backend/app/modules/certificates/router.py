"""Certificates and ID cards API (auto-discovered by ``app.main``)."""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, File, Query, UploadFile, status
from fastapi.responses import Response

from app.core.deps import (
    AcademicYearDep,
    CurrentUser,
    DbSession,
    require_any_permission,
    require_permission,
)
from app.core.logging import get_request_context
from app.core.pagination import Page, PageParams, page_params
from app.core.rate_limit import RateLimiter, get_rate_limiter
from app.core.storage import Storage, get_storage
from app.modules.certificates import id_cards, people, service
from app.modules.certificates.models import CertificateIssueStatus, IdCardKind
from app.modules.certificates.rendering import pdf_response
from app.modules.certificates.schemas import (
    CertificateGenerate,
    CertificateIssueRead,
    CertificatePlaceholderRead,
    CertificatePreviewRead,
    CertificatePreviewRequest,
    CertificatePublicVerifyRead,
    CertificatePublicVerifyRequest,
    CertificateRevoke,
    CertificateStudentOption,
    CertificateTemplateCreate,
    CertificateTemplateRead,
    CertificateTemplateUpdate,
    IdCardFieldsRead,
    IdCardGenerateStaff,
    IdCardGenerateStudents,
    IdCardStaffOption,
    IdCardTemplateCreate,
    IdCardTemplateRead,
    IdCardTemplateUpdate,
)

router = APIRouter()

Params = Annotated[PageParams, Depends(page_params)]
StorageDep = Annotated[Storage, Depends(get_storage)]
LimiterDep = Annotated[RateLimiter, Depends(get_rate_limiter)]
PDF: dict[int | str, dict[str, Any]] = {200: {"content": {"application/pdf": {}}}}
CertSlot = Literal["background", "signature"]
CardSlot = Literal["logo", "signature", "background"]

CertView = Annotated[
    CurrentUser,
    Depends(require_any_permission("student_certificate:view", "generate_certificate:view")),
]
CertAdd = Annotated[CurrentUser, Depends(require_permission("student_certificate", "add"))]
CertEdit = Annotated[CurrentUser, Depends(require_permission("student_certificate", "edit"))]
CertDelete = Annotated[CurrentUser, Depends(require_permission("student_certificate", "delete"))]
CertDesign = Annotated[
    CurrentUser,
    Depends(
        require_any_permission(
            "student_certificate:view", "student_certificate:add", "student_certificate:edit"
        )
    ),
]
CertGenerate = Annotated[CurrentUser, Depends(require_permission("generate_certificate", "view"))]
StudentPicker = Annotated[
    CurrentUser,
    Depends(require_any_permission("generate_certificate:view", "generate_id_card:view")),
]
AnyIdCard = Annotated[
    CurrentUser,
    Depends(
        require_any_permission(
            "student_id_card:view",
            "staff_id_card:view",
            "generate_id_card:view",
            "generate_staff_id_card:view",
        )
    ),
]
StudentCardGenerate = Annotated[
    CurrentUser, Depends(require_permission("generate_id_card", "view"))
]
StaffCardGenerate = Annotated[
    CurrentUser, Depends(require_permission("generate_staff_id_card", "view"))
]
Dep = Callable[[CurrentUser], Awaitable[CurrentUser]]


# --- Certificate templates -------------------------------------------------------------------

templates = APIRouter(prefix="/certificate-templates", tags=["certificates"])


@templates.get("", response_model=Page[CertificateTemplateRead], summary="List templates")
async def list_templates(
    db: DbSession,
    _: CertView,
    params: Params,
    is_active: Annotated[bool | None, Query()] = None,
) -> Page[CertificateTemplateRead]:
    return await service.list_templates(db, params, is_active)


@templates.post(
    "",
    response_model=CertificateTemplateRead,
    status_code=status.HTTP_201_CREATED,
    summary="Create a certificate template",
)
async def create_template(
    db: DbSession, actor: CertAdd, body: CertificateTemplateCreate
) -> CertificateTemplateRead:
    return await service.create_template(db, actor, body)


@templates.post(
    "/preview",
    response_model=CertificatePreviewRead,
    summary="Render unsaved template text with sample data (HTML, nothing stored)",
)
async def preview_template(
    db: DbSession, _: CertDesign, storage: StorageDep, body: CertificatePreviewRequest
) -> CertificatePreviewRead:
    return await service.preview(db, storage, body)


@templates.get("/{template_id}", response_model=CertificateTemplateRead, summary="Get a template")
async def get_template(db: DbSession, _: CertView, template_id: int) -> CertificateTemplateRead:
    return await service.read_template(db, await service.template_or_404(db, template_id))


@templates.patch(
    "/{template_id}", response_model=CertificateTemplateRead, summary="Update a template"
)
async def update_template(
    db: DbSession, actor: CertEdit, template_id: int, body: CertificateTemplateUpdate
) -> CertificateTemplateRead:
    return await service.update_template(db, actor, template_id, body)


@templates.delete(
    "/{template_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    response_class=Response,
    summary="Delete a template (refused once certificates were issued)",
)
async def delete_template(db: DbSession, actor: CertDelete, template_id: int) -> Response:
    await service.delete_template(db, actor, template_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@templates.put(
    "/{template_id}/images/{slot}",
    response_model=CertificateTemplateRead,
    summary="Upload the background or signature image",
)
async def set_template_image(
    db: DbSession,
    actor: CertEdit,
    storage: StorageDep,
    template_id: int,
    slot: CertSlot,
    file: Annotated[UploadFile, File()],
) -> CertificateTemplateRead:
    return await service.set_image(db, storage, actor, template_id, slot, file)


@templates.delete(
    "/{template_id}/images/{slot}",
    response_model=CertificateTemplateRead,
    summary="Remove the background or signature image",
)
async def remove_template_image(
    db: DbSession, actor: CertEdit, template_id: int, slot: CertSlot
) -> CertificateTemplateRead:
    return await service.remove_image(db, actor, template_id, slot)


@templates.get(
    "/{template_id}/preview.pdf",
    response_class=Response,
    responses=PDF,
    summary="PDF preview with sample data (nothing is issued)",
)
async def preview_template_pdf(
    db: DbSession, _: CertView, storage: StorageDep, template_id: int
) -> Response:
    content = await service.preview_pdf(db, storage, template_id)
    return pdf_response(content, f"certificate-preview-{template_id}.pdf")


# --- Issuing and the register ----------------------------------------------------------------

certificates = APIRouter(prefix="/certificates", tags=["certificates"])


@certificates.get(
    "/placeholders", response_model=list[CertificatePlaceholderRead], summary="Placeholder registry"
)
async def list_placeholders(_: CertDesign) -> list[CertificatePlaceholderRead]:
    return service.placeholder_list()


@certificates.get(
    "/student-options",
    response_model=Page[CertificateStudentOption],
    summary="Students of the academic year to print for (certificates / ID cards)",
)
async def student_options(
    db: DbSession,
    _: StudentPicker,
    year: AcademicYearDep,
    params: Params,
    class_section_id: Annotated[int | None, Query(ge=1)] = None,
) -> Page[CertificateStudentOption]:
    return await people.student_options(db, year.id, class_section_id, params)


@certificates.post(
    "/generate",
    response_class=Response,
    responses=PDF,
    summary="Issue certificates (one page per student, recorded with serial numbers)",
)
async def generate_certificates(
    db: DbSession,
    actor: CertGenerate,
    storage: StorageDep,
    year: AcademicYearDep,
    body: CertificateGenerate,
) -> Response:
    content, filename = await service.generate(db, storage, actor, year, body)
    return pdf_response(content, filename)


@certificates.get(
    "/issued", response_model=Page[CertificateIssueRead], summary="Issued certificates"
)
async def list_issued(
    db: DbSession,
    _: CertView,
    params: Params,
    template_id: Annotated[int | None, Query(ge=1)] = None,
    student_id: Annotated[int | None, Query(ge=1)] = None,
    issue_status: Annotated[CertificateIssueStatus | None, Query(alias="status")] = None,
) -> Page[CertificateIssueRead]:
    return await service.list_issues(
        db, params, template_id=template_id, student_id=student_id, status=issue_status
    )


@certificates.get(
    "/verify",
    response_model=CertificateIssueRead,
    summary="Look up an issued certificate by serial number (staff)",
)
async def verify_certificate(
    db: DbSession,
    _: CertView,
    serial_no: Annotated[str, Query(min_length=1, max_length=50)],
) -> CertificateIssueRead:
    return await service.verify(db, serial_no)


@certificates.get(
    "/issued/{issue_id}", response_model=CertificateIssueRead, summary="Issued certificate"
)
async def get_issued(db: DbSession, _: CertView, issue_id: int) -> CertificateIssueRead:
    return await service.get_issue(db, issue_id)


@certificates.get(
    "/issued/{issue_id}/pdf",
    response_class=Response,
    responses=PDF,
    summary="Re-print an issued certificate (same serial number)",
)
async def reprint_issued(
    db: DbSession, _: CertView, storage: StorageDep, issue_id: int
) -> Response:
    content, filename = await service.reprint(db, storage, issue_id)
    return pdf_response(content, filename)


@certificates.post(
    "/issued/{issue_id}/revoke",
    response_model=CertificateIssueRead,
    summary="Revoke an issued certificate",
)
async def revoke_issued(
    db: DbSession, actor: CertEdit, issue_id: int, body: CertificateRevoke
) -> CertificateIssueRead:
    return await service.revoke(db, actor, issue_id, body.reason)


public = APIRouter(prefix="/public/certificates", tags=["certificates"])


@public.post(
    "/verify",
    response_model=CertificatePublicVerifyRead,
    summary="Public verification: serial number + printed verification code (rate-limited)",
)
async def public_verify(
    db: DbSession, limiter: LimiterDep, body: CertificatePublicVerifyRequest
) -> CertificatePublicVerifyRead:
    ip = get_request_context().client_ip or "unknown"
    return await service.verify_public(db, limiter, ip, body)


# --- ID cards --------------------------------------------------------------------------------

cards = APIRouter(prefix="/id-cards", tags=["id-cards"])


@cards.get("/fields", response_model=IdCardFieldsRead, summary="Printable ID card fields")
async def card_fields(_: AnyIdCard) -> IdCardFieldsRead:
    return id_cards.field_registry()


@cards.get(
    "/staff-options", response_model=Page[IdCardStaffOption], summary="Staff to print ID cards for"
)
async def staff_options(
    db: DbSession,
    _: StaffCardGenerate,
    params: Params,
    department_id: Annotated[int | None, Query(ge=1)] = None,
    designation_id: Annotated[int | None, Query(ge=1)] = None,
    include_inactive: bool = False,
) -> Page[IdCardStaffOption]:
    return await people.staff_options(
        db,
        params,
        department_id=department_id,
        designation_id=designation_id,
        include_inactive=include_inactive,
    )


@cards.post(
    "/students/generate",
    response_class=Response,
    responses=PDF,
    summary="Student ID cards PDF (A4 sheets)",
)
async def generate_student_cards(
    db: DbSession,
    actor: StudentCardGenerate,
    storage: StorageDep,
    year: AcademicYearDep,
    body: IdCardGenerateStudents,
) -> Response:
    content = await id_cards.generate_students(
        db, storage, actor, year, body.template_id, body.student_ids
    )
    return pdf_response(content, f"student-id-cards-{body.template_id}.pdf")


@cards.post(
    "/staff/generate",
    response_class=Response,
    responses=PDF,
    summary="Staff ID cards PDF (A4 sheets)",
)
async def generate_staff_cards(
    db: DbSession, actor: StaffCardGenerate, storage: StorageDep, body: IdCardGenerateStaff
) -> Response:
    content = await id_cards.generate_staff(db, storage, actor, body.template_id, body.staff_ids)
    return pdf_response(content, f"staff-id-cards-{body.template_id}.pdf")


def _card_template_routes(kind: IdCardKind, resource: str, generate: str) -> APIRouter:
    """The same CRUD/image/preview routes for student and staff templates, each with its own
    permission resource (``student_id_card`` / ``staff_id_card``)."""
    sub = APIRouter(prefix=f"/id-cards/{kind.value}-templates", tags=["id-cards"])
    label = "student" if kind is IdCardKind.STUDENT else "staff"
    view: Dep = require_any_permission(f"{resource}:view", f"{generate}:view")
    add: Dep = require_permission(resource, "add")
    edit: Dep = require_permission(resource, "edit")
    delete: Dep = require_permission(resource, "delete")

    @sub.get("", response_model=Page[IdCardTemplateRead], summary=f"List {label} ID card templates")
    async def list_(
        db: DbSession,
        params: Params,
        is_active: Annotated[bool | None, Query()] = None,
        _: CurrentUser = Depends(view),
    ) -> Page[IdCardTemplateRead]:
        return await id_cards.list_templates(db, kind, params, is_active)

    @sub.post(
        "",
        response_model=IdCardTemplateRead,
        status_code=status.HTTP_201_CREATED,
        summary=f"Create a {label} ID card template",
    )
    async def create(
        db: DbSession, body: IdCardTemplateCreate, actor: CurrentUser = Depends(add)
    ) -> IdCardTemplateRead:
        return await id_cards.create_template(db, actor, kind, body)

    @sub.get(
        "/{template_id}",
        response_model=IdCardTemplateRead,
        summary=f"Get a {label} ID card template",
    )
    async def get(
        db: DbSession, template_id: int, _: CurrentUser = Depends(view)
    ) -> IdCardTemplateRead:
        return await id_cards.get_template(db, kind, template_id)

    @sub.patch(
        "/{template_id}",
        response_model=IdCardTemplateRead,
        summary=f"Update a {label} ID card template",
    )
    async def update(
        db: DbSession,
        template_id: int,
        body: IdCardTemplateUpdate,
        actor: CurrentUser = Depends(edit),
    ) -> IdCardTemplateRead:
        return await id_cards.update_template(db, actor, kind, template_id, body)

    @sub.delete(
        "/{template_id}",
        status_code=status.HTTP_204_NO_CONTENT,
        response_class=Response,
        summary=f"Delete a {label} ID card template",
    )
    async def delete_(
        db: DbSession, template_id: int, actor: CurrentUser = Depends(delete)
    ) -> Response:
        await id_cards.delete_template(db, actor, kind, template_id)
        return Response(status_code=status.HTTP_204_NO_CONTENT)

    @sub.put(
        "/{template_id}/images/{slot}",
        response_model=IdCardTemplateRead,
        summary=f"Upload a {label} ID card image (logo, signature, background)",
    )
    async def set_image(
        db: DbSession,
        storage: StorageDep,
        template_id: int,
        slot: CardSlot,
        file: Annotated[UploadFile, File()],
        actor: CurrentUser = Depends(edit),
    ) -> IdCardTemplateRead:
        return await id_cards.set_image(db, storage, actor, kind, template_id, slot, file)

    @sub.delete(
        "/{template_id}/images/{slot}",
        response_model=IdCardTemplateRead,
        summary=f"Remove a {label} ID card image",
    )
    async def remove_image(
        db: DbSession, template_id: int, slot: CardSlot, actor: CurrentUser = Depends(edit)
    ) -> IdCardTemplateRead:
        return await id_cards.remove_image(db, actor, kind, template_id, slot)

    @sub.get(
        "/{template_id}/preview.pdf",
        response_class=Response,
        responses=PDF,
        summary=f"{label.capitalize()} ID card PDF preview with sample data",
    )
    async def preview(
        db: DbSession, storage: StorageDep, template_id: int, _: CurrentUser = Depends(view)
    ) -> Response:
        content = await id_cards.preview_pdf(db, storage, kind, template_id)
        return pdf_response(content, f"{label}-id-card-preview-{template_id}.pdf")

    return sub


router.include_router(templates)
router.include_router(certificates)
router.include_router(public)
router.include_router(cards)
router.include_router(
    _card_template_routes(IdCardKind.STUDENT, "student_id_card", "generate_id_card")
)
router.include_router(
    _card_template_routes(IdCardKind.STAFF, "staff_id_card", "generate_staff_id_card")
)
