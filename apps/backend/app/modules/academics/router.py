from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Query, status

from app.core.deps import (
    AcademicYearDep,
    CurrentUser,
    DbSession,
    require_any_permission,
    require_permission,
    require_staff_user,
)
from app.core.errors import NotFound
from app.core.pagination import Page, PageParams, page_params
from app.modules.academics import service
from app.modules.academics.schemas import (
    ClassCreate,
    ClassRead,
    ClassSectionOption,
    ClassTeacherCreate,
    ClassTeacherRead,
    ClassUpdate,
    SectionCreate,
    SectionRead,
    SectionUpdate,
    StaffOption,
    SubjectCreate,
    SubjectGroupCreate,
    SubjectGroupRead,
    SubjectGroupUpdate,
    SubjectRead,
    SubjectUpdate,
    TimetableRead,
    TimetableSave,
)
from app.modules.core_academics.models import SubjectType

router = APIRouter()
Params = Annotated[PageParams, Depends(page_params)]
NO_CONTENT = status.HTTP_204_NO_CONTENT

ClassAdd = Annotated[CurrentUser, Depends(require_permission("class", "add"))]
ClassDelete = Annotated[CurrentUser, Depends(require_permission("class", "delete"))]
ClassEdit = Annotated[CurrentUser, Depends(require_permission("class", "edit"))]
ClassView = Annotated[CurrentUser, Depends(require_permission("class", "view"))]
ClassTeacherAdd = Annotated[CurrentUser, Depends(require_permission("class_teacher", "add"))]
ClassTeacherDelete = Annotated[CurrentUser, Depends(require_permission("class_teacher", "delete"))]
ClassTeacherView = Annotated[CurrentUser, Depends(require_permission("class_teacher", "view"))]
ClassTimetableEdit = Annotated[CurrentUser, Depends(require_permission("class_timetable", "edit"))]
ClassTimetableView = Annotated[CurrentUser, Depends(require_permission("class_timetable", "view"))]
SectionAdd = Annotated[CurrentUser, Depends(require_permission("section", "add"))]
SectionDelete = Annotated[CurrentUser, Depends(require_permission("section", "delete"))]
SectionEdit = Annotated[CurrentUser, Depends(require_permission("section", "edit"))]
SectionView = Annotated[CurrentUser, Depends(require_permission("section", "view"))]
SubjectAdd = Annotated[CurrentUser, Depends(require_permission("subject", "add"))]
SubjectDelete = Annotated[CurrentUser, Depends(require_permission("subject", "delete"))]
SubjectEdit = Annotated[CurrentUser, Depends(require_permission("subject", "edit"))]
SubjectView = Annotated[CurrentUser, Depends(require_permission("subject", "view"))]
SubjectGroupAdd = Annotated[CurrentUser, Depends(require_permission("subject_group", "add"))]
SubjectGroupDelete = Annotated[CurrentUser, Depends(require_permission("subject_group", "delete"))]
SubjectGroupEdit = Annotated[CurrentUser, Depends(require_permission("subject_group", "edit"))]
SubjectGroupView = Annotated[CurrentUser, Depends(require_permission("subject_group", "view"))]
TeacherTimetableView = Annotated[
    CurrentUser, Depends(require_permission("teacher_timetable", "view"))
]


# --- Classes ---------------------------------------------------------------------------------

classes = APIRouter(prefix="/classes", tags=["academics"])


@classes.get("", response_model=Page[ClassRead], summary="List classes with their sections")
async def list_classes(
    db: DbSession,
    _: ClassView,
    params: Params,
    is_active: Annotated[bool | None, Query()] = None,
) -> Page[ClassRead]:
    return await service.list_classes(db, params, is_active)


@classes.post("", response_model=ClassRead, status_code=201, summary="Create a class")
async def create_class(db: DbSession, actor: ClassAdd, body: ClassCreate) -> ClassRead:
    return await service.create_class(db, actor, body)


@classes.get("/{class_id}", response_model=ClassRead, summary="Get a class")
async def get_class(db: DbSession, _: ClassView, class_id: int) -> ClassRead:
    return await service.read_class(db, class_id)


@classes.patch("/{class_id}", response_model=ClassRead, summary="Update a class / its sections")
async def update_class(
    db: DbSession, actor: ClassEdit, class_id: int, body: ClassUpdate
) -> ClassRead:
    return await service.update_class(db, actor, class_id, body)


@classes.delete("/{class_id}", status_code=NO_CONTENT, summary="Delete an unused class")
async def delete_class(db: DbSession, actor: ClassDelete, class_id: int) -> None:
    await service.delete_class(db, actor, class_id)


# --- Sections --------------------------------------------------------------------------------

sections = APIRouter(prefix="/sections", tags=["academics"])


@sections.get("", response_model=Page[SectionRead], summary="List sections")
async def list_sections(
    db: DbSession,
    _: SectionView,
    params: Params,
    is_active: Annotated[bool | None, Query()] = None,
) -> Page[SectionRead]:
    return await service.list_sections(db, params, is_active)


@sections.post("", response_model=SectionRead, status_code=201, summary="Create a section")
async def create_section(db: DbSession, actor: SectionAdd, body: SectionCreate) -> SectionRead:
    return await service.create_section(db, actor, body)


@sections.get("/{section_id}", response_model=SectionRead, summary="Get a section")
async def get_section(db: DbSession, _: SectionView, section_id: int) -> SectionRead:
    return SectionRead.model_validate(await service.get_section_or_404(db, section_id))


@sections.patch("/{section_id}", response_model=SectionRead, summary="Update a section")
async def update_section(
    db: DbSession, actor: SectionEdit, section_id: int, body: SectionUpdate
) -> SectionRead:
    return await service.update_section(db, actor, section_id, body)


@sections.delete("/{section_id}", status_code=NO_CONTENT, summary="Delete an unused section")
async def delete_section(db: DbSession, actor: SectionDelete, section_id: int) -> None:
    await service.delete_section(db, actor, section_id)


# --- Class-section lookup (reference data for every staff screen) ---------------------------

lookups = APIRouter(tags=["academics"])


@lookups.get(
    "/class-sections",
    response_model=Page[ClassSectionOption],
    summary="Class-section options (any staff user; used by pickers in every module)",
)
async def list_class_sections(
    db: DbSession,
    _: Annotated[CurrentUser, Depends(require_staff_user())],
    params: Params,
    class_id: Annotated[int | None, Query(ge=1)] = None,
    is_active: Annotated[bool | None, Query()] = None,
) -> Page[ClassSectionOption]:
    return await service.list_class_sections(db, params, class_id, is_active)


StaffPickers = Annotated[
    CurrentUser,
    Depends(
        require_any_permission(
            "class_teacher:view",
            "class_teacher:add",
            "class_timetable:view",
            "class_timetable:edit",
            "teacher_timetable:view",
        )
    ),
]


@lookups.get(
    "/academics/staff-options",
    response_model=Page[StaffOption],
    summary="Staff picker for class teachers and timetables",
)
async def staff_options(
    db: DbSession,
    _: StaffPickers,
    params: Params,
    include_inactive: Annotated[bool, Query()] = False,
) -> Page[StaffOption]:
    return await service.list_staff_options(db, params, include_inactive)


# --- Subjects --------------------------------------------------------------------------------

subjects = APIRouter(prefix="/subjects", tags=["academics"])


@subjects.get("", response_model=Page[SubjectRead], summary="List subjects")
async def list_subjects(
    db: DbSession,
    _: SubjectView,
    params: Params,
    type: Annotated[SubjectType | None, Query()] = None,
    is_active: Annotated[bool | None, Query()] = None,
) -> Page[SubjectRead]:
    return await service.list_subjects(db, params, type, is_active)


@subjects.post("", response_model=SubjectRead, status_code=201, summary="Create a subject")
async def create_subject(db: DbSession, actor: SubjectAdd, body: SubjectCreate) -> SubjectRead:
    return await service.create_subject(db, actor, body)


@subjects.get("/{subject_id}", response_model=SubjectRead, summary="Get a subject")
async def get_subject(db: DbSession, _: SubjectView, subject_id: int) -> SubjectRead:
    return SubjectRead.model_validate(await service.get_subject_or_404(db, subject_id))


@subjects.patch("/{subject_id}", response_model=SubjectRead, summary="Update a subject")
async def update_subject(
    db: DbSession, actor: SubjectEdit, subject_id: int, body: SubjectUpdate
) -> SubjectRead:
    return await service.update_subject(db, actor, subject_id, body)


@subjects.delete("/{subject_id}", status_code=NO_CONTENT, summary="Delete an unused subject")
async def delete_subject(db: DbSession, actor: SubjectDelete, subject_id: int) -> None:
    await service.delete_subject(db, actor, subject_id)


# --- Subject groups --------------------------------------------------------------------------

groups = APIRouter(prefix="/subject-groups", tags=["academics"])


@groups.get("", response_model=Page[SubjectGroupRead], summary="List subject groups of a year")
async def list_subject_groups(
    db: DbSession,
    _: SubjectGroupView,
    year: AcademicYearDep,
    params: Params,
    class_section_id: Annotated[int | None, Query(ge=1)] = None,
) -> Page[SubjectGroupRead]:
    return await service.list_subject_groups(db, params, year, class_section_id)


@groups.post("", response_model=SubjectGroupRead, status_code=201, summary="Create subject group")
async def create_subject_group(
    db: DbSession,
    actor: SubjectGroupAdd,
    year: AcademicYearDep,
    body: SubjectGroupCreate,
) -> SubjectGroupRead:
    return await service.create_subject_group(db, actor, year, body)


@groups.get("/{group_id}", response_model=SubjectGroupRead, summary="Get a subject group")
async def get_subject_group(db: DbSession, _: SubjectGroupView, group_id: int) -> SubjectGroupRead:
    return await service.read_subject_group(db, group_id)


@groups.patch("/{group_id}", response_model=SubjectGroupRead, summary="Update a subject group")
async def update_subject_group(
    db: DbSession, actor: SubjectGroupEdit, group_id: int, body: SubjectGroupUpdate
) -> SubjectGroupRead:
    return await service.update_subject_group(db, actor, group_id, body)


@groups.delete("/{group_id}", status_code=NO_CONTENT, summary="Delete a subject group")
async def delete_subject_group(db: DbSession, actor: SubjectGroupDelete, group_id: int) -> None:
    await service.delete_subject_group(db, actor, group_id)


# --- Class teachers --------------------------------------------------------------------------

teachers = APIRouter(prefix="/class-teachers", tags=["academics"])


@teachers.get("", response_model=Page[ClassTeacherRead], summary="Class teachers of a year")
async def list_class_teachers(
    db: DbSession,
    _: ClassTeacherView,
    year: AcademicYearDep,
    params: Params,
    class_section_id: Annotated[int | None, Query(ge=1)] = None,
    staff_id: Annotated[int | None, Query(ge=1)] = None,
) -> Page[ClassTeacherRead]:
    return await service.list_class_teachers(db, params, year, class_section_id, staff_id)


@teachers.post("", response_model=ClassTeacherRead, status_code=201, summary="Assign a teacher")
async def create_class_teacher(
    db: DbSession,
    actor: ClassTeacherAdd,
    year: AcademicYearDep,
    body: ClassTeacherCreate,
) -> ClassTeacherRead:
    return await service.create_class_teacher(db, actor, year, body)


@teachers.delete("/{row_id}", status_code=NO_CONTENT, summary="Remove a class teacher")
async def delete_class_teacher(db: DbSession, actor: ClassTeacherDelete, row_id: int) -> None:
    await service.delete_class_teacher(db, actor, row_id)


# --- Timetable -------------------------------------------------------------------------------

timetables = APIRouter(prefix="/timetables", tags=["academics"])


@timetables.get(
    "/class/{class_section_id}", response_model=TimetableRead, summary="Class timetable (week)"
)
async def get_class_timetable(
    db: DbSession, _: ClassTimetableView, year: AcademicYearDep, class_section_id: int
) -> TimetableRead:
    return await service.read_class_timetable(db, year, class_section_id)


@timetables.get(
    "/class/{class_section_id}/subjects",
    response_model=list[SubjectRead],
    summary="Subjects that can be scheduled for a class-section",
)
async def get_class_timetable_subjects(
    db: DbSession, _: ClassTimetableView, year: AcademicYearDep, class_section_id: int
) -> list[SubjectRead]:
    return await service.class_timetable_subjects(db, year, class_section_id)


@timetables.put(
    "/class/{class_section_id}",
    response_model=TimetableRead,
    summary="Replace a class timetable (validated: overlaps, teacher/room double-booking)",
)
async def save_class_timetable(
    db: DbSession,
    actor: ClassTimetableEdit,
    year: AcademicYearDep,
    class_section_id: int,
    body: TimetableSave,
) -> TimetableRead:
    return await service.save_class_timetable(db, actor, year, class_section_id, body)


@timetables.get("/teacher/me", response_model=TimetableRead, summary="My teaching timetable")
async def my_timetable(
    db: DbSession, current: TeacherTimetableView, year: AcademicYearDep
) -> TimetableRead:
    if current.user.staff_id is None:
        raise NotFound("Your account is not linked to a staff member")
    return await service.read_teacher_timetable(db, year, current.user.staff_id)


@timetables.get(
    "/teacher/{staff_id}", response_model=TimetableRead, summary="A teacher's timetable (week)"
)
async def teacher_timetable(
    db: DbSession, _: TeacherTimetableView, year: AcademicYearDep, staff_id: int
) -> TimetableRead:
    return await service.read_teacher_timetable(db, year, staff_id)


for _sub in (classes, sections, lookups, subjects, groups, teachers, timetables):
    router.include_router(_sub)
