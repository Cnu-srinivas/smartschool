"""Shared Pydantic bases."""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict


class ORMModel(BaseModel):
    """Read schemas: build from ORM objects with ``Model.model_validate(obj)``."""

    model_config = ConfigDict(from_attributes=True)


class InputModel(BaseModel):
    """Request bodies: unknown fields are rejected, strings are stripped."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class MessageResponse(BaseModel):
    message: str
