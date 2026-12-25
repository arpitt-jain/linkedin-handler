"""Tests for local IPC token auth, magic-byte upload validation, and OCR/PDF extraction."""

from __future__ import annotations

from io import BytesIO

import pytest
from fastapi.testclient import TestClient
from PIL import Image, ImageDraw
from sqlalchemy.orm import Session

from handler_app.config import DesktopSettings
from handler_app.pilot_reuse import DomainValidationError
from handler_app.security import validate_certificate_bytes, validate_media_bytes
from handler_app.services.ocr_service import extract_certificate_text


def _build_minimal_pdf_with_text(text: str) -> bytes:
    """Create a valid minimal single-page PDF containing readable text."""
    escaped = text.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
    stream = f"BT /F1 14 Tf 50 700 Td ({escaped}) Tj ET".encode("latin-1")
    objects = [
        b"1 0 obj << /Type /Catalog /Pages 2 0 R >> endobj\n",
        b"2 0 obj << /Type /Pages /Kids [3 0 R] /Count 1 >> endobj\n",
        (
            b"3 0 obj << /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
            b"/Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >> endobj\n"
        ),
        f"4 0 obj << /Length {len(stream)} >> stream\n".encode("ascii")
        + stream
        + b"\nendstream endobj\n",
        b"5 0 obj << /Type /Font /Subtype /Type1 /BaseFont /Helvetica >> endobj\n",
    ]
    out = bytearray(b"%PDF-1.4\n")
    offsets = [0]
    for obj in objects:
        offsets.append(len(out))
        out.extend(obj)
    xref_start = len(out)
    out.extend(f"xref\n0 {len(objects) + 1}\n".encode("ascii"))
    out.extend(b"0000000000 65535 f \n")
    for off in offsets[1:]:
        out.extend(f"{off:010d} 00000 n \n".encode("ascii"))
    out.extend(
        f"trailer << /Size {len(objects) + 1} /Root 1 0 R >>\nstartxref\n{xref_start}\n%%EOF\n".encode(
            "ascii"
        )
    )
    return bytes(out)


def test_desktop_token_protection(client: TestClient) -> None:
    health_resp = client.get("/health", headers={})
    assert health_resp.status_code == 200

    # Without X-Desktop-Token
    unauth = client.get("/api/account", headers={"X-Desktop-Token": ""})
    assert unauth.status_code == 401

    wrong = client.get("/api/account", headers={"X-Desktop-Token": "wrong-token"})
    assert wrong.status_code == 401

    ok = client.get("/api/account")
    assert ok.status_code == 200


def test_magic_byte_validation_rejects_spoofed_files() -> None:
    with pytest.raises(DomainValidationError):
        validate_certificate_bytes(
            filename="fake.pdf",
            raw_bytes=b"<html>not a pdf</html>",
            max_bytes=1024 * 1024,
        )

    with pytest.raises(DomainValidationError):
        validate_certificate_bytes(
            filename="script.exe",
            raw_bytes=b"MZ\x90\x00",
            max_bytes=1024 * 1024,
        )

    with pytest.raises(DomainValidationError):
        validate_media_bytes(
            filename="huge.png",
            raw_bytes=b"\x89PNG\r\n\x1a\n" + b"0" * (6 * 1024 * 1024),
        )


def test_pdf_and_image_extraction(desktop_settings: DesktopSettings) -> None:
    pdf_bytes = _build_minimal_pdf_with_text(
        "Certificate of Completion - AWS Solutions Architect - Pratyush"
    )
    res = extract_certificate_text(
        raw_bytes=pdf_bytes, mime_type="application/pdf", settings=desktop_settings
    )
    assert res.method == "pypdf_text"
    assert "AWS Solutions Architect" in res.text

    # Synthetic PNG image OCR check
    img = Image.new("RGB", (900, 260), color=(255, 255, 255))
    draw = ImageDraw.Draw(img)
    draw.text((40, 80), "CERTIFICATE OF ACHIEVEMENT", fill=(0, 0, 0))
    draw.text((40, 140), "Issued by OpenAI Academy", fill=(0, 0, 0))
    buf = BytesIO()
    img.save(buf, format="PNG")
    img_res = extract_certificate_text(
        raw_bytes=buf.getvalue(), mime_type="image/png", settings=desktop_settings
    )
    assert img_res.method in {
        "tesseract_ocr",
        "windows_winrt_ocr",
        "macos_vision_ocr",
        "ocr_unavailable",
    }


def test_token_encryption_and_secret_not_exposed(
    client: TestClient, db_session: Session, desktop_settings: DesktopSettings
) -> None:
    # Connect account
    start = client.post("/api/linkedin/oauth/start").json()
    from urllib.parse import parse_qs, urlparse

    state = parse_qs(urlparse(start["authorization_url"]).query)["state"][0]
    cb = client.get(f"/api/linkedin/oauth/callback?code=abc&state={state}")
    assert cb.status_code == 200

    # Ensure raw access token never appears in API status or audit trail
    acc = client.get("/api/account").json()
    assert "mock-li-access-token-secret" not in str(acc)
    audit = client.get("/api/audit").json()
    assert "mock-li-access-token-secret" not in str(audit)

    # Confirm DB holds encrypted ciphertext, not plaintext
    from sqlalchemy import select

    from handler_app.models import LinkedInConnection

    conn = db_session.scalar(select(LinkedInConnection))
    assert conn is not None
    assert "mock-li-access-token-secret" not in conn.encrypted_access_token
    assert desktop_settings.build_cipher().decrypt(conn.encrypted_access_token) == "mock-li-access-token-secret"


def test_certificate_preview_and_path_traversal_guard(
    client: TestClient, db_session: Session, desktop_settings: DesktopSettings
) -> None:
    img = Image.new("RGB", (600, 200), color=(240, 244, 248))
    draw = ImageDraw.Draw(img)
    draw.text((24, 60), "AWS Cloud Practitioner", fill=(20, 20, 20))
    buf = BytesIO()
    img.save(buf, format="PNG")

    upload = client.post(
        "/api/certificates/upload",
        files={"file": ("aws_cert.png", buf.getvalue(), "image/png")},
        data={"attach_certificate_file": "true"},
    )
    assert upload.status_code == 201
    cert_id = upload.json()["certificate"]["id"]

    preview = client.get(f"/api/certificates/{cert_id}/preview")
    assert preview.status_code == 200
    body = preview.json()
    assert body["filename"] == "aws_cert.png"
    assert body["mime_type"] == "image/png"
    assert body["data_url"].startswith("data:image/png;base64,")

    # Simulate tampered DB stored_path outside uploads_root
    import uuid
    from pathlib import Path

    from sqlalchemy import select

    from handler_app.models import CertificateRecord

    cert = db_session.scalar(select(CertificateRecord).where(CertificateRecord.id == uuid.UUID(cert_id)))
    assert cert is not None
    cert.stored_path = str(Path(__file__).resolve())
    db_session.commit()

    blocked = client.get(f"/api/certificates/{cert_id}/preview")
    assert blocked.status_code == 200
    assert blocked.json()["data_url"] is None
    assert "unavailable" in blocked.json()["note"].lower()


def test_dashboard_pending_drafts_and_orphan_file_cleanup(
    client: TestClient, desktop_settings: DesktopSettings, monkeypatch: pytest.MonkeyPatch
) -> None:
    draft = client.post(
        "/api/posts",
        json={"title": "Draft 1", "commentary": "Local draft post", "hashtags": []},
    )
    assert draft.status_code == 201

    dash = client.get("/api/dashboard")
    assert dash.status_code == 200
    assert dash.json()["pending_drafts_count"] >= 1

    # Fail during extraction/AI step and ensure uploaded file is unlinked
    from handler_app.services.certificate_service import CertificateService

    def fail_ai(*args, **kwargs):
        raise RuntimeError("Simulated AI failure")

    monkeypatch.setattr(CertificateService, "_extract_fields_with_ai", fail_ai)
    cert_dir = desktop_settings.uploads_dir / "certificates"
    before_files = {p.name for p in cert_dir.glob("*")} if cert_dir.exists() else set()

    pdf_bytes = _build_minimal_pdf_with_text("Certificate of Excellence in Python")
    with pytest.raises(RuntimeError, match="Simulated AI failure"):
        client.post(
            "/api/certificates/upload",
            files={"file": ("orphan_check.pdf", pdf_bytes, "application/pdf")},
            data={"attach_certificate_file": "true"},
        )
    after_files = {p.name for p in cert_dir.glob("*")} if cert_dir.exists() else set()
    assert after_files == before_files

