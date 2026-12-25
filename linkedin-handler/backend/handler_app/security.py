"""Local API authentication, upload magic-byte verification, and audit logging."""

from __future__ import annotations

import hashlib
import re
import secrets
from dataclasses import dataclass
from pathlib import Path

from fastapi import Header, HTTPException, status
from sqlalchemy.orm import Session

from handler_app.config import DesktopSettings
from handler_app.models import AuditEvent
from handler_app.pilot_reuse import DomainValidationError, redact_sensitive_text, sanitize_log_mapping

_SAFE_FILENAME_RE = re.compile(r"[^A-Za-z0-9._-]+")

_CERT_ALLOWED_EXTS = {
    ".pdf": "application/pdf",
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
}

_MEDIA_ALLOWED_EXTS = {
    ".pdf": ("application/pdf", "document"),
    ".png": ("image/png", "image"),
    ".jpg": ("image/jpeg", "image"),
    ".jpeg": ("image/jpeg", "image"),
    ".webp": ("image/webp", "image"),
    ".gif": ("image/gif", "image"),
}


@dataclass(frozen=True, slots=True)
class ValidatedUpload:
    filename: str
    mime_type: str
    media_kind: str  # "image" or "document"
    sha256: str
    raw_bytes: bytes


def sanitize_filename(filename: str) -> str:
    base = Path(filename or "upload").name
    cleaned = _SAFE_FILENAME_RE.sub("_", base).strip("._")
    return cleaned[:120] or "upload"


def _detect_magic_mime(raw: bytes) -> str | None:
    if raw.startswith(b"%PDF-"):
        return "application/pdf"
    if raw.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if raw.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if raw.startswith(b"GIF87a") or raw.startswith(b"GIF89a"):
        return "image/gif"
    if len(raw) >= 12 and raw[:4] == b"RIFF" and raw[8:12] == b"WEBP":
        return "image/webp"
    return None


def validate_certificate_bytes(
    *,
    filename: str,
    raw_bytes: bytes,
    max_bytes: int,
) -> ValidatedUpload:
    if not raw_bytes:
        raise DomainValidationError("Uploaded certificate file is empty.")
    if len(raw_bytes) > max_bytes:
        max_mb = max(1, max_bytes // (1024 * 1024))
        raise DomainValidationError(f"Certificate file exceeds the {max_mb} MB size limit.")

    safe_name = sanitize_filename(filename)
    ext = Path(safe_name).suffix.lower()
    if ext not in _CERT_ALLOWED_EXTS:
        raise DomainValidationError("Only PDF, JPG, and PNG certificates are supported.")

    detected_mime = _detect_magic_mime(raw_bytes)
    expected_mime = _CERT_ALLOWED_EXTS[ext]
    if detected_mime != expected_mime:
        raise DomainValidationError(
            f"File content does not match {ext} format (detected: {detected_mime or 'unknown'})."
        )

    digest = hashlib.sha256(raw_bytes).hexdigest()
    media_kind = "document" if expected_mime == "application/pdf" else "image"
    return ValidatedUpload(
        filename=safe_name,
        mime_type=expected_mime,
        media_kind=media_kind,
        sha256=digest,
        raw_bytes=raw_bytes,
    )


def validate_media_bytes(
    *,
    filename: str,
    raw_bytes: bytes,
    max_image_bytes: int = 5 * 1024 * 1024,
    max_document_bytes: int = 50 * 1024 * 1024,
) -> ValidatedUpload:
    if not raw_bytes:
        raise DomainValidationError("Uploaded media file is empty.")

    safe_name = sanitize_filename(filename)
    ext = Path(safe_name).suffix.lower()
    if ext not in _MEDIA_ALLOWED_EXTS:
        raise DomainValidationError(
            "Only PNG, JPEG, WebP, GIF images and PDF documents are supported by LinkedIn."
        )

    expected_mime, media_kind = _MEDIA_ALLOWED_EXTS[ext]
    detected_mime = _detect_magic_mime(raw_bytes)
    if detected_mime != expected_mime:
        raise DomainValidationError(
            f"Media content does not match {ext} format (detected: {detected_mime or 'unknown'})."
        )

    limit = max_document_bytes if media_kind == "document" else max_image_bytes
    if len(raw_bytes) > limit:
        limit_mb = limit // (1024 * 1024)
        raise DomainValidationError(
            f"LinkedIn {media_kind} attachment must not exceed {limit_mb} MB."
        )

    return ValidatedUpload(
        filename=safe_name,
        mime_type=expected_mime,
        media_kind=media_kind,
        sha256=hashlib.sha256(raw_bytes).hexdigest(),
        raw_bytes=raw_bytes,
    )


def require_desktop_token(
    settings: DesktopSettings,
    x_desktop_token: str | None = Header(default=None, alias="X-Desktop-Token"),
) -> None:
    expected = (settings.desktop_api_secret or "").strip()
    if not expected:
        return
    if not x_desktop_token or not secrets.compare_digest(x_desktop_token.strip(), expected):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Missing or invalid desktop IPC token.",
        )


def record_audit(
    db: Session,
    *,
    action: str,
    resource_type: str,
    resource_id: str | None = None,
    status_label: str = "info",
    details: dict[str, object] | None = None,
) -> AuditEvent:
    safe_details = sanitize_log_mapping(details or {})
    event = AuditEvent(
        action=redact_sensitive_text(action)[:120],
        resource_type=resource_type[:64],
        resource_id=resource_id,
        status=status_label[:32],
        details=safe_details,
    )
    db.add(event)
    return event
