"""Tests for Certificate-to-LinkedIn and GitHub Project-to-LinkedIn draft-first safety."""

from __future__ import annotations

import httpx
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from handler_app.api.deps import get_optional_ollama_override
from handler_app.config import DesktopSettings
from handler_app.services.github_service import GitHubProjectService
from tests.conftest import make_mock_linkedin_api_client, make_mock_ollama_client
from tests.test_linkedin_oauth_and_posts import _connect_linkedin
from tests.test_security_and_ocr import _build_minimal_pdf_with_text


def test_certificate_upload_dedup_verification_and_explicit_publish(
    client: TestClient, desktop_settings: DesktopSettings
) -> None:
    _connect_linkedin(client)

    # Attempt to enable Auto Publish in settings -> MUST remain False
    cfg_resp = client.patch("/api/settings", json={"auto_publish_certificates": True}).json()
    assert cfg_resp["auto_publish_certificates"] is False

    # 1) Uncertain certificate extraction MUST block post generation and ask user to verify
    uncertain_ollama = make_mock_ollama_client(desktop_settings, uncertain_cert=True)
    client.app.dependency_overrides[get_optional_ollama_override] = lambda: uncertain_ollama  # type: ignore[attr-defined]

    pdf1 = _build_minimal_pdf_with_text("Blurry scanned cert text 1234567890")
    resp1 = client.post(
        "/api/certificates/upload",
        files={"file": ("uncertain_cert.pdf", pdf1, "application/pdf")},
        data={"attach_certificate_file": "true"},
    )
    assert resp1.status_code == 201
    body1 = resp1.json()
    assert body1["certificate"]["needs_verification"] is True
    assert body1["auto_published"] is False
    assert body1["post"] is None

    # 2) Restore normal Ollama mock and verify fields -> creates DRAFT only (no auto-publish)
    client.app.dependency_overrides[get_optional_ollama_override] = lambda: make_mock_ollama_client(desktop_settings)  # type: ignore[attr-defined]
    cert_id = body1["certificate"]["id"]
    verify = client.post(
        f"/api/certificates/{cert_id}/verify",
        json={
            "certificate_title": "Verified Cloud Certificate",
            "issuing_organization": "Cloud Academy",
            "recipient_name": "Pratyush Developer",
            "issue_date": "2026-11-15",
            "skills_topics": ["Cloud", "Linux"],
            "attach_certificate_file": True,
            "regenerate_post": True,
            "auto_publish_if_enabled": True,
        },
    )
    assert verify.status_code == 200
    assert verify.json()["auto_published"] is False
    assert verify.json()["post"]["status"] == "draft"
    assert verify.json()["post"]["linkedin_post_urn"] is None
    post_id = verify.json()["post"]["id"]

    # Explicit confirmation publishes to LinkedIn
    pub = client.post(f"/api/posts/{post_id}/publish", json={"confirm_publish": True})
    assert pub.status_code == 200
    assert pub.json()["status"] == "published"
    assert pub.json()["linkedin_post_urn"] == "urn:li:share:555000111"
    assert pub.json()["linkedin_media_urn"] == "urn:li:document:doc-77"

    # 3) Duplicate upload (same SHA-256 hash) is prevented!
    dup = client.post(
        "/api/certificates/upload",
        files={"file": ("duplicate_name.pdf", pdf1, "application/pdf")},
        data={"attach_certificate_file": "true"},
    )
    assert dup.status_code == 201
    assert dup.json()["duplicate_detected"] is True
    assert dup.json()["auto_published"] is False

    # 4) Uploading another clean certificate stops at draft status
    pdf2 = _build_minimal_pdf_with_text(
        "AWS Certified Solutions Architect - Amazon Web Services - Pratyush"
    )
    draft_resp = client.post(
        "/api/certificates/upload",
        files={"file": ("aws_cert.pdf", pdf2, "application/pdf")},
        data={"attach_certificate_file": "true"},
    )
    assert draft_resp.status_code == 201
    assert draft_resp.json()["auto_published"] is False
    assert draft_resp.json()["post"]["status"] == "draft"


def test_github_url_validation_and_draft_only_analysis(
    client: TestClient, db_session: Session, desktop_settings: DesktopSettings
) -> None:
    _connect_linkedin(client)

    # Reject non-GitHub / private URLs
    bad = client.post("/api/github/analyze", json={"repo_url": "http://127.0.0.1:8000/secret"})
    assert bad.status_code == 422

    bad_li = client.post(
        "/api/github/analyze", json={"repo_url": "https://www.linkedin.com/in/someone"}
    )
    assert bad_li.status_code == 422

    # Mock GitHub REST API
    def gh_handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if url == "https://api.github.com/repos/pratyush/linkedin-handler":
            return httpx.Response(
                200,
                json={
                    "full_name": "pratyush/linkedin-handler",
                    "description": "Local AI LinkedIn desktop assistant",
                    "topics": ["electron", "fastapi", "ollama"],
                    "default_branch": "main",
                    "private": False,
                    "stargazers_count": 42,
                },
            )
        if url == "https://api.github.com/repos/pratyush/linkedin-handler/readme":
            return httpx.Response(200, text="# LinkedIn Handler\nDesktop app using FastAPI and Ollama.")
        if url == "https://api.github.com/repos/pratyush/linkedin-handler/languages":
            return httpx.Response(200, json={"Python": 12000, "TypeScript": 8000})
        if url.startswith("https://api.github.com/repos/pratyush/linkedin-handler/releases"):
            return httpx.Response(200, json=[{"tag_name": "v1.0.0", "name": "Desktop Release"}])
        if url == "https://api.github.com/repos/pratyush/linkedin-handler/contents":
            return httpx.Response(200, json=[{"name": "README.md"}, {"name": "electron"}])
        raise AssertionError(f"Unexpected GitHub URL: {url}")

    # Attempt to enable Auto Publish for GitHub -> MUST stay False
    cfg_resp = client.patch("/api/settings", json={"auto_publish_github": True}).json()
    assert cfg_resp["auto_publish_github"] is False

    post_calls: list[str] = []
    li_api, _ = make_mock_linkedin_api_client(desktop_settings)
    orig_create_post = li_api.create_post

    def tracking_create_post(*args, **kwargs):  # type: ignore[no-untyped-def]
        post_calls.append("called")
        return orig_create_post(*args, **kwargs)

    li_api.create_post = tracking_create_post  # type: ignore[method-assign]

    svc = GitHubProjectService(
        db_session,
        desktop_settings,
        ollama_client=make_mock_ollama_client(desktop_settings),
        http_client=httpx.Client(transport=httpx.MockTransport(gh_handler)),
    )
    svc.linkedin._explicit_api_client = li_api

    from handler_app.schemas import GitHubAnalyzeRequest

    res = svc.analyze_and_prepare(
        GitHubAnalyzeRequest(repo_url="https://github.com/pratyush/linkedin-handler")
    )
    assert res.auto_published is False
    assert post_calls == []
    assert res.project.repo_full_name == "pratyush/linkedin-handler"
    assert res.project.status == "draft_ready"
    assert res.post is not None
    assert res.post.status == "draft"
    assert res.post.linkedin_post_urn is None
    assert "https://github.com/pratyush/linkedin-handler" in res.post.commentary
