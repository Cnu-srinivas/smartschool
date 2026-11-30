from __future__ import annotations

from datetime import date
from typing import Self

from pydantic import Field, model_validator

from app.core.schemas import InputModel, ORMModel

NAME_PATTERN = r"^[A-Za-z0-9][A-Za-z0-9 /_-]{1,19}$"


class AcademicYearBrief(ORMModel):
    id: int
    name: str


class AcademicYearRead(ORMModel):
    id: int
    name: str
    start_date: date
    end_date: date
    is_active: bool
    is_current: bool = False


class AcademicYearCreate(InputModel):
    name: str = Field(pattern=NAME_PATTERN, examples=["2025-26"])
    start_date: date
    end_date: date
    is_active: bool = True

    @model_validator(mode="after")
    def _dates(self) -> Self:
        if self.start_date >= self.end_date:
            raise ValueError("start_date must be before end_date")
        return self


class AcademicYearUpdate(InputModel):
    name: str | None = Field(default=None, pattern=NAME_PATTERN)
    start_date: date | None = None
    end_date: date | None = None
    is_active: bool | None = None
