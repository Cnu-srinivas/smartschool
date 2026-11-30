"""Registry of the built-in optional fields that "System Fields" can hide or make required.

Each entry maps a toggle key to the request-body fields it controls. ``can_require`` is False
for fields that are not plain body values (photos, documents, guardian sub-forms, booleans);
those can only be hidden. Mandatory fields (first name, gender, date of birth, class...) are
never listed: they cannot be switched off.
"""

from __future__ import annotations

from dataclasses import dataclass

from app.modules.custom_fields.models import CustomFieldEntity


@dataclass(frozen=True, slots=True)
class SystemFieldDef:
    key: str
    group: str
    fields: tuple[str, ...] = ()
    can_require: bool = True

    @property
    def body_fields(self) -> tuple[str, ...]:
        return self.fields or (self.key,)


def _f(key: str, group: str, *fields: str, can_require: bool = True) -> SystemFieldDef:
    return SystemFieldDef(key=key, group=group, fields=tuple(fields), can_require=can_require)


STUDENT_FIELDS: tuple[SystemFieldDef, ...] = (
    _f("middle_name", "basic"),
    _f("last_name", "basic"),
    _f("admission_date", "basic"),
    _f("roll_no", "basic"),
    _f("blood_group", "basic"),
    _f("religion", "basic"),
    _f("caste", "basic"),
    _f("category", "basic", "category_id"),
    _f("house", "basic", "house_id"),
    _f("photo", "basic", can_require=False),
    _f("mobile_no", "contact"),
    _f("email", "contact"),
    _f("current_address", "contact"),
    _f("permanent_address", "contact"),
    _f("city_state", "contact", "city", "state", "postal_code", can_require=False),
    _f("national_id_no", "other"),
    _f("local_id_no", "other"),
    _f("rte", "other", "is_rte", can_require=False),
    _f("previous_school", "other"),
    _f("height", "other", "height_cm"),
    _f("weight", "other", "weight_kg"),
    _f("bank_details", "other", "bank_account_no", "bank_name", "bank_ifsc"),
    _f("note", "other"),
    _f("documents", "other", can_require=False),
    _f(
        "father_details",
        "family",
        "father_name",
        "father_phone",
        "father_occupation",
        can_require=False,
    ),
    _f(
        "mother_details",
        "family",
        "mother_name",
        "mother_phone",
        "mother_occupation",
        can_require=False,
    ),
    _f("guardian_email", "family", can_require=False),
    _f("guardian_occupation", "family", can_require=False),
    _f("guardian_address", "family", can_require=False),
)

STAFF_FIELDS: tuple[SystemFieldDef, ...] = (
    _f("last_name", "basic"),
    _f("father_name", "basic"),
    _f("mother_name", "basic"),
    _f("marital_status", "basic"),
    _f("photo", "basic", can_require=False),
    _f("phone", "contact"),
    _f("emergency_phone", "contact"),
    _f("current_address", "contact"),
    _f("permanent_address", "contact"),
    _f("department", "employment", "department_id"),
    _f("designation", "employment", "designation_id"),
    _f("date_of_joining", "employment"),
    _f("qualification", "employment"),
    _f("work_experience", "employment"),
    _f("contract_type", "employment"),
    _f("work_shift", "employment"),
    _f("work_location", "employment"),
    _f("basic_salary", "payroll", can_require=False),
    _f("epf_no", "payroll"),
    _f(
        "bank_details",
        "payroll",
        "bank_account_name",
        "bank_account_no",
        "bank_name",
        "bank_branch",
        "bank_ifsc",
        can_require=False,
    ),
    _f("social_links", "other", can_require=False),
    _f("note", "other"),
    _f("documents", "other", can_require=False),
)

SYSTEM_FIELDS: dict[CustomFieldEntity, tuple[SystemFieldDef, ...]] = {
    CustomFieldEntity.STUDENT: STUDENT_FIELDS,
    CustomFieldEntity.STAFF: STAFF_FIELDS,
}


def get_def(entity: CustomFieldEntity, key: str) -> SystemFieldDef | None:
    return next((d for d in SYSTEM_FIELDS[entity] if d.key == key), None)


def toggle_for_body_field(entity: CustomFieldEntity, body_field: str) -> SystemFieldDef | None:
    """The toggle that controls a request-body field (e.g. ``bank_name`` -> bank_details)."""
    return next((d for d in SYSTEM_FIELDS[entity] if body_field in d.body_fields), None)
