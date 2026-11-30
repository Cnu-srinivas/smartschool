"""Portal endpoints: a student takes their own assigned exams; a parent can follow their
children's exams and published results. Gated by the ``online_examination`` module and portal
feature; ownership is checked on every call."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, File, Response, UploadFile, status

from app.core.deps import CurrentUser, DbSession, require_portal_user
from app.core.pagination import Page, PageParams, page_params
from app.core.storage import Storage, get_storage
from app.modules.online_exams import attempt_service
from app.modules.online_exams.schemas import (
    OnlineExamFileRef,
    PortalOnlineAnswerSave,
    PortalOnlineAnswerSaved,
    PortalOnlineAttemptPaper,
    PortalOnlineAttemptSubmitted,
    PortalOnlineExam,
    PortalOnlineExamDetail,
    PortalOnlineExamResult,
)

router = APIRouter(prefix="/portal/students/{student_id}/online-exams", tags=["portal"])
Portal = Annotated[CurrentUser, Depends(require_portal_user())]
Params = Annotated[PageParams, Depends(page_params)]
StorageDep = Annotated[Storage, Depends(get_storage)]


@router.get("", response_model=Page[PortalOnlineExam], summary="My online exams")
async def list_exams(
    db: DbSession, current: Portal, student_id: int, params: Params
) -> Page[PortalOnlineExam]:
    return await attempt_service.portal_list(db, current, student_id, params)


@router.get(
    "/{exam_id}",
    response_model=PortalOnlineExamDetail,
    summary="An online exam: instructions, window, attempts used",
)
async def exam_detail(
    db: DbSession, current: Portal, student_id: int, exam_id: int
) -> PortalOnlineExamDetail:
    return await attempt_service.portal_detail(db, current, student_id, exam_id)


@router.post(
    "/{exam_id}/attempts",
    response_model=PortalOnlineAttemptPaper,
    status_code=status.HTTP_201_CREATED,
    responses={200: {"description": "An attempt was already in progress (resumed)"}},
    summary="Start an attempt (students only); resumes the open attempt if there is one",
)
async def start_attempt(
    db: DbSession, current: Portal, response: Response, student_id: int, exam_id: int
) -> PortalOnlineAttemptPaper:
    paper, created = await attempt_service.start_attempt(db, current, student_id, exam_id)
    if not created:
        response.status_code = status.HTTP_200_OK
    return paper


@router.get(
    "/{exam_id}/attempts/{attempt_id}",
    response_model=PortalOnlineAttemptPaper,
    summary="The question paper of my attempt (no correct answers) with my saved answers",
)
async def attempt_paper(
    db: DbSession, current: Portal, student_id: int, exam_id: int, attempt_id: int
) -> PortalOnlineAttemptPaper:
    return await attempt_service.attempt_paper(db, current, student_id, exam_id, attempt_id)


@router.put(
    "/{exam_id}/attempts/{attempt_id}/answers/{item_id}",
    response_model=PortalOnlineAnswerSaved,
    summary="Autosave one answer (idempotent upsert)",
)
async def save_answer(
    db: DbSession,
    current: Portal,
    student_id: int,
    exam_id: int,
    attempt_id: int,
    item_id: int,
    body: PortalOnlineAnswerSave,
) -> PortalOnlineAnswerSaved:
    return await attempt_service.save_answer(
        db, current, student_id, exam_id, attempt_id, item_id, body
    )


@router.post(
    "/{exam_id}/attempts/{attempt_id}/attachments",
    response_model=OnlineExamFileRef,
    status_code=status.HTTP_201_CREATED,
    summary="Upload a file for a descriptive answer (validated: pdf, images, doc/docx, txt)",
)
async def upload_attachment(
    db: DbSession,
    current: Portal,
    storage: StorageDep,
    student_id: int,
    exam_id: int,
    attempt_id: int,
    file: Annotated[UploadFile, File()],
) -> OnlineExamFileRef:
    return await attempt_service.upload_answer_file(
        db, storage, current, student_id, exam_id, attempt_id, file
    )


@router.post(
    "/{exam_id}/attempts/{attempt_id}/submit",
    response_model=PortalOnlineAttemptSubmitted,
    summary="Submit my attempt (graded on the server; idempotent)",
)
async def submit_attempt(
    db: DbSession, current: Portal, student_id: int, exam_id: int, attempt_id: int
) -> PortalOnlineAttemptSubmitted:
    return await attempt_service.submit_attempt(db, current, student_id, exam_id, attempt_id)


@router.get(
    "/{exam_id}/result",
    response_model=PortalOnlineExamResult,
    summary="Published result with a per-question review",
)
async def exam_result(
    db: DbSession, current: Portal, student_id: int, exam_id: int
) -> PortalOnlineExamResult:
    return await attempt_service.portal_result(db, current, student_id, exam_id)
