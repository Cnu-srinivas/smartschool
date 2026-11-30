"""Student information reports (JSON, or CSV with ``?format=csv``)."""

from dataclasses import replace
from datetime import date
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, Query
from fastapi.responses import Response

from app.core.deps import AcademicYearDep, CurrentUser, DbSession, require_permission
from app.core.errors import ValidationFailed
from app.core.pagination import Page, PageParams, page_params
from app.modules.admissions.models import AdmissionStatus
from app.modules.core_staff.models import Gender
from app.modules.student_reports import service
from app.modules.student_reports.schemas import (
    StudentClassSubjectRow,
    StudentGenderRatioReport,
    StudentGuardianReportRow,
    StudentHistoryRow,
    StudentLoginReportRow,
    StudentOnlineAdmissionPage,
    StudentProfilePage,
    StudentReportPage,
    StudentSiblingRow,
    StudentTeacherRatioReport,
)
from app.modules.student_reports.service import StudentFilters

router = APIRouter(prefix="/reports/students", tags=["student-reports"])
Params = Annotated[PageParams, Depends(page_params)]
Format = Annotated[Literal["json", "csv"], Query(alias="format")]
CSV: dict[int | str, dict[str, Any]] = {200: {"content": {"text/csv": {}}}}


def _key(resource: str) -> Any:
    return Annotated[CurrentUser, Depends(require_permission(resource, "view"))]


def csv_response(content: str, name: str) -> Response:
    return Response(
        content,
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{name}.csv"'},
    )


def filters(
    class_id: int | None = None,
    section_id: int | None = None,
    class_section_id: int | None = None,
    category_id: int | None = None,
    house_id: int | None = None,
    gender: Gender | None = None,
    status: Literal["active", "disabled", "all"] = "active",
    is_rte: bool | None = None,
) -> StudentFilters:
    return StudentFilters(
        class_id=class_id,
        section_id=section_id,
        class_section_id=class_section_id,
        category_id=category_id,
        house_id=house_id,
        gender=gender,
        status=status,
        is_rte=is_rte,
    )


Filters = Annotated[StudentFilters, Depends(filters)]


def _params(params: PageParams, fmt: str) -> PageParams:
    return service.export_params(params) if fmt == "csv" else params


@router.get(
    "/students",
    response_model=StudentReportPage,
    responses=CSV,
    summary="Student report (class, section, category, gender, status, RTE)",
)
async def student_report(
    db: DbSession,
    _: _key("student_report"),
    year: AcademicYearDep,
    params: Params,
    f: Filters,
    fmt: Format = "json",
) -> StudentReportPage | Response:
    report = await service.student_report(db, year, _params(params, fmt), f)
    if fmt == "csv":
        return csv_response(service.student_report_csv(report), "student-report")
    return report


@router.get(
    "/guardians",
    response_model=Page[StudentGuardianReportRow],
    responses=CSV,
    summary="Guardian report",
)
async def guardian_report(
    db: DbSession,
    _: _key("guardian_report"),
    year: AcademicYearDep,
    params: Params,
    f: Filters,
    fmt: Format = "json",
) -> Page[StudentGuardianReportRow] | Response:
    report = await service.guardian_report(db, year, _params(params, fmt), f)
    if fmt == "csv":
        return csv_response(service.guardian_report_csv(report), "guardian-report")
    return report


@router.get(
    "/history",
    response_model=Page[StudentHistoryRow],
    responses=CSV,
    summary="Student history: enrollments across academic years",
)
async def student_history(
    db: DbSession,
    _: _key("student_history"),
    year: AcademicYearDep,
    params: Params,
    f: Filters,
    admission_year: Annotated[int | None, Query(ge=1900, le=2200)] = None,
    fmt: Format = "json",
) -> Page[StudentHistoryRow] | Response:
    report = await service.student_history(db, year, _params(params, fmt), f, admission_year)
    if fmt == "csv":
        return csv_response(service.student_history_csv(report), "student-history")
    return report


@router.get(
    "/login-credentials",
    response_model=Page[StudentLoginReportRow],
    responses=CSV,
    summary="Student and parent logins (username, status, last login; never passwords)",
)
async def login_report(
    db: DbSession,
    _: _key("student_login_credential_report"),
    year: AcademicYearDep,
    params: Params,
    f: Filters,
    fmt: Format = "json",
) -> Page[StudentLoginReportRow] | Response:
    report = await service.login_report(db, year, _params(params, fmt), f)
    if fmt == "csv":
        return csv_response(service.login_report_csv(report), "login-credentials")
    return report


@router.get(
    "/class-subjects",
    response_model=Page[StudentClassSubjectRow],
    responses=CSV,
    summary="Subjects and teachers per class-section",
)
async def class_subject_report(
    db: DbSession,
    _: _key("class_subject_report"),
    year: AcademicYearDep,
    params: Params,
    class_id: int | None = None,
    class_section_id: int | None = None,
    fmt: Format = "json",
) -> Page[StudentClassSubjectRow] | Response:
    report = await service.class_subject_report(
        db, year, _params(params, fmt), class_id, class_section_id
    )
    if fmt == "csv":
        return csv_response(service.class_subject_csv(report), "class-subjects")
    return report


@router.get(
    "/admissions",
    response_model=StudentReportPage,
    responses=CSV,
    summary="Students admitted in a date range",
)
async def admission_report(
    db: DbSession,
    _: _key("admission_report"),
    year: AcademicYearDep,
    params: Params,
    f: Filters,
    date_from: date | None = None,
    date_to: date | None = None,
    fmt: Format = "json",
) -> StudentReportPage | Response:
    if date_from and date_to and date_from > date_to:
        raise ValidationFailed("date_from must be on or before date_to")
    scoped = replace(f, admitted_from=date_from, admitted_to=date_to)
    report = await service.student_report(db, year, _params(params, fmt), scoped)
    if fmt == "csv":
        return csv_response(service.student_report_csv(report), "admission-report")
    return report


@router.get(
    "/siblings",
    response_model=Page[StudentSiblingRow],
    responses=CSV,
    summary="Families with more than one student",
)
async def sibling_report(
    db: DbSession,
    _: _key("sibling_report"),
    year: AcademicYearDep,
    params: Params,
    f: Filters,
    fmt: Format = "json",
) -> Page[StudentSiblingRow] | Response:
    report = await service.sibling_report(db, year, _params(params, fmt), f)
    if fmt == "csv":
        return csv_response(service.sibling_csv(report), "sibling-report")
    return report


@router.get(
    "/profiles",
    response_model=StudentProfilePage,
    responses=CSV,
    summary="Printable student profiles (fields follow System Fields)",
)
async def profile_report(
    db: DbSession,
    _: _key("student_profile"),
    year: AcademicYearDep,
    params: Params,
    f: Filters,
    fmt: Format = "json",
) -> StudentProfilePage | Response:
    report = await service.profile_report(db, year, _params(params, fmt), f)
    if fmt == "csv":
        return csv_response(service.profile_csv(report), "student-profiles")
    return report


@router.get(
    "/gender-ratio",
    response_model=StudentGenderRatioReport,
    responses=CSV,
    summary="Boys / girls per class-section",
)
async def gender_ratio(
    db: DbSession,
    _: _key("student_gender_ratio_report"),
    year: AcademicYearDep,
    fmt: Format = "json",
) -> StudentGenderRatioReport | Response:
    report = await service.gender_ratio_report(db, year)
    if fmt == "csv":
        return csv_response(service.gender_ratio_csv(report), "gender-ratio")
    return report


@router.get(
    "/teacher-ratio",
    response_model=StudentTeacherRatioReport,
    responses=CSV,
    summary="Students per teacher per class-section",
)
async def teacher_ratio(
    db: DbSession,
    _: _key("student_teacher_ratio_report"),
    year: AcademicYearDep,
    fmt: Format = "json",
) -> StudentTeacherRatioReport | Response:
    report = await service.teacher_ratio_report(db, year)
    if fmt == "csv":
        return csv_response(service.teacher_ratio_csv(report), "teacher-ratio")
    return report


@router.get(
    "/online-admissions",
    response_model=StudentOnlineAdmissionPage,
    responses=CSV,
    summary="Online admission applications (status counts included)",
)
async def online_admission_report(
    db: DbSession,
    _: _key("online_admission_report"),
    year: AcademicYearDep,
    params: Params,
    class_section_id: int | None = None,
    status: AdmissionStatus | None = None,
    date_from: date | None = None,
    date_to: date | None = None,
    fmt: Format = "json",
) -> StudentOnlineAdmissionPage | Response:
    if date_from and date_to and date_from > date_to:
        raise ValidationFailed("date_from must be on or before date_to")
    report = await service.online_admission_report(
        db,
        year,
        _params(params, fmt),
        class_section_id=class_section_id,
        status=status,
        submitted_from=date_from,
        submitted_to=date_to,
    )
    if fmt == "csv":
        return csv_response(service.online_admission_csv(report), "online-admissions")
    return report
