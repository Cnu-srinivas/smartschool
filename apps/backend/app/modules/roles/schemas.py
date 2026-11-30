from __future__ import annotations

from pydantic import BaseModel, Field

from app.core.schemas import InputModel, ORMModel


class RoleBrief(ORMModel):
    id: int
    name: str
    is_superadmin: bool


class RoleRead(ORMModel):
    id: int
    name: str
    description: str | None
    is_system: bool
    is_superadmin: bool
    is_active: bool
    permissions: list[str] = Field(description="'resource:action' keys (all keys for superadmin)")
    user_count: int = 0


class RoleCreate(InputModel):
    name: str = Field(min_length=2, max_length=100)
    description: str | None = Field(default=None, max_length=2000)
    permissions: list[str] = Field(default_factory=list)


class RoleUpdate(InputModel):
    name: str | None = Field(default=None, min_length=2, max_length=100)
    description: str | None = Field(default=None, max_length=2000)
    is_active: bool | None = None


class RolePermissionsUpdate(InputModel):
    permissions: list[str]


class CatalogResource(BaseModel):
    key: str
    label: str
    actions: list[str]
    permissions: list[str]


class CatalogModule(BaseModel):
    key: str
    label: str
    is_core: bool
    resources: list[CatalogResource]
