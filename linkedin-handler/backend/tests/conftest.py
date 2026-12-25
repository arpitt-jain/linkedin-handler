"""Pytest fixtures for LinkedIn Handler desktop backend tests (mocked LinkedIn & Ollama)."""

from __future__ import annotations

import json
from collections.abc import Generator
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session, sessionmaker

import handler_app.models  # noqa: F401
from handler_app.api.deps import get_optional_linkedin_api_override, get_optional_ollama_override
from handler_app.config import DesktopSettings, get_desktop_settings
from handler_app.db import Base, build_desktop_engine, get_db
from handler_app.main import create_desktop_app
from handler_app.pilot_reuse import LinkedInAPIClient, OllamaClient


def make_mock_linkedin_api_client(
    settings: DesktopSettings,
    *,
    scope: str = "openid profile email w_member_social",
    post_status: int = 201,
    comment_status: int = 201,
    doc_init_status: int = 200,
) -> tuple[LinkedInAPIClient, httpx.Client]:
    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if url.startswith("https://www.linkedin.com/oauth/v2/accessToken"):
            return httpx.Response(
                200,
                json={
                    "access_token": "mock-li-access-token-secret",
                    "expires_in": 5184000,
                    "refresh_token": "mock-li-refresh-token-secret",
                    "refresh_token_expires_in": 31536000,
                    "scope": scope,
                },
            )
        if url == "https://api.linkedin.com/v2/userinfo":
            return httpx.Response(
                200,
                json={
                    "sub": "member-007",
                    "name": "Pratyush Developer",
                    "email": "pratyush@example.com",
                    "picture": "https://media.licdn.com/avatar.png",
                },
            )
        if url.startswith("https://api.linkedin.com/rest/images"):
            return httpx.Response(
                200,
                json={
                    "value": {
                        "uploadUrl": "https://api.linkedin.com/mediaUpload/img-99",
                        "image": "urn:li:image:img-99",
                    }
                },
            )
        if url.startswith("https://api.linkedin.com/rest/documents"):
            if doc_init_status >= 400:
                return httpx.Response(doc_init_status, json={"message": "Doc init rejected"})
            return httpx.Response(
                200,
                json={
                    "value": {
                        "uploadUrl": "https://api.linkedin.com/mediaUpload/doc-77",
                        "document": "urn:li:document:doc-77",
                    }
                },
            )
        if url.startswith("https://api.linkedin.com/mediaUpload/"):
            return httpx.Response(201)
        if url == "https://api.linkedin.com/rest/posts":
            if post_status >= 400:
                return httpx.Response(post_status, json={"message": "LinkedIn rejected post"})
            return httpx.Response(
                post_status,
                headers={"x-restli-id": "urn:li:share:555000111"},
            )
        if "/socialActions/" in url and url.endswith("/comments"):
            if comment_status >= 400:
                return httpx.Response(comment_status, json={"message": "Insufficient comment scope"})
            return httpx.Response(
                comment_status,
                headers={"x-restli-id": "urn:li:comment:(urn:li:activity:123,999)"},
                json={"id": "999"},
            )
        raise AssertionError(f"Unexpected LinkedIn mock URL: {url}")

    http_client = httpx.Client(transport=httpx.MockTransport(handler))
    li_client = LinkedInAPIClient(settings.to_pilot_settings(), http_client=http_client)
    return li_client, http_client


def make_mock_ollama_client(
    settings: DesktopSettings,
    *,
    uncertain_cert: bool = False,
) -> OllamaClient:
    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if url.endswith("/api/tags"):
            return httpx.Response(200, json={"models": [{"name": "qwen3.5:4b"}]})
        if url.endswith("/api/chat"):
            body = json.loads(request.content.decode("utf-8"))
            schema_props = body.get("format", {}).get("properties", {})
            if "certificate_title" in schema_props:
                payload = (
                    {
                        "certificate_title": "",
                        "issuing_organization": "",
                        "recipient_name": "",
                        "issue_date": "",
                        "credential_id": "",
                        "skills_topics": [],
                        "uncertain_fields": ["certificate_title", "issuing_organization"],
                        "confidence_notes": "Low OCR confidence.",
                    }
                    if uncertain_cert
                    else {
                        "certificate_title": "AWS Certified Solutions Architect",
                        "issuing_organization": "Amazon Web Services",
                        "recipient_name": "Pratyush Developer",
                        "issue_date": "2026-10-01",
                        "credential_id": "AWS-12345",
                        "skills_topics": ["Cloud Architecture", "AWS", "IAM"],
                        "uncertain_fields": [],
                        "confidence_notes": "All key fields clearly present.",
                    }
                )
            elif "grounded_facts" in schema_props:
                payload = {
                    "title": "AWS Solutions Architect Achievement",
                    "post_text": "Excited to share that I completed the AWS Certified Solutions Architect credential from Amazon Web Services, deepening my cloud architecture and IAM skills.",
                    "hashtags": ["AWS", "CloudArchitecture", "Certification"],
                    "grounded_facts": ["AWS Certified Solutions Architect", "Amazon Web Services"],
                }
            elif "evidence_items" in schema_props:
                payload = {
                    "purpose": "Desktop LinkedIn automation tool powered by local Ollama.",
                    "technologies": ["Python", "FastAPI", "Electron", "TypeScript"],
                    "architecture": "Electron renderer communicating with FastAPI local server.",
                    "features": ["Certificate OCR", "GitHub Project Analysis", "Post Scheduling"],
                    "technical_challenges": ["OAuth CSRF protection on desktop"],
                    "implementation_decisions": ["Local SQLite with Fernet encryption"],
                    "development_status": "active",
                    "verifiable_achievements": ["Official LinkedIn OAuth integration"],
                    "evidence_items": [
                        {
                            "category": "feature",
                            "claim_text": "Uses FastAPI and Electron for desktop LinkedIn management.",
                            "source_reference": "README.md",
                            "provenance": "verified_fact",
                        }
                    ],
                }
            elif "important_technical_work" in schema_props:
                payload = {
                    "title": "Introducing LinkedIn Handler Desktop",
                    "project_purpose": "Local AI-powered LinkedIn desktop assistant.",
                    "problem_solved": "Eliminates manual post drafting for certificates and repos.",
                    "key_features": ["Certificate OCR", "GitHub Analysis"],
                    "technologies_used": ["Python", "FastAPI", "Electron"],
                    "important_technical_work": ["Encrypted OAuth tokens at rest"],
                    "post_text": "Built LinkedIn Handler, a local AI-powered desktop app using Python, FastAPI, and Electron to turn certificates and GitHub repos into grounded LinkedIn posts.",
                    "hashtags": ["OpenSource", "Python", "Electron"],
                }
            elif "hooks" in schema_props:
                payload = {
                    "title": "Local AI Engineering Notes",
                    "hooks": ["Why local models shine for desktop tools", "Building private AI workflows"],
                    "tone": "authentic",
                    "short_version": "Running qwen3.5:4b locally keeps personal workflows private and fast.",
                    "long_version": "Running qwen3.5:4b locally via Ollama keeps personal LinkedIn workflows private, deterministic, and zero-cost while preserving human review.",
                    "hashtags": ["LocalAI", "Ollama", "SoftwareEngineering"],
                    "angle_explanation": "Focuses on privacy and reliability.",
                    "supporting_evidence": ["User topic notes"],
                }
            elif "supporting_evidence" in schema_props:
                payload = {
                    "title": "Local AI Engineering Notes",
                    "post_text": "Running qwen3.5:4b locally via embedded llama.cpp keeps personal LinkedIn workflows private, deterministic, and zero-cost while preserving human review.",
                    "hashtags": ["LocalAI", "LlamaCpp", "SoftwareEngineering"],
                    "supporting_evidence": ["User topic notes"],
                }
            elif "options" in schema_props:
                payload = {
                    "options": [
                        {
                            "tone": "thoughtful",
                            "title": "Insightful Perspective",
                            "body": "Great breakdown of local inference tradeoffs—keeping data on-device makes a huge difference for personal tooling.",
                            "rationale": "Engages directly with the post theme.",
                        }
                    ],
                    "safety_note": "Review before publishing to LinkedIn.",
                }
            else:
                raise AssertionError(f"Unhandled Ollama schema keys: {list(schema_props)}")

            return httpx.Response(
                200,
                json={
                    "model": "qwen3.5:4b",
                    "message": {"content": json.dumps(payload)},
                    "done_reason": "stop",
                    "prompt_eval_count": 50,
                    "eval_count": 80,
                },
            )
        raise AssertionError(f"Unexpected Ollama URL: {url}")

    return OllamaClient(
        settings.to_pilot_settings(),
        http_client=httpx.Client(transport=httpx.MockTransport(handler)),
    )


@pytest.fixture()
def desktop_settings(tmp_path: Path) -> DesktopSettings:
    db_file = tmp_path / "test_desktop.db"
    return DesktopSettings(
        _env_file=None,
        environment="test",
        desktop_api_secret="test-desktop-ipc-secret-token",
        database_url=f"sqlite:///{db_file.as_posix()}",
        ollama_base_url="http://localhost:11434",
        ollama_model="qwen3.5:4b",
        linkedin_client_id="li-test-client",
        linkedin_client_secret="li-test-secret",
        linkedin_redirect_uri="http://127.0.0.1:8765/api/linkedin/oauth/callback",
        linkedin_token_encryption_key="test-fernet-passphrase-for-desktop-32bytes",
    )


@pytest.fixture()
def db_session(desktop_settings: DesktopSettings) -> Generator[Session]:
    engine = build_desktop_engine(desktop_settings.resolved_database_url)
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)
    factory = sessionmaker(bind=engine, autoflush=False, autocommit=False, expire_on_commit=False)
    db = factory()
    try:
        yield db
    finally:
        db.close()
        Base.metadata.drop_all(bind=engine)
        engine.dispose()


@pytest.fixture()
def client(
    db_session: Session,
    desktop_settings: DesktopSettings,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> Generator[TestClient]:
    monkeypatch.setenv("LINKEDIN_HANDLER_DATA_DIR", str(tmp_path / "appdata"))
    li_api, _ = make_mock_linkedin_api_client(desktop_settings)
    ollama = make_mock_ollama_client(desktop_settings)

    app = create_desktop_app(enable_scheduler=False, init_db_on_startup=False)
    app.dependency_overrides[get_db] = lambda: db_session
    app.dependency_overrides[get_desktop_settings] = lambda: desktop_settings
    app.dependency_overrides[get_optional_linkedin_api_override] = lambda: li_api
    app.dependency_overrides[get_optional_ollama_override] = lambda: ollama

    with TestClient(app) as tc:
        tc.headers.update({"X-Desktop-Token": desktop_settings.desktop_api_secret})
        yield tc

    app.dependency_overrides.clear()
