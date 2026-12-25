"""Pass 2 hardening tests: OAuth edge cases, DPAPI, corrupt files, ambiguous retries, brand profile."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from handler_app.api.deps import get_optional_linkedin_api_override
from handler_app.config import DesktopSettings, load_or_create_machine_key
from handler_app.dpapi import dpapi_protect, dpapi_unprotect
from handler_app.models import LinkedInConnection, PostRecord
from handler_app.pilot_reuse import DomainValidationError, LinkedInAPIClient
from handler_app.services.ocr_service import extract_certificate_text
from tests.conftest import make_mock_linkedin_api_client


def test_dpapi_roundtrip_and_legacy_migration(tmp_path: Path) -> None:
    secret = b"super-secret-machine-key-material-32bytes"
    protected = dpapi_protect(secret)
    assert secret not in protected
    assert dpapi_unprotect(protected) == secret

    # Legacy plaintext .master.key automatically migrates to .master.key.dpapi
    legacy_file = tmp_path / ".master.key"
    legacy_val = "legacy-32-byte-secret-key-for-migration-test"
    legacy_file.write_text(legacy_val, encoding="utf-8")

    loaded = load_or_create_machine_key(tmp_path)
    assert loaded == legacy_val
    assert not legacy_file.exists()
    assert (tmp_path / ".master.key.dpapi").is_file()


def test_oauth_cancel_invalid_state_missing_scope_expired_and_invalid_client(
    client: TestClient, db_session: Session, desktop_settings: DesktopSettings
) -> None:
    # 1) Invalid state rejected with 403
    bad_state = client.get("/api/linkedin/oauth/callback?code=abc&state=forged-state")
    assert bad_state.status_code == 403

    # 2) User cancels authorization
    start1 = client.post("/api/linkedin/oauth/start").json()
    state1 = parse_qs(urlparse(start1["authorization_url"]).query)["state"][0]
    cancelled = client.get(
        f"/api/linkedin/oauth/callback?error=user_cancelled_authorize&error_description=User+denied&state={state1}"
    )
    assert cancelled.status_code == 400
    assert "User denied" in cancelled.text

    # 3) Missing w_member_social scope disables publishing/commenting
    limited_li, _ = make_mock_linkedin_api_client(desktop_settings, scope="openid profile email")
    client.app.dependency_overrides[get_optional_linkedin_api_override] = lambda: limited_li  # type: ignore[attr-defined]
    start2 = client.post("/api/linkedin/oauth/start").json()
    state2 = parse_qs(urlparse(start2["authorization_url"]).query)["state"][0]
    cb2 = client.get(f"/api/linkedin/oauth/callback?code=code2&state={state2}")
    assert cb2.status_code == 200

    acc = client.get("/api/account").json()
    assert acc["connected"] is True
    assert acc["can_publish"] is False
    assert acc["can_comment"] is False
    assert "w_member_social" in acc["missing_permissions"]

    # Attempting to publish without w_member_social fails cleanly (403)
    draft = client.post(
        "/api/posts",
        json={"title": "No Scope", "commentary": "Should be blocked."},
    ).json()
    pub = client.post(f"/api/posts/{draft['id']}/publish", json={"confirm_publish": True})
    assert pub.status_code == 403

    # 4) Expired access token flips status to expired and blocks publish
    conn = db_session.scalar(select(LinkedInConnection))
    assert conn is not None
    conn.token_expires_at = datetime.now(UTC) - timedelta(minutes=5)
    db_session.commit()

    exp_acc = client.get("/api/account").json()
    assert exp_acc["token_expired"] is True
    assert exp_acc["connected"] is False

    # 5) Invalid client credentials on token exchange surfaces 401/error cleanly
    def bad_secret_handler(request: httpx.Request) -> httpx.Response:
        if str(request.url).startswith("https://www.linkedin.com/oauth/v2/accessToken"):
            return httpx.Response(401, json={"error": "invalid_client", "error_description": "Bad client secret"})
        raise AssertionError(f"Unexpected URL {request.url}")

    bad_li = LinkedInAPIClient(
        desktop_settings.to_pilot_settings(),
        http_client=httpx.Client(transport=httpx.MockTransport(bad_secret_handler)),
    )
    client.app.dependency_overrides[get_optional_linkedin_api_override] = lambda: bad_li  # type: ignore[attr-defined]
    start3 = client.post("/api/linkedin/oauth/start").json()
    state3 = parse_qs(urlparse(start3["authorization_url"]).query)["state"][0]
    cb3 = client.get(f"/api/linkedin/oauth/callback?code=code3&state={state3}")
    assert cb3.status_code == 401


def test_corrupt_pdf_and_missing_post_urn_and_ambiguous_retry(
    client: TestClient, db_session: Session, desktop_settings: DesktopSettings
) -> None:
    # Corrupt PDF raises DomainValidationError cleanly
    with pytest.raises(DomainValidationError):
        extract_certificate_text(
            raw_bytes=b"%PDF-1.4\ncorrupted-garbage-bytes",
            mime_type="application/pdf",
            settings=desktop_settings,
        )

    # Connect full scope account
    ok_li, _ = make_mock_linkedin_api_client(desktop_settings)
    client.app.dependency_overrides[get_optional_linkedin_api_override] = lambda: ok_li  # type: ignore[attr-defined]
    start = client.post("/api/linkedin/oauth/start").json()
    state = parse_qs(urlparse(start["authorization_url"]).query)["state"][0]
    assert client.get(f"/api/linkedin/oauth/callback?code=ok&state={state}").status_code == 200

    # LinkedIn 201 without x-restli-id MUST NOT mark as published
    def no_urn_handler(request: httpx.Request) -> httpx.Response:
        if str(request.url) == "https://api.linkedin.com/rest/posts":
            return httpx.Response(201)  # Missing x-restli-id!
        raise AssertionError(f"Unexpected URL {request.url}")

    no_urn_li = LinkedInAPIClient(
        desktop_settings.to_pilot_settings(),
        http_client=httpx.Client(transport=httpx.MockTransport(no_urn_handler)),
    )
    client.app.dependency_overrides[get_optional_linkedin_api_override] = lambda: no_urn_li  # type: ignore[attr-defined]

    draft = client.post(
        "/api/posts",
        json={"title": "Missing URN", "commentary": "Verify missing URN guard."},
    ).json()
    no_urn_pub = client.post(f"/api/posts/{draft['id']}/publish", json={"confirm_publish": True})
    assert no_urn_pub.status_code == 502

    # Simulate 502 ambiguous outcome -> blind retry without confirmation must be blocked
    fail_502_li, _ = make_mock_linkedin_api_client(desktop_settings, post_status=502)
    client.app.dependency_overrides[get_optional_linkedin_api_override] = lambda: fail_502_li  # type: ignore[attr-defined]
    pub_502 = client.post(f"/api/posts/{draft['id']}/publish", json={"confirm_publish": True})
    assert pub_502.status_code == 503

    from uuid import UUID

    row = db_session.scalar(select(PostRecord).where(PostRecord.id == UUID(draft["id"])))
    assert row is not None
    assert row.ambiguous_outcome is True
    assert row.status == "failed"

    client.app.dependency_overrides[get_optional_linkedin_api_override] = lambda: ok_li  # type: ignore[attr-defined]
    blocked_retry = client.post(f"/api/posts/{draft['id']}/retry")
    assert blocked_retry.status_code == 422

    confirmed_retry = client.post(
        f"/api/posts/{draft['id']}/retry",
        json={"confirm_ambiguous_retry": True},
    )
    assert confirmed_retry.status_code == 200
    assert confirmed_retry.json()["status"] == "published"


def test_personal_brand_profile_and_onboarding_endpoints(client: TestClient) -> None:
    prof = client.get("/api/profile").json()
    assert prof["preferred_language"] == "English"

    updated = client.put(
        "/api/profile",
        json={
            "full_name": "Pratyush",
            "headline": "Software & AI Engineer",
            "professional_background": "Building local-first AI developer tools.",
            "skills": ["Python", "FastAPI", "Electron"],
            "preferred_tone": "technical",
            "writing_style": "direct and evidence-backed",
            "preferred_language": "English",
            "project_history_summary": "LinkedIn Handler desktop assistant",
        },
    ).json()
    assert updated["full_name"] == "Pratyush"
    assert "Electron" in updated["skills"]

    s = client.patch("/api/settings", json={"onboarding_completed": True}).json()
    assert s["onboarding_completed"] is True
