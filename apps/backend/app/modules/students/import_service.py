"""CSV bulk import of students (legacy ``Student::import`` with its bugs fixed, docs/20 §4).

- Columns are matched **by header name** (not position); unknown headers are rejected.
- Every row is validated with the same rules as the admission form; the report lists every
  problem with its line number and column (legacy showed only the last row's status).
- Duplicates are detected inside the file and against the database (admission numbers,
  roll numbers in the target class-section/year, student emails).
- Categories and houses are given **by name**; siblings by ``sibling_admission_no``.
- ``all_or_nothing`` (default) imports nothing when any row is invalid; otherwise valid rows
  are imported and invalid rows reported. Either way the import is one transaction.
- Admission numbers are generated under the settings row lock (no stale-id duplicates).
"""

from __future__ import annotations

import csv
import io
from datetime import date
from typing import Any

from pydantic import (
    BaseModel,
    ConfigDict,
    EmailStr,
    Field,
    ValidationError,
    ValidationInfo,
    field_validator,
)
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import audit
from app.core.deps import CurrentUser
from app.core.errors import ValidationFailed
from app.modules.academic_years.models import AcademicYear
from app.modules.core_staff.models import Gender
from app.modules.core_students.models import (
    BloodGroup,
    Enrollment,
    Guardian,
    GuardianRelation,
    Student,
    StudentGuardian,
)
from app.modules.students import accounts
from app.modules.students import repository as repo
from app.modules.students.models import StudentCategory, StudentHouse
from app.modules.students.schemas import (
    ADMISSION_NO_PATTERN,
    Credential,
    ImportReport,
    ImportRowError,
    NamedRef,
)
from app.modules.students.service import (
    auto_admission_enabled,
    next_admission_no,
    validate_class_section,
)

MAX_BYTES = 2 * 1024 * 1024
MAX_ROWS = 1000
PHONE = r"^[0-9+()\-. ]{3,30}$"

STUDENT_COLUMNS = (
    "admission_no", "roll_no", "first_name", "middle_name", "last_name", "gender",
    "date_of_birth", "admission_date", "blood_group", "religion", "caste", "category", "house",
    "mobile_no", "email", "current_address", "permanent_address", "city", "state",
    "postal_code", "national_id_no", "local_id_no", "is_rte", "previous_school", "note",
)  # fmt: skip
GUARDIAN_COLUMNS = (
    "father_name", "father_phone", "father_occupation", "mother_name", "mother_phone",
    "mother_occupation", "guardian_is", "guardian_name", "guardian_relation", "guardian_phone",
    "guardian_email", "guardian_occupation", "guardian_address",
)  # fmt: skip
COLUMNS = (*STUDENT_COLUMNS, *GUARDIAN_COLUMNS, "sibling_admission_no")
REQUIRED_COLUMNS = ("first_name", "gender", "date_of_birth")
EXAMPLE_ROW = {
    "admission_no": "",
    "roll_no": "1",
    "first_name": "Asha",
    "last_name": "Verma",
    "gender": "female",
    "date_of_birth": "2015-06-01",
    "admission_date": "2025-04-01",
    "blood_group": "O+",
    "category": "General",
    "mobile_no": "+911234567890",
    "is_rte": "no",
    "father_name": "Ravi Verma",
    "father_phone": "+911234567891",
    "guardian_is": "father",
    "guardian_name": "Ravi Verma",
    "guardian_relation": "Father",
    "guardian_phone": "+911234567891",
    "guardian_email": "ravi@example.com",
}
TRUE = {"yes", "y", "true", "1"}
FALSE = {"no", "n", "false", "0"}


def template_csv() -> str:
    buffer = io.StringIO()
    writer = csv.DictWriter(buffer, fieldnames=COLUMNS, lineterminator="\n")
    writer.writeheader()
    writer.writerow({c: EXAMPLE_ROW.get(c, "") for c in COLUMNS})
    return buffer.getvalue()


class ImportRow(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="ignore")

    admission_no: str | None = Field(default=None, pattern=ADMISSION_NO_PATTERN)
    roll_no: str | None = Field(default=None, max_length=20)
    first_name: str = Field(min_length=1, max_length=100)
    middle_name: str | None = Field(default=None, max_length=100)
    last_name: str | None = Field(default=None, max_length=100)
    gender: Gender
    date_of_birth: date
    admission_date: date | None = None
    blood_group: BloodGroup | None = None
    religion: str | None = Field(default=None, max_length=50)
    caste: str | None = Field(default=None, max_length=50)
    category: str | None = Field(default=None, max_length=100)
    house: str | None = Field(default=None, max_length=100)
    mobile_no: str | None = Field(default=None, pattern=PHONE)
    email: EmailStr | None = None
    current_address: str | None = Field(default=None, max_length=2000)
    permanent_address: str | None = Field(default=None, max_length=2000)
    city: str | None = Field(default=None, max_length=100)
    state: str | None = Field(default=None, max_length=100)
    postal_code: str | None = Field(default=None, max_length=20)
    national_id_no: str | None = Field(default=None, max_length=50)
    local_id_no: str | None = Field(default=None, max_length=50)
    is_rte: bool = False
    previous_school: str | None = Field(default=None, max_length=2000)
    note: str | None = Field(default=None, max_length=5000)
    father_name: str | None = Field(default=None, max_length=150)
    father_phone: str | None = Field(default=None, pattern=PHONE)
    father_occupation: str | None = Field(default=None, max_length=150)
    mother_name: str | None = Field(default=None, max_length=150)
    mother_phone: str | None = Field(default=None, pattern=PHONE)
    mother_occupation: str | None = Field(default=None, max_length=150)
    guardian_is: GuardianRelation = GuardianRelation.FATHER
    guardian_name: str | None = Field(default=None, max_length=150)
    guardian_relation: str | None = Field(default=None, max_length=50)
    guardian_phone: str | None = Field(default=None, pattern=PHONE)
    guardian_email: EmailStr | None = None
    guardian_occupation: str | None = Field(default=None, max_length=150)
    guardian_address: str | None = Field(default=None, max_length=2000)
    sibling_admission_no: str | None = Field(default=None, max_length=50)

    @field_validator("*", mode="before")
    @classmethod
    def _normalise(cls, value: Any, info: ValidationInfo) -> Any:
        if isinstance(value, str):
            value = value.strip()
            if value == "":
                value = None
        name = info.field_name
        if name == "is_rte":
            if value is None:
                return False
            text = str(value).lower()
            if text in TRUE:
                return True
            if text in FALSE:
                return False
            raise ValueError("use yes or no")
        if name == "guardian_is" and value is None:
            return GuardianRelation.FATHER
        if name in ("gender", "guardian_is") and isinstance(value, str):
            return value.lower()
        return value

    @field_validator("date_of_birth")
    @classmethod
    def _past(cls, value: date) -> date:
        if value >= date.today():
            raise ValueError("must be in the past")
        return value


class _Parsed(BaseModel):
    line: int
    row: ImportRow


def _read_csv(content: bytes) -> tuple[list[str], list[dict[str, str]]]:
    if len(content) > MAX_BYTES:
        raise ValidationFailed(
            f"The file is larger than {MAX_BYTES // 1024 // 1024} MB", code="file_rejected"
        )
    try:
        text = content.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise ValidationFailed(
            "The file must be a UTF-8 encoded CSV", code="file_rejected"
        ) from exc
    reader = csv.reader(io.StringIO(text))
    try:
        rows = list(reader)
    except csv.Error as exc:
        raise ValidationFailed(f"Malformed CSV: {exc}", code="file_rejected") from exc
    if not rows or not any(cell.strip() for cell in rows[0]):
        raise ValidationFailed("The file is empty (a header row is required)", code="file_rejected")
    header = [h.strip().lower() for h in rows[0]]
    unknown = [h for h in header if h and h not in COLUMNS]
    missing = [c for c in REQUIRED_COLUMNS if c not in header]
    duplicated = sorted({h for h in header if h and header.count(h) > 1})
    if unknown or missing or duplicated:
        raise ValidationFailed(
            "The header row does not match the template",
            code="invalid_header",
            details={"unknown": unknown, "missing": missing, "duplicated": duplicated},
        )
    data_rows = rows[1:]
    if len(data_rows) > MAX_ROWS:
        raise ValidationFailed(f"At most {MAX_ROWS} rows per file", code="file_rejected")
    records: list[dict[str, str]] = []
    for cells in data_rows:
        if not any(c.strip() for c in cells):
            records.append({})
            continue
        records.append({h: (cells[i] if i < len(cells) else "") for i, h in enumerate(header) if h})
        if len(cells) > len(header):
            records[-1]["__extra__"] = "1"
    return header, records


async def _analyse(
    db: AsyncSession, content: bytes, year: AcademicYear, class_section_id: int
) -> tuple[list[_Parsed], list[ImportRowError], int, dict[str, Any]]:
    cs = await validate_class_section(db, class_section_id)
    _, records = _read_csv(content)
    errors: list[ImportRowError] = []
    parsed: list[_Parsed] = []
    categories = await repo.lookup_by_names(db, StudentCategory)
    houses = await repo.lookup_by_names(db, StudentHouse)
    auto = await auto_admission_enabled(db)
    taken_rolls = await repo.roll_nos_in(db, year.id, cs.id)
    total = 0
    for index, record in enumerate(records):
        line = index + 2
        if not record:
            continue
        total += 1
        if record.pop("__extra__", None):
            errors.append(ImportRowError(row=line, column=None, message="Too many columns"))
            continue
        try:
            row = ImportRow.model_validate(record)
        except ValidationError as exc:
            for err in exc.errors():
                column = str(err["loc"][0]) if err["loc"] else None
                message = str(err["msg"]).removeprefix("Value error, ")
                errors.append(ImportRowError(row=line, column=column, message=message))
            continue
        row_errors: list[ImportRowError] = []
        if not row.admission_no and not auto:
            row_errors.append(
                ImportRowError(
                    row=line, column="admission_no", message="Required (automatic numbering is off)"
                )
            )
        if row.category and row.category.lower() not in categories:
            row_errors.append(
                ImportRowError(
                    row=line, column="category", message=f"Unknown category '{row.category}'"
                )
            )
        if row.house and row.house.lower() not in houses:
            row_errors.append(
                ImportRowError(row=line, column="house", message=f"Unknown house '{row.house}'")
            )
        if not row.sibling_admission_no and not (
            row.guardian_name or row.father_name or row.mother_name
        ):
            row_errors.append(
                ImportRowError(
                    row=line,
                    column="guardian_name",
                    message="Enter the guardian, father or mother name (or sibling_admission_no)",
                )
            )
        errors.extend(row_errors)
        if not row_errors:
            parsed.append(_Parsed(line=line, row=row))

    # Cross-row and database duplicates.
    valid: list[_Parsed] = []
    seen_adm: dict[str, int] = {}
    seen_email: dict[str, int] = {}
    seen_roll: dict[str, int] = {}
    existing_adm = await repo.existing_admission_nos(
        db, [p.row.admission_no for p in parsed if p.row.admission_no]
    )
    file_adm = {p.row.admission_no.lower() for p in parsed if p.row.admission_no}
    for item in parsed:
        row, line = item.row, item.line
        problems: list[ImportRowError] = []
        if row.admission_no:
            key = row.admission_no.lower()
            if key in existing_adm:
                problems.append(
                    ImportRowError(row=line, column="admission_no", message="Already exists")
                )
            elif key in seen_adm:
                problems.append(
                    ImportRowError(
                        row=line,
                        column="admission_no",
                        message=f"Duplicate of line {seen_adm[key]}",
                    )
                )
            seen_adm.setdefault(key, line)
        if row.email:
            key = str(row.email).lower()
            if await repo.student_email_taken(db, key):
                problems.append(
                    ImportRowError(row=line, column="email", message="Another student uses it")
                )
            elif key in seen_email:
                problems.append(
                    ImportRowError(
                        row=line, column="email", message=f"Duplicate of line {seen_email[key]}"
                    )
                )
            seen_email.setdefault(key, line)
        if row.roll_no:
            if row.roll_no in taken_rolls:
                problems.append(
                    ImportRowError(row=line, column="roll_no", message="Already used in this class")
                )
            elif row.roll_no in seen_roll:
                problems.append(
                    ImportRowError(
                        row=line,
                        column="roll_no",
                        message=f"Duplicate of line {seen_roll[row.roll_no]}",
                    )
                )
            seen_roll.setdefault(row.roll_no, line)
        if row.sibling_admission_no:
            sibling_key = row.sibling_admission_no.lower()
            in_db = bool(await repo.existing_admission_nos(db, [sibling_key]))
            if not in_db and sibling_key not in file_adm:
                problems.append(
                    ImportRowError(
                        row=line, column="sibling_admission_no", message="No such student"
                    )
                )
        errors.extend(problems)
        if not problems:
            valid.append(item)
    errors.sort(key=lambda e: (e.row, e.column or ""))
    context = {"class_section": cs, "categories": categories, "houses": houses}
    return valid, errors, total, context


async def validate_file(
    db: AsyncSession, content: bytes, year: AcademicYear, class_section_id: int
) -> ImportReport:
    valid, errors, total, _ = await _analyse(db, content, year, class_section_id)
    return ImportReport(total_rows=total, valid_rows=len(valid), errors=errors)


async def _sibling_guardian(
    db: AsyncSession, admission_no: str, created: dict[str, Guardian]
) -> Guardian | None:
    if admission_no.lower() in created:
        return created[admission_no.lower()]
    student = (
        await db.execute(
            select(Student).where(
                func.lower(Student.admission_no) == admission_no.lower(),
                Student.deleted_at.is_(None),
            )
        )
    ).scalar_one_or_none()
    return await repo.primary_guardian(db, student.id) if student else None


async def import_file(
    db: AsyncSession,
    actor: CurrentUser,
    content: bytes,
    year: AcademicYear,
    class_section_id: int,
    *,
    all_or_nothing: bool,
    create_logins: bool,
) -> ImportReport:
    valid, errors, total, ctx = await _analyse(db, content, year, class_section_id)
    report = ImportReport(total_rows=total, valid_rows=len(valid), errors=errors)
    if (errors and all_or_nothing) or not valid:
        return report
    cs = ctx["class_section"]
    guardians_by_adm: dict[str, Guardian] = {}
    created: list[NamedRef] = []
    credentials: list[Credential] = []
    # rows that reference a sibling in the same file go after that sibling
    ordered = sorted(valid, key=lambda p: 1 if p.row.sibling_admission_no else 0)
    for item in ordered:
        row = item.row
        guardian: Guardian | None = None
        if row.sibling_admission_no:
            guardian = await _sibling_guardian(db, row.sibling_admission_no, guardians_by_adm)
        if guardian is None:
            guardian = Guardian(
                **{
                    f: (
                        str(getattr(row, f))
                        if f == "guardian_email" and row.guardian_email
                        else getattr(row, f)
                    )
                    for f in GUARDIAN_COLUMNS
                }
            )
            db.add(guardian)
            await db.flush()
        admission_no = row.admission_no or await next_admission_no(db)
        category = ctx["categories"].get(row.category.lower()) if row.category else None
        house = ctx["houses"].get(row.house.lower()) if row.house else None
        student = Student(
            admission_no=admission_no,
            category_id=category.id if category else None,
            house_id=house.id if house else None,
            email=str(row.email) if row.email else None,
            custom_fields={},
            **{
                f: getattr(row, f)
                for f in STUDENT_COLUMNS
                if f not in ("admission_no", "roll_no", "category", "house", "email")
            },
        )
        db.add(student)
        await db.flush()
        guardians_by_adm[admission_no.lower()] = guardian
        db.add(StudentGuardian(student_id=student.id, guardian_id=guardian.id, is_primary=True))
        db.add(
            Enrollment(
                student_id=student.id,
                academic_year_id=year.id,
                class_section_id=cs.id,
                roll_no=row.roll_no,
                enrolled_on=row.admission_date or date.today(),
            )
        )
        await db.flush()
        if create_logins:
            credentials.append(await accounts.ensure_student_login(db, actor, student))
            credentials.append(await accounts.ensure_parent_login(db, actor, guardian, student))
        created.append(NamedRef(id=student.id, name=f"{admission_no} {student.full_name}"))
    await audit.record(
        db,
        actor,
        "import",
        "student",
        None,
        {
            "class_section": cs.label,
            "year": year.name,
            "created": len(created),
            "skipped_rows": sorted({e.row for e in errors}),
        },
    )
    await db.commit()
    report.created = len(created)
    report.created_students = created
    report.credentials = [c for c in credentials if c.created]
    report.committed = True
    return report
