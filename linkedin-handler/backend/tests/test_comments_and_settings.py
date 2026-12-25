"""Tests for Comment Management, Automation Settings, and Dashboard metrics."""

from __future__ import annotations

from fastapi.testclient import TestClient

from handler_app.api.deps import get_optional_linkedin_api_override
from handler_app.config import DesktopSettings
from tests.conftest import make_mock_linkedin_api_client
from tests.test_linkedin_oauth_and_posts import _connect_linkedin


def test_comment_generation_approval_permission_error_and_retry(
    client: TestClient, desktop_settings: DesktopSettings
) -> None:
    _connect_linkedin(client)

    # Generate contextual comment
    gen = client.post(
        "/api/comments/generate",
        json={
            "post_url": "https://www.linkedin.com/posts/builder_local-ai-activity-7288001234567890123-abcd",
            "context_text": "Sharing how we run qwen3.5:4b locally for desktop automation.",
            "writing_style": "technical",
            "user_perspective": "Highlight latency and privacy benefits.",
        },
    )
    assert gen.status_code == 201
    comment = gen.json()
    assert comment["target_post_urn"] == "urn:li:activity:7288001234567890123"
    assert comment["status"] == "draft"

    # Edit comment
    edited = client.patch(
        f"/api/comments/{comment['id']}",
        json={"comment_text": "Great point on local inference latency and privacy!", "approve": True},
    )
    assert edited.status_code == 200
    assert edited.json()["status"] == "approved"

    # Simulate LinkedIn 403 permission denial (e.g. Community Management scope missing)
    denied_li, _ = make_mock_linkedin_api_client(desktop_settings, comment_status=403)
    client.app.dependency_overrides[get_optional_linkedin_api_override] = lambda: denied_li  # type: ignore[attr-defined]
    denied = client.post(
        f"/api/comments/{comment['id']}/publish",
        json={"confirm_submit": True},
    )
    assert denied.status_code == 403

    # Retry once permissions succeed
    ok_li, _ = make_mock_linkedin_api_client(desktop_settings, comment_status=201)
    client.app.dependency_overrides[get_optional_linkedin_api_override] = lambda: ok_li  # type: ignore[attr-defined]
    retried = client.post(f"/api/comments/{comment['id']}/retry")
    assert retried.status_code == 200
    assert retried.json()["status"] == "submitted"
    assert retried.json()["linkedin_comment_urn"] == "urn:li:comment:(urn:li:activity:123,999)"


def test_settings_and_dashboard_summary(client: TestClient) -> None:
    defaults = client.get("/api/settings").json()
    assert defaults["auto_comment"] is False
    assert defaults["pause_all_automation"] is False
    assert defaults["ollama_model"] == "qwen3.5:4b"

    updated = client.patch(
        "/api/settings",
        json={
            "default_tone": "technical",
            "preferred_language": "English",
            "max_hashtags": 3,
            "blocked_hashtags": ["hype"],
            "github_token": "ghp_secret_test_token_12345",
        },
    ).json()
    assert updated["default_tone"] == "technical"
    assert updated["max_hashtags"] == 3
    assert updated["github_token_configured"] is True
    assert "ghp_secret_test_token_12345" not in str(updated)

    dash = client.get("/api/dashboard").json()
    assert dash["ollama"]["model_available"] is True
    assert dash["ollama"]["model_id"] == "qwen3.5:4b"
    assert "total_posts_published" in dash
    assert "recent_audit_events" in dash
