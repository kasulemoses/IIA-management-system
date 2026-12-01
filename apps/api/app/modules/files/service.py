"""Saving and reading uploaded files, with type checks based on the file's content."""

import hashlib
import re
import uuid
from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.orm import Session, undefer

from app.core.errors import BusinessRuleError, NotFoundError
from app.modules.files.models import StoredFile

MAX_BYTES = 5 * 1024 * 1024

# What a file really is, from its first bytes (the browser's content type can be wrong).
_SIGNATURES: tuple[tuple[bytes, str, str], ...] = (
    (b"%PDF-", "application/pdf", "pdf"),
    (b"\x89PNG\r\n\x1a\n", "image/png", "png"),
    (b"\xff\xd8\xff", "image/jpeg", "jpg"),
)

KIND_LABELS = {"pdf": "PDF", "png": "PNG image", "jpg": "JPEG image"}


@dataclass(frozen=True)
class Detected:
    content_type: str
    extension: str


def detect(content: bytes) -> Detected | None:
    for magic, content_type, extension in _SIGNATURES:
        if content.startswith(magic):
            return Detected(content_type, extension)
    return None


def _safe_name(name: str, extension: str) -> str:
    stem = re.sub(r"[^A-Za-z0-9._ -]+", "", name.rsplit("/", 1)[-1].rsplit("\\", 1)[-1]).strip()
    stem = re.sub(r"\.[A-Za-z0-9]{1,5}$", "", stem)[:120] or "document"
    return f"{stem}.{extension}"


def save(
    db: Session,
    *,
    content: bytes,
    filename: str,
    allowed: frozenset[str],
    uploaded_by: uuid.UUID | None = None,
) -> StoredFile:
    """Store `content` if it is one of the `allowed` extensions (pdf, png, jpg)."""
    if not content:
        raise BusinessRuleError("The file is empty.")
    if len(content) > MAX_BYTES:
        raise BusinessRuleError("The file is larger than 5 MB. Please upload a smaller copy.")
    kind = detect(content)
    if kind is None or kind.extension not in allowed:
        wanted = " or ".join(KIND_LABELS[a] for a in sorted(allowed))
        raise BusinessRuleError(f"Please upload a {wanted}.")
    stored = StoredFile(
        filename=_safe_name(filename, kind.extension),
        content_type=kind.content_type,
        size=len(content),
        sha256=hashlib.sha256(content).hexdigest(),
        data=content,
        uploaded_by_id=uploaded_by,
    )
    db.add(stored)
    db.flush()
    return stored


def load(db: Session, file_id: uuid.UUID) -> StoredFile:
    stored = db.scalar(
        select(StoredFile).options(undefer(StoredFile.data)).where(StoredFile.id == file_id)
    )
    if stored is None:
        raise NotFoundError("File not found.")
    return stored


def delete(db: Session, file_id: uuid.UUID) -> None:
    stored = db.get(StoredFile, file_id)
    if stored is not None:
        db.delete(stored)
