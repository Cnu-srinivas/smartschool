"""Profile fields that students / parents may be allowed to edit in the portal.

Keys are the student or guardian body-field names; ``custom:<key>`` selects a student custom
field. Admission data (admission number and date, class, category, house, RTE, notes) is never
self-editable.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

CUSTOM_PREFIX = "custom:"
Target = Literal["student", "guardian"]


@dataclass(frozen=True, slots=True)
class EditableField:
    key: str
    target: Target
    group: str


def _fields(target: Target, group: str, *keys: str) -> list[EditableField]:
    return [EditableField(key=k, target=target, group=group) for k in keys]


EDITABLE_FIELDS: tuple[EditableField, ...] = (
    *_fields(
        "student",
        "basic",
        "first_name",
        "middle_name",
        "last_name",
        "gender",
        "date_of_birth",
        "blood_group",
        "religion",
        "caste",
    ),
    *_fields(
        "student",
        "contact",
        "mobile_no",
        "email",
        "current_address",
        "permanent_address",
        "city",
        "state",
        "postal_code",
    ),
    *_fields(
        "student",
        "other",
        "national_id_no",
        "local_id_no",
        "previous_school",
        "height_cm",
        "weight_kg",
        "bank_account_no",
        "bank_name",
        "bank_ifsc",
    ),
    *_fields(
        "guardian",
        "family",
        "father_name",
        "father_phone",
        "father_occupation",
        "mother_name",
        "mother_phone",
        "mother_occupation",
        "guardian_name",
        "guardian_relation",
        "guardian_phone",
        "guardian_email",
        "guardian_occupation",
        "guardian_address",
    ),
)
BY_KEY = {f.key: f for f in EDITABLE_FIELDS}
STUDENT_KEYS = frozenset(f.key for f in EDITABLE_FIELDS if f.target == "student")
GUARDIAN_KEYS = frozenset(f.key for f in EDITABLE_FIELDS if f.target == "guardian")


def custom_key(key: str) -> str | None:
    return key[len(CUSTOM_PREFIX) :] if key.startswith(CUSTOM_PREFIX) else None
