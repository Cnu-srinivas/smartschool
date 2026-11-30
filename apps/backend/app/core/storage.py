"""File storage backends and upload validation.

Rules (fixing legacy upload issues, see docs/64 and docs/fixes):
- extension whitelist per kind, **and** the sniffed content type must agree with it;
- SVG, HTML, XML, scripts and executables are never accepted, whatever the config says;
- size limits; stored under random names; never served by direct path.
"""

from __future__ import annotations

import hashlib
import re
import unicodedata
import uuid
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from enum import StrEnum
from pathlib import Path
from typing import TYPE_CHECKING, Any, Protocol

import anyio
import filetype
import structlog
from fastapi import Request, UploadFile

from app.core.config import Settings
from app.core.errors import ValidationFailed

if TYPE_CHECKING:
    from mypy_boto3_s3 import S3Client
    from sqlalchemy.ext.asyncio import AsyncSession

logger = structlog.get_logger(__name__)


class FileKind(StrEnum):
    IMAGE = "image"
    DOCUMENT = "document"
    ANY = "any"


# extension -> (canonical content type, sniffed extensions accepted by `filetype`)
# An empty sniff set means "text": no magic number, validated as plain UTF-8 text.
IMAGE_TYPES: dict[str, tuple[str, frozenset[str]]] = {
    "jpg": ("image/jpeg", frozenset({"jpg"})),
    "jpeg": ("image/jpeg", frozenset({"jpg"})),
    "png": ("image/png", frozenset({"png"})),
    "gif": ("image/gif", frozenset({"gif"})),
    "webp": ("image/webp", frozenset({"webp"})),
}
_OOXML = "application/vnd.openxmlformats-officedocument"
DOCUMENT_TYPES: dict[str, tuple[str, frozenset[str]]] = {
    "pdf": ("application/pdf", frozenset({"pdf"})),
    "doc": ("application/msword", frozenset({"doc"})),
    "docx": (f"{_OOXML}.wordprocessingml.document", frozenset({"docx"})),
    "xls": ("application/vnd.ms-excel", frozenset({"xls"})),
    "xlsx": (f"{_OOXML}.spreadsheetml.sheet", frozenset({"xlsx"})),
    "ppt": ("application/vnd.ms-powerpoint", frozenset({"ppt"})),
    "pptx": (f"{_OOXML}.presentationml.presentation", frozenset({"pptx"})),
    "odt": ("application/vnd.oasis.opendocument.text", frozenset({"odt"})),
    "ods": ("application/vnd.oasis.opendocument.spreadsheet", frozenset({"ods"})),
    "txt": ("text/plain", frozenset()),
    "csv": ("text/csv", frozenset()),
}
# Never accepted, even if a module passes them in `allowed_extensions`.
FORBIDDEN_EXTENSIONS = frozenset(
    {
        "svg", "svgz", "html", "htm", "xhtml", "xht", "xml", "shtml", "js", "mjs", "css",
        "php", "phtml", "php3", "php4", "php5", "phar", "py", "pl", "cgi", "sh", "bash",
        "exe", "dll", "msi", "bat", "cmd", "com", "scr", "jar", "apk", "asp", "aspx", "jsp",
        "swf", "hta", "vbs", "ps1",
    }
)  # fmt: skip
_TEXT_DANGER = (b"<html", b"<script", b"<svg", b"<!doctype", b"<?xml", b"<?php", b"<iframe")
_KEY_RE = re.compile(r"^[a-z0-9][a-z0-9/_.-]{0,500}$")


@dataclass(frozen=True, slots=True)
class ValidatedUpload:
    original_name: str
    extension: str
    content_type: str
    size: int
    sha256: str


def allowed_types(kind: FileKind) -> dict[str, tuple[str, frozenset[str]]]:
    if kind is FileKind.IMAGE:
        return dict(IMAGE_TYPES)
    if kind is FileKind.DOCUMENT:
        return dict(DOCUMENT_TYPES)
    return {**IMAGE_TYPES, **DOCUMENT_TYPES}


# --- School-configured upload rules (System Settings -> File Types) --------------------------
#
# A module (``system_config``) registers a provider that reads the admin's rules from the DB.
# The rules can only *tighten* the built-ins: extensions are intersected with the safe
# whitelist above (FORBIDDEN_EXTENSIONS never pass) and the size is capped at the env limit
# (UPLOAD_IMAGE_MAX_BYTES / UPLOAD_MAX_BYTES), which stays the operator's hard ceiling.


@dataclass(frozen=True, slots=True)
class UploadRule:
    """An admin rule for one upload kind. ``None`` means "keep the built-in default"."""

    extensions: frozenset[str] | None = None
    max_bytes: int | None = None


@dataclass(frozen=True, slots=True)
class UploadLimits:
    """Effective limits for one upload kind (always within the safe defaults)."""

    max_bytes: int
    extensions: frozenset[str]


type UploadRuleProvider = Callable[[AsyncSession, FileKind], Awaitable[UploadRule | None]]
_rule_providers: list[UploadRuleProvider] = []


def register_upload_rule_provider(provider: UploadRuleProvider | None) -> None:
    """Install (or with ``None`` remove) the provider of school-configured upload rules."""
    _rule_providers.clear()
    if provider is not None:
        _rule_providers.append(provider)


def default_max_bytes(kind: FileKind, settings: Settings) -> int:
    return settings.upload_image_max_bytes if kind is FileKind.IMAGE else settings.upload_max_bytes


def safe_extensions(kind: FileKind) -> frozenset[str]:
    return frozenset(allowed_types(kind)) - FORBIDDEN_EXTENSIONS


def clamp_upload_rule(kind: FileKind, rule: UploadRule | None, settings: Settings) -> UploadLimits:
    """Apply ``rule`` to the built-in limits without ever loosening them."""
    builtin = safe_extensions(kind)
    ceiling = default_max_bytes(kind, settings)
    if rule is None:
        return UploadLimits(max_bytes=ceiling, extensions=builtin)
    extensions = (
        builtin
        if rule.extensions is None
        else frozenset(e.lower() for e in rule.extensions) & builtin
    )
    max_bytes = ceiling if rule.max_bytes is None else max(1, min(rule.max_bytes, ceiling))
    return UploadLimits(max_bytes=max_bytes, extensions=extensions)


async def resolve_upload_limits(
    db: AsyncSession, kind: FileKind, settings: Settings
) -> UploadLimits:
    """Effective limits for ``kind``: the registered provider's rule, clamped to the defaults.

    A failing provider never blocks uploads: the built-in defaults apply and a warning is
    logged (the provider is expected to isolate its own queries in a SAVEPOINT).
    """
    rule: UploadRule | None = None
    for provider in _rule_providers:
        try:
            rule = await provider(db, kind)
        except Exception as exc:
            logger.warning("upload_rule_provider_failed", kind=kind.value, error=str(exc)[:200])
            rule = None
    return clamp_upload_rule(kind, rule, settings)


def sanitize_filename(filename: str | None) -> str:
    name = unicodedata.normalize("NFKC", filename or "").replace("\\", "/").split("/")[-1]
    name = "".join(ch for ch in name if ch.isprintable() and ch not in '<>:"|?*').strip(". ")
    return name[:255] or "file"


def _looks_like_safe_text(data: bytes) -> bool:
    if b"\x00" in data:
        return False
    try:
        data.decode("utf-8")
    except UnicodeDecodeError:
        return False
    head = data[:2048].lower().lstrip()
    return not any(marker in head for marker in _TEXT_DANGER)


def validate_upload(
    filename: str | None,
    data: bytes,
    *,
    kind: FileKind = FileKind.ANY,
    max_bytes: int,
    allowed_extensions: set[str] | None = None,
) -> ValidatedUpload:
    """Validate name, size and content. Raises ``ValidationFailed`` (code ``file_rejected``)."""
    original = sanitize_filename(filename)
    extension = original.rsplit(".", 1)[-1].lower() if "." in original else ""

    def reject(reason: str) -> ValidationFailed:
        return ValidationFailed(
            reason, code="file_rejected", details={"filename": original, "reason": reason}
        )

    if not data:
        raise reject("The file is empty")
    if len(data) > max_bytes:
        raise reject(f"The file exceeds the {max_bytes // 1024} KB limit")
    if not extension or extension in FORBIDDEN_EXTENSIONS:
        raise reject("This file type is not allowed")
    types = allowed_types(kind)
    if allowed_extensions is not None:
        types = {ext: spec for ext, spec in types.items() if ext in allowed_extensions}
    spec = types.get(extension)
    if spec is None:
        raise reject("This file type is not allowed")
    content_type, sniff_ok = spec
    if sniff_ok:
        guessed = filetype.guess(data)
        if guessed is None or guessed.extension not in sniff_ok:
            raise reject("The file content does not match its extension")
    elif not _looks_like_safe_text(data):
        raise reject("The file content does not match its extension")
    return ValidatedUpload(
        original_name=original,
        extension=extension,
        content_type=content_type,
        size=len(data),
        sha256=hashlib.sha256(data).hexdigest(),
    )


async def read_upload(upload: UploadFile, max_bytes: int) -> bytes:
    """Read an ``UploadFile`` fully, refusing to buffer more than ``max_bytes + 1``."""
    chunks: list[bytes] = []
    total = 0
    while chunk := await upload.read(64 * 1024):
        total += len(chunk)
        if total > max_bytes:
            raise ValidationFailed(
                f"The file exceeds the {max_bytes // 1024} KB limit",
                code="file_rejected",
                details={"filename": upload.filename, "reason": "too_large"},
            )
        chunks.append(chunk)
    return b"".join(chunks)


def generate_storage_key(extension: str, *, prefix: str = "") -> str:
    now = datetime.now(UTC)
    return f"{prefix}{now:%Y/%m}/{uuid.uuid4().hex}.{extension.lower()}"


# --- Backends ----------------------------------------------------------------------------


class Storage(Protocol):
    async def save(self, key: str, data: bytes, content_type: str) -> None: ...

    async def read(self, key: str) -> bytes: ...

    async def delete(self, key: str) -> None: ...

    async def exists(self, key: str) -> bool: ...


def _check_key(key: str) -> str:
    if not _KEY_RE.match(key) or ".." in key:
        raise ValueError(f"Invalid storage key: {key!r}")
    return key


class LocalStorage:
    def __init__(self, root: Path) -> None:
        self.root = root.resolve()

    def _path(self, key: str) -> Path:
        path = (self.root / _check_key(key)).resolve()
        if not path.is_relative_to(self.root):
            raise ValueError("Storage key escapes the root")
        return path

    async def save(self, key: str, data: bytes, content_type: str) -> None:
        path = anyio.Path(self._path(key))
        await path.parent.mkdir(parents=True, exist_ok=True)
        await path.write_bytes(data)

    async def read(self, key: str) -> bytes:
        try:
            return await anyio.Path(self._path(key)).read_bytes()
        except FileNotFoundError as exc:
            raise FileNotFoundError(key) from exc

    async def delete(self, key: str) -> None:
        await anyio.Path(self._path(key)).unlink(missing_ok=True)

    async def exists(self, key: str) -> bool:
        return await anyio.Path(self._path(key)).exists()


class S3Storage:
    def __init__(self, settings: Settings) -> None:
        import boto3

        kwargs: dict[str, Any] = {"region_name": settings.s3_region or None}
        if settings.s3_endpoint_url:
            kwargs["endpoint_url"] = settings.s3_endpoint_url
        if settings.s3_access_key_id:
            kwargs["aws_access_key_id"] = settings.s3_access_key_id
            kwargs["aws_secret_access_key"] = settings.s3_secret_access_key.get_secret_value()
        self.client: S3Client = boto3.client("s3", **kwargs)
        self.bucket = settings.s3_bucket
        self.prefix = settings.s3_prefix

    def _key(self, key: str) -> str:
        return f"{self.prefix}{_check_key(key)}"

    async def save(self, key: str, data: bytes, content_type: str) -> None:
        await anyio.to_thread.run_sync(
            lambda: self.client.put_object(
                Bucket=self.bucket,
                Key=self._key(key),
                Body=data,
                ContentType=content_type,
                ServerSideEncryption="AES256",
            )
        )

    async def read(self, key: str) -> bytes:
        def _get() -> bytes:
            try:
                obj = self.client.get_object(Bucket=self.bucket, Key=self._key(key))
            except self.client.exceptions.NoSuchKey as exc:
                raise FileNotFoundError(key) from exc
            body: bytes = obj["Body"].read()
            return body

        return await anyio.to_thread.run_sync(_get)

    async def delete(self, key: str) -> None:
        await anyio.to_thread.run_sync(
            lambda: self.client.delete_object(Bucket=self.bucket, Key=self._key(key))
        )

    async def exists(self, key: str) -> bool:
        def _head() -> bool:
            try:
                self.client.head_object(Bucket=self.bucket, Key=self._key(key))
            except self.client.exceptions.ClientError:
                return False
            return True

        return await anyio.to_thread.run_sync(_head)


def create_storage(settings: Settings) -> Storage:
    if settings.storage_backend == "s3":
        if not settings.s3_bucket:
            raise RuntimeError("STORAGE_BACKEND=s3 requires S3_BUCKET")
        return S3Storage(settings)
    return LocalStorage(settings.storage_local_root)


def get_storage(request: Request) -> Storage:
    storage: Storage | None = getattr(request.app.state, "storage", None)
    if storage is None:
        raise RuntimeError("Storage is not initialised (app lifespan not run)")
    return storage
