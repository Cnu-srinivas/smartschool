"""File types: rules can only tighten the safe defaults, and every upload applies them."""

from __future__ import annotations

import base64
from collections.abc import Callable
from typing import Any

import pytest
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.storage import (
    FileKind,
    UploadRule,
    clamp_upload_rule,
    register_upload_rule_provider,
    resolve_upload_limits,
)
from app.modules.system_config.upload_rules import upload_rule_provider
from tests.modules.system_config.conftest import API

PNG = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNkYPhfDwAChwGA60e6kgAAAABJRU5ErkJggg=="
)
PDF = b"%PDF-1.4\n1 0 obj<</Type/Catalog>>endobj\ntrailer<</Root 1 0 R>>\n%%EOF\n"


def test_clamp_never_loosens_the_defaults() -> None:
    settings = get_settings()
    limits = clamp_upload_rule(
        FileKind.IMAGE,
        UploadRule(extensions=frozenset({"png", "svg", "php", "exe"}), max_bytes=10**12),
        settings,
    )
    assert limits.extensions == frozenset({"png"})
    assert limits.max_bytes == settings.upload_image_max_bytes
    default = clamp_upload_rule(FileKind.DOCUMENT, None, settings)
    assert "pdf" in default.extensions
    assert "svg" not in default.extensions
    assert default.max_bytes == settings.upload_max_bytes


async def test_broken_provider_falls_back_to_defaults(db: AsyncSession) -> None:
    async def broken(session: AsyncSession, kind: FileKind) -> UploadRule | None:
        raise RuntimeError("boom")

    register_upload_rule_provider(broken)
    try:
        limits = await resolve_upload_limits(db, FileKind.IMAGE, get_settings())
        assert "png" in limits.extensions
    finally:
        register_upload_rule_provider(upload_rule_provider)


async def test_list_rules_defaults(client: AsyncClient, superadmin_headers: dict[str, str]) -> None:
    response = await client.get(f"{API}/upload-rules", headers=superadmin_headers)
    assert response.status_code == 200
    rules = {r["category"]: r for r in response.json()}
    assert set(rules) == {"images", "documents", "attachments"}
    assert rules["images"]["is_default"] is True
    assert "svg" in rules["images"]["forbidden_extensions"]
    assert {"extension": "png", "content_type": "image/png"} in rules["images"]["available"]
    assert rules["documents"]["ceiling_bytes"] == get_settings().upload_max_bytes


async def test_permissions(client: AsyncClient, headers_for: Callable[..., Any]) -> None:
    nobody = await headers_for()
    assert (await client.get(f"{API}/upload-rules", headers=nobody)).status_code == 403
    viewer = await headers_for("file:view")
    body = {"extensions": ["png"], "max_bytes": 2048}
    assert (
        await client.put(f"{API}/upload-rules/images", headers=viewer, json=body)
    ).status_code == 403
    assert (await client.delete(f"{API}/upload-rules/images", headers=viewer)).status_code == 403
    effective = await client.get(f"{API}/upload-rules/effective", headers=nobody)
    assert effective.status_code == 200  # any signed-in user may read the limits


@pytest.mark.parametrize(
    ("body", "code"),
    [
        ({"extensions": ["png", "svg"], "max_bytes": 4096}, "forbidden_extension"),
        ({"extensions": ["pdf"], "max_bytes": 4096}, "unsupported_extension"),
        ({"extensions": ["png"], "max_bytes": 10**12}, "max_size_too_large"),
        ({"extensions": [], "max_bytes": 4096}, "validation_error"),
        ({"extensions": ["p n g"], "max_bytes": 4096}, "validation_error"),
        ({"extensions": ["png"], "max_bytes": 10}, "validation_error"),
    ],
)
async def test_update_validation(
    client: AsyncClient, superadmin_headers: dict[str, str], body: dict[str, Any], code: str
) -> None:
    response = await client.put(f"{API}/upload-rules/images", headers=superadmin_headers, json=body)
    assert response.status_code == 422
    assert response.json()["error"]["code"] == code


async def test_rules_apply_to_uploads_and_reset(
    client: AsyncClient, headers_for: Callable[..., Any], superadmin_headers: dict[str, str]
) -> None:
    admin = await headers_for("file:view", "file:add", "file:delete")
    response = await client.put(
        f"{API}/upload-rules/images",
        headers=admin,
        json={"extensions": [".JPG", "jpeg"], "max_bytes": 4096},
    )
    assert response.status_code == 200, response.text
    assert response.json()["extensions"] == ["jpeg", "jpg"]
    assert response.json()["is_default"] is False

    # A PNG is now refused for image uploads...
    refused = await client.post(
        f"{API}/files",
        headers=superadmin_headers,
        data={"kind": "image"},
        files={"file": ("a.png", PNG, "image/png")},
    )
    assert refused.status_code == 422
    assert refused.json()["error"]["code"] == "file_rejected"
    # ...but documents are untouched.
    accepted = await client.post(
        f"{API}/files",
        headers=superadmin_headers,
        data={"kind": "document"},
        files={"file": ("a.pdf", PDF, "application/pdf")},
    )
    assert accepted.status_code == 201, accepted.text

    effective = await client.get(f"{API}/upload-rules/effective", headers=admin)
    assert effective.json()["images"] == {"extensions": ["jpeg", "jpg"], "max_bytes": 4096}

    reset = await client.delete(f"{API}/upload-rules/images", headers=admin)
    assert reset.status_code == 200
    assert reset.json()["is_default"] is True
    again = await client.post(
        f"{API}/files",
        headers=superadmin_headers,
        data={"kind": "image"},
        files={"file": ("a.png", PNG, "image/png")},
    )
    assert again.status_code == 201
    logs = await client.get(
        f"{API}/audit-logs", headers=superadmin_headers, params={"entity_type": "upload_rule"}
    )
    assert logs.json()["total"] == 2


async def test_size_rule_applies(client: AsyncClient, superadmin_headers: dict[str, str]) -> None:
    await client.put(
        f"{API}/upload-rules/documents",
        headers=superadmin_headers,
        json={"extensions": ["pdf", "txt"], "max_bytes": 1024},
    )
    big = await client.post(
        f"{API}/files",
        headers=superadmin_headers,
        data={"kind": "document"},
        files={"file": ("big.txt", b"a" * 2048, "text/plain")},
    )
    assert big.status_code == 422
    assert big.json()["error"]["code"] == "file_rejected"
    missing = await client.put(
        f"{API}/upload-rules/videos",
        headers=superadmin_headers,
        json={"extensions": ["png"], "max_bytes": 2048},
    )
    assert missing.status_code == 404
