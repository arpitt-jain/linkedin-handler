"""Tests for LinkedIn OAuth, Post Manager, media upload, scheduling, and retries."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from urllib.parse import parse_qs, urlparse

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from handler_app.api.deps import get_optional_linkedin_api_override
from handler_app.config import DesktopSettings
from handler_app.services.posts_service import PostsService
from tests.conftest import make_mock_linkedin_api_client


def _connect_linkedin(client: TestClient) -> None:
    start = client.post("/api/linkedin/oauth/start")
    assert start.status_code == 200
    auth_url = start.json()["authorization_url"]
    state = parse_qs(urlparse(auth_url).query)["state"][0]
    cb = client.get(f"/api/linkedin/oauth/callback?code=auth-code-1&state={state}")
    assert cb.status_code == 200
    assert "Connected as Pratyush Developer" in cb.text

    # Single-use CSRF state replay must be rejected
    replay = client.get(f"/api/linkedin/oauth/callback?code=auth-code-1&state={state}")
    assert replay.status_code == 403


def test_oauth_account_lifecycle_and_permissions(client: TestClient) -> None:
    before = client.get("/api/account").json()
    assert before["connected"] is False
    assert before["oauth_configured"] is True

    _connect_linkedin(client)
    acc = client.get("/api/account").json()
    assert acc["connected"] is True
    assert acc["display_name"] == "Pratyush Developer"
    assert acc["can_publish"] is True
    assert "w_member_social" in acc["granted_scopes"]
    restricted = [p for p in acc["permissions"] if p["status"] == "restricted_by_linkedin"]
    assert len(restricted) == 1

    refreshed = client.post("/api/linkedin/oauth/refresh")
    assert refreshed.status_code == 200
    assert refreshed.json()["connected"] is True

    disc = client.post("/api/linkedin/disconnect")
    assert disc.status_code == 200
    assert disc.json()["connected"] is False


def test_post_manager_ai_media_publish_schedule_and_retry(
    client: TestClient, db_session: Session, desktop_settings: DesktopSettings
) -> None:
    _connect_linkedin(client)

    # AI-generated post
    gen = client.post(
        "/api/posts/generate",
        json={"topic": "Desktop AI with Ollama", "post_format": "technical"},
    )
    assert gen.status_code == 201
    post_id = gen.json()["id"]
    assert gen.json()["status"] == "draft"

    # Attach valid PNG media
    png_bytes = b"\x89PNG\r\n\x1a\n" + b"\x00" * 64
    media = client.post(
        f"/api/posts/{post_id}/media",
        files={"file": ("demo.png", png_bytes, "image/png")},
    )
    assert media.status_code == 200
    assert media.json()["media_kind"] == "image"

    # Publish requires explicit confirm_publish
    rejected = client.post(f"/api/posts/{post_id}/publish", json={"confirm_publish": False})
    assert rejected.status_code == 422

    # Confirmed publish succeeds and stores LinkedIn URN
    pub = client.post(f"/api/posts/{post_id}/publish", json={"confirm_publish": True})
    assert pub.status_code == 200
    assert pub.json()["status"] == "published"
    assert pub.json()["linkedin_post_urn"] == "urn:li:share:555000111"
    assert pub.json()["linkedin_media_urn"] == "urn:li:image:img-99"

    # Duplicate publish prevented
    dup = client.post(f"/api/posts/{post_id}/publish", json={"confirm_publish": True})
    assert dup.status_code == 422

    # Schedule a manual post and run scheduler execution
    manual = client.post(
        "/api/posts",
        json={"title": "Scheduled Test", "commentary": "Scheduled desktop post test."},
    ).json()
    future = (datetime.now(UTC) + timedelta(minutes=5)).isoformat()
    sched = client.post(
        f"/api/posts/{manual['id']}/schedule",
        json={"confirm_publish": True, "scheduled_at": future},
    )
    assert sched.status_code == 200
    assert sched.json()["status"] == "scheduled"

    # Force scheduled_at into the past in DB and trigger scheduler tick
    from uuid import UUID

    from sqlalchemy import select

    from handler_app.models import PostRecord

    row = db_session.scalar(select(PostRecord).where(PostRecord.id == UUID(manual["id"])))
    assert row is not None
    row.scheduled_at = datetime.now(UTC) - timedelta(seconds=5)
    db_session.commit()

    li_api, _ = make_mock_linkedin_api_client(desktop_settings)
    svc = PostsService(db_session, desktop_settings, linkedin_service=None)
    svc.linkedin._explicit_api_client = li_api
    count = svc.execute_due_scheduled_posts()
    assert count == 1

    # Failed post retry flow (non-ambiguous 429 rate-limit)
    failing_li, _ = make_mock_linkedin_api_client(desktop_settings, post_status=429)
    client.app.dependency_overrides[get_optional_linkedin_api_override] = lambda: failing_li  # type: ignore[attr-defined]
    fail_draft = client.post(
        "/api/posts",
        json={"title": "Retry Test", "commentary": "Will fail once then retry."},
    ).json()
    failed_resp = client.post(
        f"/api/posts/{fail_draft['id']}/publish",
        json={"confirm_publish": True},
    )
    assert failed_resp.status_code == 429

    # Restore working mock client and retry
    ok_li, _ = make_mock_linkedin_api_client(desktop_settings, post_status=201)
    client.app.dependency_overrides[get_optional_linkedin_api_override] = lambda: ok_li  # type: ignore[attr-defined]
    retried = client.post(f"/api/posts/{fail_draft['id']}/retry")
    assert retried.status_code == 200
    assert retried.json()["status"] == "published"
    assert retried.json()["retry_count"] == 1


def test_oauth_denied_then_connected_disconnect_and_token_expiry_preserve_audit_history(
    client: TestClient, db_session: Session, desktop_settings: DesktopSettings
) -> None:
    from sqlalchemy import select

    from handler_app.models import LinkedInConnection

    # 1. Previously denied OAuth attempt records audit reason without corrupting subsequent success
    start1 = client.post("/api/linkedin/oauth/start").json()
    state1 = parse_qs(urlparse(start1["authorization_url"]).query)["state"][0]
    denied_cb = client.get(
        f"/api/linkedin/oauth/callback?error=invalid_scope&error_description=The+requested+permission+scope+is+not+valid&state={state1}"
    )
    assert denied_cb.status_code == 400

    # 2. Subsequent OAuth succeeds -> current account connected, last_error cleared, audit preserved
    _connect_linkedin(client)
    acc = client.get("/api/account").json()
    assert acc["connected"] is True
    assert acc["status"] == "connected"
    assert acc["display_name"] == "Pratyush Developer"
    assert acc["last_error"] is None

    audit = client.get("/api/audit?limit=20").json()
    denied_events = [ev for ev in audit if ev["action"] == "linkedin.oauth.denied"]
    connected_events = [ev for ev in audit if ev["action"] == "linkedin.oauth.connected"]
    assert len(denied_events) == 1
    assert denied_events[0]["details"]["reason"] == "The requested permission scope is not valid"
    assert len(connected_events) == 1

    # 3. Token expiration transitions current connection without deleting audit history
    conn = db_session.scalar(select(LinkedInConnection).where(LinkedInConnection.profile_key == "primary"))
    assert conn is not None
    conn.token_expires_at = datetime.now(UTC) - timedelta(minutes=5)
    db_session.commit()

    exp_acc = client.get("/api/account").json()
    assert exp_acc["connected"] is False
    assert exp_acc["status"] == "expired"
    assert exp_acc["token_expired"] is True
    assert exp_acc["last_error"] is not None

    # 4. Disconnect preserves historical connected and denied events in audit trail
    disc = client.post("/api/linkedin/disconnect").json()
    assert disc["connected"] is False
    assert disc["status"] == "disconnected"
    audit_after = client.get("/api/audit?limit=20").json()
    actions = [ev["action"] for ev in audit_after]
    assert "linkedin.oauth.denied" in actions
    assert "linkedin.oauth.connected" in actions
    assert "linkedin.oauth.disconnected" in actions

    # 5. Revoked token during post publish marks connection expired & keeps audit trail intact
    _connect_linkedin(client)
    revoked_li, _ = make_mock_linkedin_api_client(desktop_settings, post_status=401)
    client.app.dependency_overrides[get_optional_linkedin_api_override] = lambda: revoked_li  # type: ignore[attr-defined]
    draft = client.post(
        "/api/posts",
        json={"title": "Revoked check", "commentary": "Testing 401 token revocation."},
    ).json()
    pub_401 = client.post(f"/api/posts/{draft['id']}/publish", json={"confirm_publish": True})
    assert pub_401.status_code == 401
    revoked_acc = client.get("/api/account").json()
    assert revoked_acc["connected"] is False
    assert revoked_acc["status"] == "expired"
