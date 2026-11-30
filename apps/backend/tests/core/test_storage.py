from __future__ import annotations

import base64
from pathlib import Path

import pytest

from app.core.errors import ValidationFailed
from app.core.storage import FileKind, LocalStorage, generate_storage_key, validate_upload

# 1x1 transparent PNG
PNG_BYTES = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNkYPhfDwAChwGA60e6kgAAAABJRU5ErkJggg=="
)
PDF_BYTES = b"%PDF-1.4\n1 0 obj<</Type/Catalog>>endobj\ntrailer<</Root 1 0 R>>\n%%EOF\n"
MAX = 1024 * 1024


def test_accepts_matching_types() -> None:
    png = validate_upload("Photo.PNG", PNG_BYTES, kind=FileKind.IMAGE, max_bytes=MAX)
    assert (png.extension, png.content_type) == ("png", "image/png")
    pdf = validate_upload("a.pdf", PDF_BYTES, kind=FileKind.DOCUMENT, max_bytes=MAX)
    assert pdf.content_type == "application/pdf"
    csv = validate_upload("marks.csv", b"name,mark\nann,90\n", max_bytes=MAX)
    assert csv.content_type == "text/csv"
    assert len(csv.sha256) == 64


@pytest.mark.parametrize(
    ("name", "data", "kind"),
    [
        ("a.svg", b"<svg/>", FileKind.ANY),
        ("a.html", b"<html></html>", FileKind.ANY),
        ("a.png", PDF_BYTES, FileKind.IMAGE),  # content mismatch
        ("a.pdf", PNG_BYTES, FileKind.DOCUMENT),
        ("a.pdf", PDF_BYTES, FileKind.IMAGE),  # not an image
        ("a.txt", b"<!DOCTYPE html><p>x</p>", FileKind.ANY),
        ("a.txt", b"\x00\x01binary", FileKind.ANY),
        ("a.exe", b"MZ....", FileKind.ANY),
        ("a.png", b"", FileKind.ANY),
        ("../../etc/passwd", b"root:x:0:0", FileKind.ANY),
    ],
)
def test_rejects(name: str, data: bytes, kind: FileKind) -> None:
    with pytest.raises(ValidationFailed) as exc:
        validate_upload(name, data, kind=kind, max_bytes=MAX)
    assert exc.value.code == "file_rejected"


def test_size_limit() -> None:
    with pytest.raises(ValidationFailed):
        validate_upload("a.png", PNG_BYTES, max_bytes=10)


def test_allowed_extensions_narrow_the_whitelist() -> None:
    with pytest.raises(ValidationFailed):
        validate_upload("a.png", PNG_BYTES, max_bytes=MAX, allowed_extensions={"pdf"})


def test_filename_is_sanitised() -> None:
    result = validate_upload('..\\evil/"x<y>.png', PNG_BYTES, max_bytes=MAX)
    assert result.original_name == "xy.png"


def test_storage_key_is_random() -> None:
    a, b = generate_storage_key("png"), generate_storage_key("png")
    assert a != b
    assert a.endswith(".png")


async def test_local_storage_roundtrip_and_traversal(tmp_path: Path) -> None:
    storage = LocalStorage(tmp_path)
    key = generate_storage_key("png")
    await storage.save(key, PNG_BYTES, "image/png")
    assert await storage.exists(key)
    assert await storage.read(key) == PNG_BYTES
    await storage.delete(key)
    assert not await storage.exists(key)
    with pytest.raises(ValueError, match="Invalid storage key"):
        await storage.read("../outside.txt")
