"""Minimal read schemas for shared academic models (the academics module extends them)."""

from __future__ import annotations

from app.core.schemas import ORMModel
from app.modules.core_academics.models import SubjectType


class ClassRead(ORMModel):
    id: int
    name: str
    sort_order: int
    is_active: bool


class SectionRead(ORMModel):
    id: int
    name: str
    is_active: bool


class ClassSectionRead(ORMModel):
    id: int
    class_id: int
    section_id: int
    label: str
    is_active: bool


class SubjectRead(ORMModel):
    id: int
    name: str
    code: str | None
    type: SubjectType
    is_active: bool
