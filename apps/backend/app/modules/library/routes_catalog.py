"""Books, copies and the CSV import."""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Depends, File, Form, Query, UploadFile, status
from fastapi.responses import Response

from app.core.deps import CurrentUser, DbSession, require_any_permission, require_permission
from app.core.pagination import Page, PageParams, page_params
from app.modules.library import catalog
from app.modules.library.schemas import (
    LibraryBookCreate,
    LibraryBookDetail,
    LibraryBookImportReport,
    LibraryBookRead,
    LibraryBookUpdate,
    LibraryCopiesCreate,
    LibraryCopyLookup,
    LibraryCopyRead,
    LibraryCopyUpdate,
)

router = APIRouter(prefix="/library", tags=["library"])
Params = Annotated[PageParams, Depends(page_params)]
_CSV: dict[int | str, dict[str, Any]] = {200: {"content": {"text/csv": {}}}}


def perm(resource: str, action: str) -> Any:
    return Annotated[CurrentUser, Depends(require_permission(resource, action))]


P_book_add = perm("book", "add")
P_book_delete = perm("book", "delete")
P_book_edit = perm("book", "edit")
P_book_view = perm("book", "view")
P_book_import_add = perm("book_import", "add")
P_book_import_view = perm("book_import", "view")


@router.get("/books", response_model=Page[LibraryBookRead], summary="List books (catalogue)")
async def list_books(
    db: DbSession,
    _: P_book_view,
    params: Params,
    subject: Annotated[str | None, Query(max_length=100)] = None,
    is_active: bool | None = None,
    available_only: bool = False,
) -> Page[LibraryBookRead]:
    return await catalog.list_books(
        db, params, subject=subject, is_active=is_active, available_only=available_only
    )


@router.get("/books/subjects", response_model=list[str], summary="Distinct book subjects")
async def list_subjects(db: DbSession, _: P_book_view) -> list[str]:
    return await catalog.subjects(db)


@router.get(
    "/books/import/template",
    response_class=Response,
    responses=_CSV,
    summary="Sample CSV for the book import",
)
async def import_template(_: P_book_import_view) -> Response:
    content = catalog.import_template()
    return Response(
        content="﻿" + content,
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": 'attachment; filename="library-book-import.csv"'},
    )


@router.post(
    "/books/import",
    response_model=LibraryBookImportReport,
    summary="Import books from CSV (all-or-nothing, with a validation report)",
)
async def import_books(
    db: DbSession,
    actor: P_book_import_add,
    file: Annotated[UploadFile, File()],
    dry_run: Annotated[bool, Form()] = False,
) -> LibraryBookImportReport:
    return await catalog.import_books(db, actor, file, dry_run=dry_run)


@router.post(
    "/books",
    response_model=LibraryBookDetail,
    status_code=status.HTTP_201_CREATED,
    summary="Add a book (optionally with copies)",
)
async def create_book(
    db: DbSession, actor: P_book_add, body: LibraryBookCreate
) -> LibraryBookDetail:
    return await catalog.create_book(db, actor, body)


@router.get("/books/{book_id}", response_model=LibraryBookDetail, summary="Book with its copies")
async def get_book(db: DbSession, _: P_book_view, book_id: int) -> LibraryBookDetail:
    return await catalog.get_book_detail(db, book_id)


@router.patch("/books/{book_id}", response_model=LibraryBookDetail, summary="Edit a book")
async def update_book(
    db: DbSession, actor: P_book_edit, book_id: int, body: LibraryBookUpdate
) -> LibraryBookDetail:
    return await catalog.update_book(db, actor, book_id, body)


@router.delete(
    "/books/{book_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Delete a book (refused while a copy is on loan)",
)
async def delete_book(db: DbSession, actor: P_book_delete, book_id: int) -> None:
    await catalog.delete_book(db, actor, book_id)


@router.post(
    "/books/{book_id}/copies",
    response_model=list[LibraryCopyRead],
    status_code=status.HTTP_201_CREATED,
    summary="Add copies (accession numbers given or generated)",
)
async def add_copies(
    db: DbSession, actor: P_book_add, book_id: int, body: LibraryCopiesCreate
) -> list[LibraryCopyRead]:
    return await catalog.add_copies(db, actor, book_id, body)


@router.get(
    "/copies/lookup",
    response_model=LibraryCopyLookup,
    summary="Find a copy by accession number or barcode",
)
async def lookup_copy(
    db: DbSession,
    _: Annotated[
        CurrentUser, Depends(require_any_permission("book_issue_return:view", "book:view"))
    ],
    code: Annotated[str, Query(min_length=1, max_length=64)],
) -> LibraryCopyLookup:
    return await catalog.lookup_copy(db, code)


@router.patch("/copies/{copy_id}", response_model=LibraryCopyRead, summary="Edit a copy")
async def update_copy(
    db: DbSession, actor: P_book_edit, copy_id: int, body: LibraryCopyUpdate
) -> LibraryCopyRead:
    return await catalog.update_copy(db, actor, copy_id, body)


@router.delete(
    "/copies/{copy_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Delete a copy without loan history",
)
async def delete_copy(db: DbSession, actor: P_book_delete, copy_id: int) -> None:
    await catalog.delete_copy(db, actor, copy_id)
