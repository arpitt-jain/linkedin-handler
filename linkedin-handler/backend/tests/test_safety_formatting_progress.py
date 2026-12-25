"""Tests for strict draft-first publishing safety, LinkedIn text formatting, and GitHub progress."""

from __future__ import annotations

import json
import time
from types import SimpleNamespace

import httpx
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from handler_app.api.deps import (
    get_optional_github_http_override,
    get_optional_linkedin_api_override,
    get_optional_ollama_override,
)
from handler_app.config import DesktopSettings
from handler_app.formatting import format_linkedin_post
from handler_app.models import AutomationSettings, PostRecord
from handler_app.services.github_service import GitHubProjectService
from tests.conftest import make_mock_linkedin_api_client, make_mock_ollama_client
from tests.test_linkedin_oauth_and_posts import _connect_linkedin


def test_format_linkedin_post_handles_markdown_unicode_urls_emails_and_hashtags() -> None:
    sample = (
        "## **Project Overview**\n\n"
        "Built __LinkedIn Handler__ for **Local AI** workflows (`qwen3.5:4b`).\n\n"
        "- FastAPI + *Electron* desktop client\n"
        "* Zero cloud keys required — supports snake_case_identifiers!\n"
        "> Quoted *highlight* here.\n\n"
        "**Café & Résumé — 日本語 🚀**\n\n"
        "Docs: [Project README](https://github.com/pratyush_dev/my__repo_v1#readme)\n"
        "Contact: dev_team@example.com\n\n"
        "```python\nprint('ok')\n```\n\n"
        "#LocalAI_2026 #Python"
    )

    formatted = format_linkedin_post(sample)

    assert "**" not in formatted
    assert "__" not in formatted.replace("my__repo", "")
    assert "```" not in formatted
    assert "`" not in formatted
    assert "𝗣𝗿𝗼𝗷𝗲𝗰𝘁 𝗢𝘃𝗲𝗿𝘃𝗶𝗲𝘄" in formatted
    assert "𝗟𝗶𝗻𝗸𝗲𝗱𝗜𝗻 𝗛𝗮𝗻𝗱𝗹𝗲𝗿" in formatted
    assert "𝗟𝗼𝗰𝗮𝗹 𝗔𝗜" in formatted
    assert "• FastAPI + Electron desktop client" in formatted
    assert "• Zero cloud keys required — supports snake_case_identifiers!" in formatted
    # Non-English characters & emoji must not be corrupted
    assert "Café" in formatted or "é" in formatted
    assert "日本語 🚀" in formatted
    # Links, emails, and hashtags remain intact
    assert "Project README (https://github.com/pratyush_dev/my__repo_v1#readme)" in formatted
    assert "dev_team@example.com" in formatted
    assert "#LocalAI_2026" in formatted
    assert "#Python" in formatted


def test_format_preview_endpoint_and_publishing_applies_formatter(
    client: TestClient, desktop_settings: DesktopSettings
) -> None:
    _connect_linkedin(client)

    preview = client.post(
        "/api/posts/format",
        json={"text": "**Project Overview**\n\n- Built with FastAPI\n#Python"},
    )
    assert preview.status_code == 200
    assert "**" not in preview.json()["formatted_text"]
    assert "𝗣𝗿𝗼𝗷𝗲𝗰𝘁 𝗢𝘃𝗲𝗿𝘃𝗶𝗲𝘄" in preview.json()["formatted_text"]

    sent_commentaries: list[str] = []
    li_api, _ = make_mock_linkedin_api_client(desktop_settings)
    orig_create_post = li_api.create_post

    def capture_post(*args, **kwargs):  # type: ignore[no-untyped-def]
        sent_commentaries.append(str(kwargs.get("commentary", "")))
        return orig_create_post(*args, **kwargs)

    li_api.create_post = capture_post  # type: ignore[method-assign]
    client.app.dependency_overrides[get_optional_linkedin_api_override] = lambda: li_api  # type: ignore[attr-defined]

    created = client.post(
        "/api/posts",
        json={"title": "**Launch**", "commentary": "**Hello World** from `Desktop`", "hashtags": []},
    )
    assert created.status_code == 201
    post_id = created.json()["id"]
    assert "**" not in created.json()["commentary"]

    # Unconfirmed publish is rejected
    unconfirmed = client.post(
        f"/api/posts/{post_id}/publish",
        json={"confirm_publish": False, "commentary": "**Updated Heading**"},
    )
    assert unconfirmed.status_code == 422
    assert sent_commentaries == []

    # Confirmed publish formats any newly edited markdown before calling LinkedIn API
    confirmed = client.post(
        f"/api/posts/{post_id}/publish",
        json={"confirm_publish": True, "commentary": "**Updated Heading**\n\nBody text"},
    )
    assert confirmed.status_code == 200
    assert len(sent_commentaries) == 1
    assert "**" not in sent_commentaries[0]
    assert "𝗨𝗽𝗱𝗮𝘁𝗲𝗱 𝗛𝗲𝗮𝗱𝗶𝗻𝗴" in sent_commentaries[0]

    # Repeat publish prevented (duplicate safety)
    dup_pub = client.post(f"/api/posts/{post_id}/publish", json={"confirm_publish": True})
    assert dup_pub.status_code == 422


def test_github_cannot_autopublish_even_if_db_row_had_legacy_flags(
    client: TestClient, db_session: Session, desktop_settings: DesktopSettings
) -> None:
    _connect_linkedin(client)

    # Simulate legacy DB row with auto_publish_github=True
    cfg = db_session.scalar(select(AutomationSettings).where(AutomationSettings.settings_key == "primary"))
    if cfg is None:
        client.get("/api/settings")
        cfg = db_session.scalar(select(AutomationSettings).where(AutomationSettings.settings_key == "primary"))
    assert cfg is not None
    cfg.auto_publish_github = True
    cfg.auto_publish_certificates = True
    cfg.auto_comment = True
    db_session.commit()

    # Settings read enforces False
    settings_json = client.get("/api/settings").json()
    assert settings_json["auto_publish_github"] is False
    assert settings_json["auto_publish_certificates"] is False
    assert settings_json["auto_comment"] is False

    # Also test discarding draft and protecting published posts
    draft = client.post("/api/posts", json={"title": "Temp", "commentary": "Discard me", "hashtags": []}).json()
    del_resp = client.delete(f"/api/posts/{draft['id']}")
    assert del_resp.status_code == 204


def test_in_flight_publishing_status_blocks_double_click_duplicate(
    client: TestClient, db_session: Session
) -> None:
    _connect_linkedin(client)
    draft = client.post("/api/posts", json={"title": "Test", "commentary": "Hello", "hashtags": []}).json()
    post_id = draft["id"]
    import uuid

    row = db_session.scalar(select(PostRecord).where(PostRecord.id == uuid.UUID(post_id)))
    assert row is not None
    row.status = "publishing"
    db_session.commit()

    second = client.post(f"/api/posts/{post_id}/publish", json={"confirm_publish": True})
    assert second.status_code == 422
    assert "already in progress" in second.json()["error"]["message"].lower()


def test_async_github_analysis_job_reports_stages_and_never_publishes(
    client: TestClient, db_session: Session, desktop_settings: DesktopSettings
) -> None:
    def gh_handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if url == "https://api.github.com/repos/octo/demo":
            return httpx.Response(
                200,
                json={
                    "full_name": "octo/demo",
                    "description": "Demo repo",
                    "topics": ["python"],
                    "default_branch": "main",
                    "private": False,
                    "stargazers_count": 5,
                },
            )
        if url == "https://api.github.com/repos/octo/demo/readme":
            return httpx.Response(200, text="# Demo Repo\nBuilt with FastAPI.")
        if url == "https://api.github.com/repos/octo/demo/languages":
            return httpx.Response(200, json={"Python": 4000})
        if url.startswith("https://api.github.com/repos/octo/demo/releases"):
            return httpx.Response(200, json=[])
        if url == "https://api.github.com/repos/octo/demo/contents":
            return httpx.Response(200, json=[{"name": "README.md"}])
        raise AssertionError(f"Unexpected URL: {url}")

    markdown_ollama = make_mock_ollama_client(desktop_settings)
    orig_parse = markdown_ollama.parse_structured

    def md_parse_structured(*, instructions, user_input, text_format, **kwargs):  # type: ignore[no-untyped-def]
        if text_format.__name__ == "GitHubAnnouncementAIOutput":
            parsed = text_format.model_validate(
                {
                    "title": "**octo/demo Release**",
                    "project_purpose": "Demonstrate safe draft-first LinkedIn publishing.",
                    "problem_solved": "Eliminates literal Markdown asterisks and premature publishing.",
                    "key_features": ["Draft-first workflow", "Unicode formatting"],
                    "technologies_used": ["Python", "FastAPI"],
                    "important_technical_work": ["Stage progress tracker"],
                    "post_text": (
                        "## **Project Overview**\n\n"
                        "Shipped **octo/demo** using __FastAPI__.\n\n"
                        "- Draft-first approval\n"
                        "https://github.com/octo/demo"
                    ),
                    "hashtags": ["#Python", "#FastAPI"],
                }
            )
            return SimpleNamespace(
                parsed=parsed,
                model_id="qwen3.5:4b",
                raw_json=json.dumps(parsed.model_dump()),
                usage=SimpleNamespace(model_id="qwen3.5:4b", total_tokens=100),
            )
        return orig_parse(
            instructions=instructions,
            user_input=user_input,
            text_format=text_format,
            **kwargs,
        )

    markdown_ollama.parse_structured = md_parse_structured  # type: ignore[method-assign]
    client.app.dependency_overrides[get_optional_ollama_override] = lambda: markdown_ollama  # type: ignore[attr-defined]
    client.app.dependency_overrides[get_optional_github_http_override] = lambda: httpx.Client(  # type: ignore[attr-defined]
        transport=httpx.MockTransport(gh_handler)
    )

    # Verify synchronous progress_callback emits every real stage in sequence
    from handler_app.schemas import GitHubAnalyzeRequest

    stages_direct: list[str] = []
    svc = GitHubProjectService(
        db_session,
        desktop_settings,
        ollama_client=markdown_ollama,
        http_client=httpx.Client(transport=httpx.MockTransport(gh_handler)),
    )
    direct_res = svc.analyze_and_prepare(
        GitHubAnalyzeRequest(repo_url="https://github.com/octo/demo", force_regenerate=True),
        progress_callback=lambda stage, *_a: stages_direct.append(stage),
    )
    assert direct_res.auto_published is False
    assert stages_direct == [
        "fetching_repository",
        "reading_readme",
        "inspecting_technologies",
        "analyzing_project",
        "generating_post",
        "preparing_draft",
    ]

    # Also verify async HTTP start + status polling end-to-end
    start = client.post("/api/github/analyze/start", json={"repo_url": "https://github.com/octo/demo"})
    assert start.status_code == 202
    job_id = start.json()["job_id"]

    final_status = None
    for _ in range(60):
        poll = client.get(f"/api/github/analyze/status/{job_id}")
        assert poll.status_code == 200
        body = poll.json()
        if body["status"] in {"completed", "failed"}:
            final_status = body
            break
        time.sleep(0.05)

    assert final_status is not None
    assert final_status["status"] == "completed", final_status
    assert final_status["stage_label"] == "Draft Ready"
    result = final_status["result"]
    assert result["auto_published"] is False
    assert result["post"]["status"] == "draft"
    assert "**" not in result["post"]["commentary"]
    assert "𝗣𝗿𝗼𝗷𝗲𝗰𝘁 𝗢𝘃𝗲𝗿𝘃𝗶𝗲𝘄" in result["post"]["commentary"]
