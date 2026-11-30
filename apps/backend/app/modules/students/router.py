from datetime import date
from typing import Annotated, Any

from fastapi import APIRouter, Depends, File, Form, Query, UploadFile, status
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
from app.modules.core_staff.models import Gender
from app.modules.students import enrollment_service, import_service, service
from app.modules.students.schemas import (
    BulkDisable,
    BulkIds,
    BulkResult,
    ChildBrief,
    Credential,
    CredentialsResult,
    DisableReasonCreate,
    DisableReasonUpdate,
    DisableRequest,
    DocumentRead,
    EnrollmentCreate,
    EnrollmentInfo,
    EnrollmentUpdate,
    GuardianLink,
    GuardianRead,
    GuardianUpdate,
    ImportReport,
    LoginsCreate,
    LookupCreate,
    LookupRead,
    LookupUpdate,
    PasswordResetRequest,
    PromotionPreview,
    PromotionRequest,
    PromotionResult,
    PromotionScope,
    StudentCreate,
    StudentCreated,
    StudentListItem,
    StudentRead,
    StudentSettingsRead,
    StudentSettingsUpdate,
    StudentStatusFilter,
    StudentUpdate,
    TimelineRead,
    TimelineUpdate,
)
from app.workers.queue import JobQueue, get_queue

router = APIRouter()
Params = Annotated[PageParams, Depends(page_params)]
StorageDep = Annotated[Storage, Depends(get_storage)]
QueueDep = Annotated[JobQueue, Depends(get_queue)]
NO_CONTENT = status.HTTP_204_NO_CONTENT


def _p(resource: str, action: str) -> Any:
    return Depends(require_permission(resource, action))


StudentView = Annotated[CurrentUser, _p("student", "view")]
StudentAdd = Annotated[CurrentUser, _p("student", "add")]
StudentEdit = Annotated[CurrentUser, _p("student", "edit")]
StudentDelete = Annotated[CurrentUser, _p("student", "delete")]
DisableEdit = Annotated[CurrentUser, _p("disable_student", "edit")]
TimelineView = Annotated[CurrentUser, _p("student_timeline", "view")]
TimelineAdd = Annotated[CurrentUser, _p("student_timeline", "add")]
TimelineEdit = Annotated[CurrentUser, _p("student_timeline", "edit")]
TimelineDelete = Annotated[CurrentUser, _p("student_timeline", "delete")]
ImportView = Annotated[CurrentUser, _p("student_import", "view")]
ImportAdd = Annotated[CurrentUser, _p("student_import", "add")]
PromoteView = Annotated[CurrentUser, _p("promote_student", "view")]
PromoteEdit = Annotated[CurrentUser, _p("promote_student", "edit")]
SettingsEdit = Annotated[CurrentUser, _p("general_setting", "edit")]
ListStudents = Annotated[
    CurrentUser, Depends(require_any_permission("student:view", "disable_student:view"))
]
SettingsView = Annotated[
    CurrentUser,
    Depends(require_any_permission("student:view", "student:add", "general_setting:view")),
]

# =========================================================================================
# /students
# =========================================================================================

students = APIRouter(prefix="/students", tags=["students"])


@students.get("", response_model=Page[StudentListItem], summary="Search students")
async def list_students(
    db: DbSession,
    current: ListStudents,
    year: AcademicYearDep,
    params: Params,
    status: Annotated[StudentStatusFilter, Query()] = StudentStatusFilter.ACTIVE,
    class_id: Annotated[int | None, Query(ge=1)] = None,
    section_id: Annotated[int | None, Query(ge=1)] = None,
    class_section_id: Annotated[int | None, Query(ge=1)] = None,
    category_id: Annotated[int | None, Query(ge=1)] = None,
    house_id: Annotated[int | None, Query(ge=1)] = None,
    gender: Annotated[Gender | None, Query()] = None,
    guardian_id: Annotated[int | None, Query(ge=1)] = None,
) -> Page[StudentListItem]:
    # Holders of only `disable_student:view` see the disabled list only.
    effective = status if current.has("student", "view") else StudentStatusFilter.DISABLED
    return await service.list_students(
        db,
        params,
        year,
        status=effective.value,
        class_id=class_id,
        section_id=section_id,
        class_section_id=class_section_id,
        category_id=category_id,
        house_id=house_id,
        gender=gender,
        guardian_id=guardian_id,
    )


@students.post("", response_model=StudentCreated, status_code=201, summary="Admit a student")
async def create_student(
    db: DbSession, actor: StudentAdd, year: AcademicYearDep, queue: QueueDep, body: StudentCreate
) -> StudentCreated:
    return await service.create_student(db, actor, year, body, queue)


# --- settings ---------------------------------------------------------------------------------


@students.get("/settings", response_model=StudentSettingsRead, summary="Admission-number settings")
async def get_settings(db: DbSession, _: SettingsView) -> StudentSettingsRead:
    return await service.read_settings(db)


@students.put(
    "/settings", response_model=StudentSettingsRead, summary="Update admission-number settings"
)
async def update_settings(
    db: DbSession, actor: SettingsEdit, body: StudentSettingsUpdate
) -> StudentSettingsRead:
    return await service.update_settings(db, actor, body)


# --- import -----------------------------------------------------------------------------------


@students.get(
    "/import/template",
    response_class=Response,
    responses={200: {"content": {"text/csv": {}}}},
    summary="CSV import template",
)
async def import_template(_: ImportView) -> Response:
    return Response(
        content=import_service.template_csv(),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": 'attachment; filename="student-import-template.csv"'},
    )


@students.post("/import/validate", response_model=ImportReport, summary="Validate a CSV (dry run)")
async def import_validate(
    db: DbSession,
    _: ImportAdd,
    year: AcademicYearDep,
    file: Annotated[UploadFile, File()],
    class_section_id: Annotated[int, Form(ge=1)],
) -> ImportReport:
    content = await file.read(import_service.MAX_BYTES + 1)
    return await import_service.validate_file(db, content, year, class_section_id)


@students.post("/import", response_model=ImportReport, summary="Import students from a CSV")
async def import_students(
    db: DbSession,
    actor: ImportAdd,
    year: AcademicYearDep,
    file: Annotated[UploadFile, File()],
    class_section_id: Annotated[int, Form(ge=1)],
    all_or_nothing: Annotated[bool, Form()] = True,
    create_logins: Annotated[bool, Form()] = False,
) -> ImportReport:
    content = await file.read(import_service.MAX_BYTES + 1)
    return await import_service.import_file(
        db,
        actor,
        content,
        year,
        class_section_id,
        all_or_nothing=all_or_nothing,
        create_logins=create_logins,
    )


# --- bulk -------------------------------------------------------------------------------------


@students.post("/bulk/delete", response_model=BulkResult, summary="Soft-delete students")
async def bulk_delete(db: DbSession, actor: StudentDelete, body: BulkIds) -> BulkResult:
    return await service.bulk_delete(db, actor, body)


@students.post("/bulk/disable", response_model=BulkResult, summary="Disable students")
async def bulk_disable(db: DbSession, actor: DisableEdit, body: BulkDisable) -> BulkResult:
    return await service.bulk_disable(db, actor, body)


# --- one student ------------------------------------------------------------------------------


@students.get("/{student_id}", response_model=StudentRead, summary="Student profile")
async def get_student(
    db: DbSession, _: StudentView, year: AcademicYearDep, student_id: int
) -> StudentRead:
    return await service.read_student(db, student_id, year)


@students.patch("/{student_id}", response_model=StudentRead, summary="Update a student")
async def update_student(
    db: DbSession, actor: StudentEdit, year: AcademicYearDep, student_id: int, body: StudentUpdate
) -> StudentRead:
    return await service.update_student(db, actor, student_id, year, body)


@students.delete("/{student_id}", status_code=NO_CONTENT, summary="Soft-delete a student")
async def delete_student(db: DbSession, actor: StudentDelete, student_id: int) -> None:
    await service.delete_student(db, actor, student_id)


@students.post("/{student_id}/disable", response_model=StudentRead, summary="Disable a student")
async def disable_student(
    db: DbSession, actor: DisableEdit, year: AcademicYearDep, student_id: int, body: DisableRequest
) -> StudentRead:
    return await service.disable_student(db, actor, student_id, year, body)


@students.post("/{student_id}/enable", response_model=StudentRead, summary="Re-enable a student")
async def enable_student(
    db: DbSession, actor: DisableEdit, year: AcademicYearDep, student_id: int
) -> StudentRead:
    return await service.enable_student(db, actor, student_id, year)


@students.post("/{student_id}/photo", response_model=StudentRead, summary="Upload the photo")
async def upload_photo(
    db: DbSession,
    actor: StudentEdit,
    storage: StorageDep,
    year: AcademicYearDep,
    student_id: int,
    file: Annotated[UploadFile, File()],
) -> StudentRead:
    return await service.upload_photo(db, storage, actor, student_id, year, file)


@students.delete("/{student_id}/photo", response_model=StudentRead, summary="Remove the photo")
async def remove_photo(
    db: DbSession, actor: StudentEdit, year: AcademicYearDep, student_id: int
) -> StudentRead:
    return await service.remove_photo(db, actor, student_id, year)


# guardians / siblings


@students.put(
    "/{student_id}/guardian",
    response_model=StudentRead,
    summary="Link to an existing family (sibling linking)",
)
async def link_guardian(
    db: DbSession, actor: StudentEdit, year: AcademicYearDep, student_id: int, body: GuardianLink
) -> StudentRead:
    return await service.link_guardian(db, actor, student_id, year, body.guardian_id)


@students.post(
    "/{student_id}/guardian/separate",
    response_model=StudentRead,
    summary="Unlink from siblings (copy the family into a new guardian record)",
)
async def separate_guardian(
    db: DbSession, actor: StudentEdit, year: AcademicYearDep, student_id: int
) -> StudentRead:
    return await service.separate_guardian(db, actor, student_id, year)


@students.get("/{student_id}/siblings", response_model=list[ChildBrief], summary="Siblings")
async def get_siblings(
    db: DbSession, _: StudentView, year: AcademicYearDep, student_id: int
) -> list[ChildBrief]:
    return await service.siblings(db, student_id, year)


# logins


@students.post(
    "/{student_id}/logins",
    response_model=CredentialsResult,
    summary="Create student/parent logins (passwords are shown once)",
)
async def create_logins(
    db: DbSession, actor: StudentEdit, queue: QueueDep, student_id: int, body: LoginsCreate
) -> CredentialsResult:
    credentials = await service.create_logins(
        db,
        actor,
        student_id,
        student_login=body.student,
        parent_login=body.parent,
        queue=queue if body.send_email else None,
    )
    return CredentialsResult(credentials=credentials)


@students.post(
    "/{student_id}/logins/reset-password",
    response_model=Credential,
    summary="Reset the student or parent password (shown once)",
)
async def reset_login_password(
    db: DbSession, actor: StudentEdit, queue: QueueDep, student_id: int, body: PasswordResetRequest
) -> Credential:
    return await service.reset_password(
        db, actor, student_id, body.target, queue if body.send_email else None
    )


# enrollments


@students.get(
    "/{student_id}/enrollments", response_model=list[EnrollmentInfo], summary="Enrollment history"
)
async def enrollment_history(
    db: DbSession, _: StudentView, student_id: int
) -> list[EnrollmentInfo]:
    return await enrollment_service.history(db, student_id)


# documents


@students.get(
    "/{student_id}/documents", response_model=list[DocumentRead], summary="Student documents"
)
async def list_documents(db: DbSession, _: StudentView, student_id: int) -> list[DocumentRead]:
    return await service.list_documents(db, student_id)


@students.post(
    "/{student_id}/documents",
    response_model=DocumentRead,
    status_code=201,
    summary="Upload a document",
)
async def add_document(
    db: DbSession,
    actor: StudentEdit,
    storage: StorageDep,
    student_id: int,
    title: Annotated[str, Form(min_length=1, max_length=200)],
    file: Annotated[UploadFile, File()],
) -> DocumentRead:
    return await service.add_document(db, storage, actor, student_id, title, file)


@students.delete(
    "/{student_id}/documents/{document_id}", status_code=NO_CONTENT, summary="Remove a document"
)
async def delete_document(
    db: DbSession, actor: StudentEdit, student_id: int, document_id: int
) -> None:
    await service.delete_document(db, actor, student_id, document_id)


# timeline


@students.get("/{student_id}/timeline", response_model=list[TimelineRead], summary="Timeline")
async def list_timeline(db: DbSession, _: TimelineView, student_id: int) -> list[TimelineRead]:
    return await service.list_timeline(db, student_id)


@students.post(
    "/{student_id}/timeline",
    response_model=TimelineRead,
    status_code=201,
    summary="Add a timeline entry (optional attachment)",
)
async def add_timeline(
    db: DbSession,
    actor: TimelineAdd,
    storage: StorageDep,
    student_id: int,
    title: Annotated[str, Form(min_length=1, max_length=200)],
    entry_date: Annotated[date, Form()],
    description: Annotated[str | None, Form(max_length=5000)] = None,
    is_visible_to_student: Annotated[bool, Form()] = False,
    file: Annotated[UploadFile | None, File()] = None,
) -> TimelineRead:
    return await service.add_timeline(
        db,
        storage,
        actor,
        student_id,
        title=title,
        entry_date=entry_date,
        description=description,
        is_visible_to_student=is_visible_to_student,
        upload=file,
    )


@students.patch(
    "/{student_id}/timeline/{entry_id}", response_model=TimelineRead, summary="Edit timeline entry"
)
async def update_timeline(
    db: DbSession, actor: TimelineEdit, student_id: int, entry_id: int, body: TimelineUpdate
) -> TimelineRead:
    return await service.update_timeline(db, actor, student_id, entry_id, body)


@students.delete(
    "/{student_id}/timeline/{entry_id}", status_code=NO_CONTENT, summary="Delete timeline entry"
)
async def delete_timeline(
    db: DbSession, actor: TimelineDelete, student_id: int, entry_id: int
) -> None:
    await service.delete_timeline(db, actor, student_id, entry_id)


# =========================================================================================
# /guardians
# =========================================================================================

guardians = APIRouter(prefix="/guardians", tags=["students"])


@guardians.get("", response_model=Page[GuardianRead], summary="Search families (sibling picker)")
async def list_guardians(
    db: DbSession, _: StudentView, year: AcademicYearDep, params: Params
) -> Page[GuardianRead]:
    return await service.list_guardians(db, params, year)


@guardians.get("/{guardian_id}", response_model=GuardianRead, summary="Guardian with children")
async def get_guardian(
    db: DbSession, _: StudentView, year: AcademicYearDep, guardian_id: int
) -> GuardianRead:
    return await service.guardian_read(
        db, await service.get_guardian_or_404(db, guardian_id), year.id
    )


@guardians.patch("/{guardian_id}", response_model=GuardianRead, summary="Update guardian details")
async def update_guardian(
    db: DbSession, actor: StudentEdit, year: AcademicYearDep, guardian_id: int, body: GuardianUpdate
) -> GuardianRead:
    return await service.update_guardian(db, actor, guardian_id, year, body)


# =========================================================================================
# /enrollments
# =========================================================================================

enrollments = APIRouter(prefix="/enrollments", tags=["students"])


@enrollments.post(
    "/promote/preview", response_model=PromotionPreview, summary="Preview a promotion"
)
async def promotion_preview(
    db: DbSession, _: PromoteView, body: PromotionScope
) -> PromotionPreview:
    return await enrollment_service.preview(db, body)


@enrollments.post(
    "/promote",
    response_model=PromotionResult,
    summary="Promote / repeat / leave (one transaction, idempotent)",
)
async def promote(db: DbSession, actor: PromoteEdit, body: PromotionRequest) -> PromotionResult:
    return await enrollment_service.promote(db, actor, body)


@enrollments.post(
    "", response_model=EnrollmentInfo, status_code=201, summary="Enroll a student in a year"
)
async def create_enrollment(
    db: DbSession, actor: StudentEdit, year: AcademicYearDep, body: EnrollmentCreate
) -> EnrollmentInfo:
    return await enrollment_service.create_enrollment(db, actor, year, body)


@enrollments.patch("/{enrollment_id}", response_model=EnrollmentInfo, summary="Edit enrollment")
async def update_enrollment(
    db: DbSession, actor: StudentEdit, enrollment_id: int, body: EnrollmentUpdate
) -> EnrollmentInfo:
    return await enrollment_service.update_enrollment(db, actor, enrollment_id, body)


@enrollments.delete(
    "/{enrollment_id}", status_code=NO_CONTENT, summary="Delete a mistaken, unused enrollment"
)
async def delete_enrollment(db: DbSession, actor: StudentDelete, enrollment_id: int) -> None:
    await enrollment_service.delete_enrollment(db, actor, enrollment_id)


# =========================================================================================
# Lookups
# =========================================================================================


def _lookup_router(
    prefix: str,
    entity: str,
    list_perms: tuple[str, ...],
    create_schema: type,
    update_schema: type,
) -> APIRouter:
    sub = APIRouter(prefix=prefix, tags=["students"])
    lister = Annotated[CurrentUser, Depends(require_any_permission(*list_perms))]
    adder = Annotated[CurrentUser, Depends(require_permission(entity, "add"))]
    editor = Annotated[CurrentUser, Depends(require_permission(entity, "edit"))]
    deleter = Annotated[CurrentUser, Depends(require_permission(entity, "delete"))]

    @sub.get("", response_model=Page[LookupRead], summary=f"List {prefix.strip('/')}")
    async def list_rows(
        db: DbSession,
        _: lister,  # type: ignore[valid-type]
        params: Params,
        is_active: Annotated[bool | None, Query()] = None,
    ) -> Page[LookupRead]:
        return await service.list_lookup(db, entity, params, is_active)

    @sub.post("", response_model=LookupRead, status_code=201, summary=f"Create ({entity})")
    async def create_row(db: DbSession, actor: adder, body: create_schema) -> LookupRead:  # type: ignore[valid-type]
        return await service.create_lookup(db, actor, entity, body)

    @sub.get("/{row_id}", response_model=LookupRead, summary=f"Get ({entity})")
    async def get_row(db: DbSession, _: lister, row_id: int) -> LookupRead:  # type: ignore[valid-type]
        return await service.read_lookup(db, entity, row_id)

    @sub.patch("/{row_id}", response_model=LookupRead, summary=f"Update ({entity})")
    async def update_row(
        db: DbSession,
        actor: editor,  # type: ignore[valid-type]
        row_id: int,
        body: update_schema,  # type: ignore[valid-type]
    ) -> LookupRead:
        return await service.update_lookup(db, actor, entity, row_id, body)

    @sub.delete("/{row_id}", status_code=NO_CONTENT, summary=f"Delete ({entity}) if unused")
    async def delete_row(db: DbSession, actor: deleter, row_id: int) -> None:  # type: ignore[valid-type]
        await service.delete_lookup(db, actor, entity, row_id)

    return sub


categories = _lookup_router(
    "/student-categories",
    "student_category",
    ("student_category:view", "student:view", "student:add", "student:edit"),
    LookupCreate,
    LookupUpdate,
)
houses = _lookup_router(
    "/student-houses",
    "student_house",
    ("student_house:view", "student:view", "student:add", "student:edit"),
    LookupCreate,
    LookupUpdate,
)
reasons = _lookup_router(
    "/disable-reasons",
    "disable_reason",
    ("disable_reason:view", "disable_student:view", "disable_student:edit"),
    DisableReasonCreate,
    DisableReasonUpdate,
)

for _sub in (students, guardians, enrollments, categories, houses, reasons):
    router.include_router(_sub)
