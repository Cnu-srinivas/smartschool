"""Catalogue: books, physical copies (accession numbers / barcodes) and the CSV import."""

from __future__ import annotations

import csv
import io
import re
import uuid
from datetime import date
from decimal import Decimal, InvalidOperation
from typing import Any

from fastapi import UploadFile
from pydantic import ValidationError
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import audit
from app.core.deps import CurrentUser
from app.core.errors import Conflict, NotFound, ValidationFailed
from app.core.pagination import Page, PageParams, apply_sort, paginate
from app.core.storage import read_upload
from app.modules.library import repository as repo
from app.modules.library.common import PersonColumns
from app.modules.library.models import (
    LibraryBook,
    LibraryBookCopy,
    LibraryCopyStatus,
    LibraryLoan,
    LibraryMember,
)
from app.modules.library.schemas import (
    LibraryBookCreate,
    LibraryBookDetail,
    LibraryBookImportReport,
    LibraryBookRead,
    LibraryBookUpdate,
    LibraryCatalogBook,
    LibraryCopiesCreate,
    LibraryCopyLoanBrief,
    LibraryCopyLookup,
    LibraryCopyRead,
    LibraryCopyUpdate,
    LibraryImportRowError,
)

BOOK_FIELDS = (
    "title", "author", "publisher", "isbn", "subject", "rack_no", "price", "acquired_on",
    "description", "is_active",
)  # fmt: skip
AUTO_ACCESSION_PREFIX = "A"


def _sortable(counts: Any) -> dict[str, Any]:
    return {
        "title": func.lower(LibraryBook.title),
        "author": func.lower(LibraryBook.author),
        "subject": func.lower(LibraryBook.subject),
        "publisher": func.lower(LibraryBook.publisher),
        "acquired_on": LibraryBook.acquired_on,
        "created_at": LibraryBook.created_at,
        "available_copies": func.coalesce(counts.c.available, 0),
        "total_copies": func.coalesce(counts.c.total, 0),
    }


def _book_read(book: LibraryBook, total: int, available: int, issued: int) -> LibraryBookRead:
    read = LibraryBookRead.model_validate(book)
    read.total_copies, read.available_copies, read.issued_copies = (
        int(total),
        int(available),
        int(issued),
    )
    return read


async def list_books(
    db: AsyncSession,
    params: PageParams,
    *,
    subject: str | None = None,
    is_active: bool | None = None,
    available_only: bool = False,
) -> Page[LibraryBookRead]:
    stmt, counts = repo.books_stmt(
        params.search, subject=subject, is_active=is_active, available_only=available_only
    )
    stmt = apply_sort(stmt, params.sort or "title", _sortable(counts), [LibraryBook.id])
    rows, total = await paginate(db, stmt, params, scalars=False)
    return Page[LibraryBookRead](
        items=[_book_read(*row) for row in rows], total=total, page=params.page, size=params.size
    )


async def list_catalog(
    db: AsyncSession, params: PageParams, *, subject: str | None, available_only: bool
) -> Page[LibraryCatalogBook]:
    """Portal catalogue: active titles and their availability only."""
    stmt, counts = repo.books_stmt(
        params.search, subject=subject, is_active=True, available_only=available_only
    )
    stmt = apply_sort(stmt, params.sort or "title", _sortable(counts), [LibraryBook.id])
    rows, total = await paginate(db, stmt, params, scalars=False)
    items = [
        LibraryCatalogBook(
            id=book.id,
            title=book.title,
            author=book.author,
            publisher=book.publisher,
            isbn=book.isbn,
            subject=book.subject,
            rack_no=book.rack_no,
            total_copies=int(total_copies),
            available_copies=int(available),
        )
        for book, total_copies, available, _issued in rows
    ]
    return Page[LibraryCatalogBook](items=items, total=total, page=params.page, size=params.size)


async def subjects(db: AsyncSession) -> list[str]:
    stmt = (
        select(LibraryBook.subject)
        .where(LibraryBook.deleted_at.is_(None), LibraryBook.subject.is_not(None))
        .distinct()
        .order_by(LibraryBook.subject)
    )
    return [s for s in (await db.execute(stmt)).scalars() if s]


async def get_book_or_404(db: AsyncSession, book_id: int) -> LibraryBook:
    book = await repo.get_book(db, book_id)
    if book is None:
        raise NotFound("Book not found")
    return book


async def _copy_reads(db: AsyncSession, copies: list[LibraryBookCopy]) -> list[LibraryCopyRead]:
    ids = [c.id for c in copies]
    history = await repo.copy_ids_with_history(db, ids)
    open_loans = await repo.open_loans_for_copies(db, ids)
    briefs: dict[int, LibraryCopyLoanBrief] = {}
    if open_loans:
        stmt = repo.members_stmt(None).where(
            LibraryMember.id.in_({loan.member_id for loan in open_loans.values()})
        )
        members = {row[0].id: row for row in (await db.execute(stmt)).all()}
        for copy_id, loan in open_loans.items():
            row = members.get(loan.member_id)
            if row is None:  # pragma: no cover - the FK guarantees the member exists
                continue
            briefs[copy_id] = LibraryCopyLoanBrief(
                loan_id=loan.id,
                member_id=loan.member_id,
                member_name=PersonColumns(row[1:]).full_name,
                card_no=row[0].card_no,
                issued_on=loan.issued_on,
                due_on=loan.due_on,
            )
    out = []
    for copy in copies:
        read = LibraryCopyRead.model_validate(copy)
        read.has_history = copy.id in history
        read.current_loan = briefs.get(copy.id)
        out.append(read)
    return out


async def get_book_detail(db: AsyncSession, book_id: int) -> LibraryBookDetail:
    book = await get_book_or_404(db, book_id)
    total, available, issued = await repo.book_counts(db, book.id)
    detail = LibraryBookDetail.model_validate(book)
    detail.total_copies, detail.available_copies, detail.issued_copies = total, available, issued
    detail.copies = await _copy_reads(db, await repo.copies_of(db, book.id))
    return detail


async def _check_isbn(db: AsyncSession, isbn: str | None, exclude_id: int | None = None) -> None:
    if isbn and await repo.isbn_taken(db, isbn, exclude_id):
        raise Conflict(
            "Another book already has this ISBN",
            code="isbn_taken",
            details={"isbn": "Another book already has this ISBN"},
        )


async def _check_accessions(db: AsyncSession, values: list[str]) -> None:
    taken = await repo.accession_taken(db, values)
    if taken:
        raise Conflict(
            "Accession number already in use",
            code="accession_taken",
            details={"accession_numbers": sorted(taken)},
        )


async def _auto_accession(db: AsyncSession, copy: LibraryBookCopy) -> str:
    """``A000123`` from the copy id; a suffix keeps it unique next to manual numbers."""
    base = f"{AUTO_ACCESSION_PREFIX}{copy.id:06d}"
    candidate, n = base, 1
    while await repo.accession_taken(db, [candidate]):
        n += 1
        candidate = f"{base}-{n}"
    return candidate


async def _create_copies(
    db: AsyncSession,
    book: LibraryBook,
    *,
    count: int,
    accession_numbers: list[str] | None,
    barcode: str | None = None,
    acquired_on: date | None = None,
    price: Decimal | None = None,
    note: str | None = None,
) -> list[LibraryBookCopy]:
    """Adds copies (flushes). Placeholder accession numbers are replaced from the id."""
    copies: list[LibraryBookCopy] = []
    numbers = accession_numbers or []
    for index in range(count):
        manual = numbers[index] if index < len(numbers) else None
        copy = LibraryBookCopy(
            book_id=book.id,
            accession_no=manual or f"tmp-{uuid.uuid4().hex}",
            barcode=barcode,
            status=LibraryCopyStatus.AVAILABLE,
            acquired_on=acquired_on or book.acquired_on,
            price=price,
            note=note,
        )
        db.add(copy)
        copies.append(copy)
    await db.flush()
    for copy, manual in zip(copies, numbers + [None] * (count - len(numbers)), strict=True):
        if manual is None:
            copy.accession_no = await _auto_accession(db, copy)
    await db.flush()
    return copies


async def create_book(
    db: AsyncSession, actor: CurrentUser, data: LibraryBookCreate
) -> LibraryBookDetail:
    await _check_isbn(db, data.isbn)
    numbers = data.accession_numbers or []
    if numbers:
        if len({n.lower() for n in numbers}) != len(numbers):
            raise ValidationFailed(
                "Accession numbers must be unique", details={"accession_numbers": numbers}
            )
        await _check_accessions(db, numbers)
    book = LibraryBook(**data.model_dump(include=set(BOOK_FIELDS)))
    db.add(book)
    await db.flush()
    count = len(numbers) or data.copy_count
    copies = await _create_copies(db, book, count=count, accession_numbers=numbers or None)
    await audit.record(
        db,
        actor,
        "create",
        "library_book",
        book.id,
        {**data.model_dump(include=set(BOOK_FIELDS)), "copies": [c.accession_no for c in copies]},
    )
    await db.commit()
    return await get_book_detail(db, book.id)


async def update_book(
    db: AsyncSession, actor: CurrentUser, book_id: int, data: LibraryBookUpdate
) -> LibraryBookDetail:
    book = await get_book_or_404(db, book_id)
    changes = data.model_dump(exclude_unset=True)
    if "title" in changes and not changes["title"]:
        raise ValidationFailed("The title is required", details={"title": "Required"})
    if changes.get("isbn"):
        await _check_isbn(db, changes["isbn"], book.id)
    before = audit.snapshot(book, changes)
    for key, value in changes.items():
        setattr(book, key, value)
    await audit.record(
        db,
        actor,
        "update",
        "library_book",
        book.id,
        audit.diff(before, audit.snapshot(book, changes)),
    )
    await db.commit()
    return await get_book_detail(db, book.id)


async def delete_book(db: AsyncSession, actor: CurrentUser, book_id: int) -> None:
    """Soft delete (loan history keeps pointing at it); refused while a copy is on loan."""
    book = await get_book_or_404(db, book_id)
    if await repo.book_has_open_loans(db, book.id):
        raise Conflict("Copies of this book are on loan; return them first", code="book_on_loan")
    book.soft_delete()
    await audit.record(db, actor, "delete", "library_book", book.id, {"title": book.title})
    await db.commit()


# --- Copies -----------------------------------------------------------------------------------


async def add_copies(
    db: AsyncSession, actor: CurrentUser, book_id: int, data: LibraryCopiesCreate
) -> list[LibraryCopyRead]:
    book = await get_book_or_404(db, book_id)
    numbers = data.accession_numbers or []
    if numbers:
        await _check_accessions(db, numbers)
    if data.barcode and await repo.barcode_taken(db, data.barcode):
        raise Conflict(
            "Barcode already in use", code="barcode_taken", details={"barcode": "Already in use"}
        )
    copies = await _create_copies(
        db,
        book,
        count=data.count,
        accession_numbers=numbers or None,
        barcode=data.barcode,
        acquired_on=data.acquired_on,
        price=data.price,
        note=data.note,
    )
    await audit.record(
        db,
        actor,
        "add_copies",
        "library_book",
        book.id,
        {"copies": [c.accession_no for c in copies]},
    )
    await db.commit()
    return await _copy_reads(db, copies)


async def _get_copy_or_404(db: AsyncSession, copy_id: int) -> LibraryBookCopy:
    copy = await db.get(LibraryBookCopy, copy_id)
    if copy is None or await repo.get_book(db, copy.book_id) is None:
        raise NotFound("Copy not found")
    return copy


async def update_copy(
    db: AsyncSession, actor: CurrentUser, copy_id: int, data: LibraryCopyUpdate
) -> LibraryCopyRead:
    await _get_copy_or_404(db, copy_id)
    copy = await repo.lock_copy(db, copy_id)
    assert copy is not None  # noqa: S101 - just loaded
    changes = data.model_dump(exclude_unset=True)
    if "accession_no" in changes:
        if not changes["accession_no"]:
            raise ValidationFailed("The accession number is required")
        if changes["accession_no"].lower() != copy.accession_no.lower():
            await _check_accessions(db, [changes["accession_no"]])
    if changes.get("barcode"):
        if await repo.barcode_taken(db, changes["barcode"], copy.id):
            raise Conflict("Barcode already in use", code="barcode_taken")
    elif "barcode" in changes:
        changes["barcode"] = None
    if "status" in changes:
        if changes["status"] is None:
            changes.pop("status")
        else:
            if copy.status is LibraryCopyStatus.ISSUED:
                raise Conflict(
                    "This copy is on loan; use return or lost on the loan instead",
                    code="copy_on_loan",
                )
            changes["status"] = LibraryCopyStatus(changes["status"])
    before = audit.snapshot(copy, changes)
    for key, value in changes.items():
        setattr(copy, key, value)
    await audit.record(
        db,
        actor,
        "update",
        "library_book_copy",
        copy.id,
        audit.diff(before, audit.snapshot(copy, changes)),
    )
    await db.commit()
    return (await _copy_reads(db, [copy]))[0]


async def delete_copy(db: AsyncSession, actor: CurrentUser, copy_id: int) -> None:
    """Hard delete of a copy entered by mistake; refused once it has loan history."""
    copy = await _get_copy_or_404(db, copy_id)
    if await repo.copy_has_loans(db, copy.id):
        raise Conflict(
            "This copy has loan history; mark it withdrawn instead", code="copy_has_history"
        )
    accession, book_id = copy.accession_no, copy.book_id
    try:
        async with db.begin_nested():
            await db.delete(copy)
            await db.flush()
    except IntegrityError as exc:  # pragma: no cover - a loan raced the check
        raise Conflict("This copy is in use", code="in_use") from exc
    await audit.record(
        db, actor, "delete", "library_book_copy", copy_id, {"accession_no": accession,
                                                             "book_id": book_id}
    )  # fmt: skip
    await db.commit()


async def lookup_copy(db: AsyncSession, code: str) -> LibraryCopyLookup:
    copy = await repo.find_copy_by_code(db, code)
    book = await repo.get_book(db, copy.book_id) if copy else None
    if copy is None or book is None:
        raise NotFound("No copy has this accession number or barcode")
    return LibraryCopyLookup(
        copy_id=copy.id,
        accession_no=copy.accession_no,
        barcode=copy.barcode,
        status=copy.status,
        book_id=book.id,
        book_title=book.title,
        author=book.author,
        rack_no=book.rack_no,
        book_active=book.is_active,
    )


async def copies_for_loans(
    db: AsyncSession, loans: list[LibraryLoan]
) -> dict[int, LibraryBookCopy]:
    ids = {loan.copy_id for loan in loans}
    if not ids:
        return {}
    stmt = select(LibraryBookCopy).where(LibraryBookCopy.id.in_(ids))
    return {c.id: c for c in (await db.execute(stmt)).scalars()}


# --- CSV import -------------------------------------------------------------------------------

IMPORT_COLUMNS = (
    "title", "author", "publisher", "isbn", "subject", "rack_no", "price", "acquired_on",
    "description", "copies", "accession_numbers",
)  # fmt: skip
REQUIRED_IMPORT = ("title",)
MAX_IMPORT_ROWS = 2000
MAX_IMPORT_BYTES = 2 * 1024 * 1024
_ISBN_RE = re.compile(r"^[0-9Xx][0-9Xx\- ]{9,19}$")
_CODE_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9/_.\- ]{0,49}$")


def import_template() -> str:
    out = io.StringIO()
    writer = csv.writer(out)
    writer.writerow(IMPORT_COLUMNS)
    writer.writerow(
        [
            "Introduction to Physics", "R. Feynman", "Basic Books", "978-0465023820", "Physics",
            "R-12", "450.00", "2025-06-01", "Classic lectures", "2", "PHY-001;PHY-002",
        ]
    )  # fmt: skip
    writer.writerow(
        ["Mathematics Grade 5", "S. Rao", "Oxford", "", "Mathematics", "R-3", "", "", "", "3", ""]
    )
    return out.getvalue()


def _parse_row(values: dict[str, str], err: Any) -> dict[str, Any]:
    record: dict[str, Any] = {}
    for key, value in values.items():
        if not value:
            continue
        if key == "price":
            try:
                amount = Decimal(value.replace(",", ""))
                if amount < 0 or amount.as_tuple().exponent < -2:  # type: ignore[operator]
                    raise InvalidOperation
                record[key] = amount
            except InvalidOperation:
                err(key, "Enter a non-negative amount with at most 2 decimals")
        elif key == "acquired_on":
            try:
                record[key] = date.fromisoformat(value)
            except ValueError:
                err(key, "Use the YYYY-MM-DD date format")
        elif key == "isbn":
            if _ISBN_RE.match(value):
                record[key] = value
            else:
                err(key, "Invalid ISBN")
        elif key == "copies":
            if value.isdigit() and 0 <= int(value) <= 200:
                record["copy_count"] = int(value)
            else:
                err(key, "Enter a whole number of copies between 0 and 200")
        elif key == "accession_numbers":
            numbers = [n.strip() for n in value.split(";") if n.strip()]
            bad = [n for n in numbers if not _CODE_RE.match(n)]
            if bad:
                err(key, f"Invalid accession number(s): {', '.join(bad[:5])}")
            else:
                record["accession_numbers"] = numbers
        else:
            record[key] = value
    return record


async def import_books(
    db: AsyncSession, actor: CurrentUser, upload: UploadFile, *, dry_run: bool
) -> LibraryBookImportReport:
    """All-or-nothing import with a per-row validation report. Headers are matched against
    a fixed column list (never used as column names) and every row is validated."""
    if not (upload.filename or "").lower().endswith(".csv"):
        raise ValidationFailed(
            "Upload a .csv file", code="file_rejected", details={"file": "Upload a .csv file"}
        )
    raw = await read_upload(upload, MAX_IMPORT_BYTES)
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
    reader.fieldnames = headers
    errors = [
        LibraryImportRowError(row=1, field=h, message="Unknown column (ignored)")
        for h in headers
        if h and h not in IMPORT_COLUMNS
    ]
    parsed: list[dict[str, Any]] = []
    fatal = 0
    total = 0
    seen_isbn: set[str] = set()
    seen_accession: set[str] = set()
    for index, row in enumerate(reader, start=2):
        values = {k: (v or "").strip() for k, v in row.items() if k in IMPORT_COLUMNS}
        if not any(values.values()):
            continue
        total += 1
        if total > MAX_IMPORT_ROWS:
            raise ValidationFailed(f"At most {MAX_IMPORT_ROWS} rows per import", code="invalid_csv")
        row_errors: list[LibraryImportRowError] = []

        def err(
            field: str | None,
            message: str,
            _row: int = index,
            _errs: list[LibraryImportRowError] = row_errors,
        ) -> None:
            _errs.append(LibraryImportRowError(row=_row, field=field, message=message))

        record = _parse_row(values, err)
        if not values.get("title"):
            err("title", "Required")
        numbers: list[str] = record.get("accession_numbers") or []
        if numbers and record.get("copy_count") not in (None, len(numbers)):
            err("copies", "Must match the number of accession numbers")
        try:
            LibraryBookCreate.model_validate(
                {k: v for k, v in record.items() if k in LibraryBookCreate.model_fields}
            )
        except ValidationError as exc:
            for e in exc.errors():
                err(".".join(str(p) for p in e["loc"]) or None, e["msg"])
        isbn = record.get("isbn")
        if isbn:
            if isbn.lower() in seen_isbn:
                err("isbn", "Duplicate ISBN in the file")
            elif await repo.isbn_taken(db, isbn):
                err("isbn", "A book with this ISBN already exists")
            seen_isbn.add(isbn.lower())
        if numbers:
            dupes = [n for n in numbers if n.lower() in seen_accession]
            if dupes or len({n.lower() for n in numbers}) != len(numbers):
                err("accession_numbers", "Duplicate accession number in the file")
            taken = await repo.accession_taken(db, numbers)
            if taken:
                err("accession_numbers", f"Already in use: {', '.join(sorted(taken)[:5])}")
            seen_accession.update(n.lower() for n in numbers)
        if row_errors:
            fatal += 1
            errors.extend(row_errors)
        else:
            parsed.append(record)

    report = LibraryBookImportReport(
        dry_run=dry_run,
        total_rows=total,
        valid_rows=len(parsed),
        created=0,
        copies_created=0,
        errors=errors,
    )
    if dry_run or fatal or not parsed:
        return report
    created: list[int] = []
    copies_created = 0
    for record in parsed:
        numbers = record.pop("accession_numbers", None) or []
        count = len(numbers) or record.pop("copy_count", 0)
        record.pop("copy_count", None)
        book = LibraryBook(**{k: v for k, v in record.items() if k in BOOK_FIELDS})
        db.add(book)
        await db.flush()
        copies = await _create_copies(db, book, count=count, accession_numbers=numbers or None)
        copies_created += len(copies)
        created.append(book.id)
    await audit.record(
        db,
        actor,
        "import",
        "library_book",
        None,
        {"created": len(created), "copies": copies_created, "ids": created},
    )
    await db.commit()
    report.created = len(created)
    report.copies_created = copies_created
    report.created_ids = created
    return report
