"""Tests for Ollama length-truncation recovery, compact GitHub context, and atomic DB failure."""

from __future__ import annotations

import json

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from handler_app.ai_desktop import DesktopAILengthError, DesktopOllamaClient
from handler_app.api.deps import get_optional_ollama_override
from handler_app.config import DesktopSettings
from handler_app.models import GitHubProjectRecord, PostRecord
from handler_app.schemas import GitHubAnalyzeRequest
from handler_app.services.github_service import GitHubProjectService, compact_readme_for_ai


def test_compact_readme_strips_badges_html_and_caps_size() -> None:
    noisy = (
        "<!-- hidden comment -->\n"
        "[![Build](https://img.shields.io/badge/build-passing-green)](https://ci.example.com)\n"
        "<p align=\"center\"><img src=\"logo.png\" width=\"200\"/></p>\n"
        "# Project Alpha\n\n"
        + ("Detailed architecture documentation line.\n" * 400)
    )
    compacted = compact_readme_for_ai(noisy, max_chars=2500)
    assert "hidden comment" not in compacted
    assert "shields.io" not in compacted
    assert "<img" not in compacted
    assert "# Project Alpha" in compacted
    assert len(compacted) <= 2600


def test_desktop_ollama_retries_once_on_length_and_recovers(
    desktop_settings: DesktopSettings,
) -> None:
    attempts: list[int] = []

    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content.decode("utf-8"))
        num_predict = int(body["options"]["num_predict"])
        attempts.append(num_predict)
        if len(attempts) == 1:
            return httpx.Response(
                200,
                json={
                    "model": "qwen3.5:4b",
                    "message": {"content": '{"title": "Truncated announcement", "project_purpose": "Half'},
                    "done_reason": "length",
                    "prompt_eval_count": 900,
                    "eval_count": num_predict,
                },
            )
        return httpx.Response(
            200,
            json={
                "model": "qwen3.5:4b",
                "message": {
                    "content": json.dumps(
                        {
                            "title": "Recovered Announcement",
                            "project_purpose": "Concise project purpose.",
                            "problem_solved": "Solves local workflow friction.",
                            "key_features": ["FastAPI backend", "Electron UI"],
                            "technologies_used": ["Python", "TypeScript"],
                            "important_technical_work": ["Compact prompt pipeline"],
                            "post_text": "Built a fast desktop tool with Python and TypeScript to automate local workflows cleanly.",
                            "hashtags": ["Python", "TypeScript"],
                        }
                    )
                },
                "done_reason": "stop",
                "prompt_eval_count": 950,
                "eval_count": 180,
            },
        )

    from handler_app.schemas import GitHubAnnouncementAIOutput

    client = DesktopOllamaClient(
        desktop_settings.to_pilot_settings(),
        http_client=httpx.Client(transport=httpx.MockTransport(handler)),
    )
    res = client.parse_structured(
        instructions="Generate announcement JSON.",
        user_input="Repo details",
        text_format=GitHubAnnouncementAIOutput,
    )
    assert len(attempts) == 2
    assert attempts[1] > attempts[0]
    assert res.parsed.title == "Recovered Announcement"


def test_github_analysis_saves_no_partial_record_when_retry_still_hits_length(
    client: TestClient, db_session: Session, desktop_settings: DesktopSettings
) -> None:
    def always_truncated(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "model": "qwen3.5:4b",
                "message": {"content": '{"purpose": "incomplete'},
                "done_reason": "length",
                "prompt_eval_count": 1200,
                "eval_count": 2560,
            },
        )

    ollama = DesktopOllamaClient(
        desktop_settings.to_pilot_settings(),
        http_client=httpx.Client(transport=httpx.MockTransport(always_truncated)),
    )
    client.app.dependency_overrides[get_optional_ollama_override] = lambda: ollama  # type: ignore[attr-defined]

    def gh_handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if url == "https://api.github.com/repos/org/big-repo":
            return httpx.Response(200, json={"full_name": "org/big-repo", "description": "Big repo", "default_branch": "main"})
        if url == "https://api.github.com/repos/org/big-repo/readme":
            return httpx.Response(200, text="# Big Repo\n" + ("Feature details.\n" * 1500))
        if url == "https://api.github.com/repos/org/big-repo/languages":
            return httpx.Response(200, json={"Python": 5000})
        if "/releases" in url or "/contents" in url:
            return httpx.Response(200, json=[])
        raise AssertionError(f"Unexpected URL: {url}")

    svc = GitHubProjectService(
        db_session,
        desktop_settings,
        ollama_client=ollama,
        http_client=httpx.Client(transport=httpx.MockTransport(gh_handler)),
    )

    with pytest.raises(DesktopAILengthError) as exc_info:
        svc.analyze_and_prepare(GitHubAnalyzeRequest(repo_url="https://github.com/org/big-repo"))

    assert exc_info.value.code == "ai_output_limit"
    assert "output limit" in exc_info.value.message.lower()
    assert db_session.scalar(select(GitHubProjectRecord)) is None
    assert db_session.scalar(select(PostRecord)) is None


def test_github_analysis_handles_large_minimal_and_multilang_repos(
    db_session: Session, desktop_settings: DesktopSettings
) -> None:
    seen_prompts: list[str] = []

    def ollama_handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content.decode("utf-8"))
        user_msg = body["messages"][1]["content"]
        seen_prompts.append(user_msg)
        props = body["format"]["properties"]
        if "evidence_items" in props:
            payload = {
                "purpose": "Analyzed repository purpose.",
                "technologies": ["Python", "TypeScript", "Rust"],
                "architecture": "Modular CLI and backend.",
                "features": ["Feature A", "Feature B"],
                "technical_challenges": ["Context bounding"],
                "implementation_decisions": ["Compact prompts"],
                "development_status": "active",
                "verifiable_achievements": ["Multi-language build"],
                "evidence_items": [
                    {
                        "category": "feature",
                        "claim_text": "Grounded feature from repo metadata.",
                        "source_reference": "README.md",
                        "provenance": "verified_fact",
                    }
                ],
            }
        else:
            payload = {
                "title": "Repo Announcement",
                "project_purpose": "Analyzed repository purpose.",
                "problem_solved": "Solves developer automation.",
                "key_features": ["Feature A", "Feature B"],
                "technologies_used": ["Python", "TypeScript", "Rust"],
                "important_technical_work": ["Compact prompts"],
                "post_text": "Built a multi-language project with Python, TypeScript, and Rust.",
                "hashtags": ["Python", "TypeScript", "Rust"],
            }
        return httpx.Response(
            200,
            json={
                "model": "qwen3.5:4b",
                "message": {"content": json.dumps(payload)},
                "done_reason": "stop",
                "prompt_eval_count": 700,
                "eval_count": 220,
            },
        )

    def gh_handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if "/repos/org/large-repo" in url:
            if url.endswith("/readme"):
                return httpx.Response(200, text="# Large Repo\n[![b](https://img.shields.io/x)](u)\n" + ("Line\n" * 6000))
            if url.endswith("/languages"):
                return httpx.Response(200, json={"Python": 10000})
            if "/releases" in url or "/contents" in url:
                return httpx.Response(200, json=[])
            return httpx.Response(200, json={"full_name": "org/large-repo", "description": "Large README repo", "default_branch": "main"})
        if "/repos/org/minimal-repo" in url:
            if url.endswith("/readme"):
                return httpx.Response(404)
            if url.endswith("/languages"):
                return httpx.Response(200, json={})
            if "/releases" in url or "/contents" in url:
                return httpx.Response(200, json=[])
            return httpx.Response(200, json={"full_name": "org/minimal-repo", "description": "", "default_branch": "main"})
        if "/repos/org/multilang-repo" in url:
            if url.endswith("/readme"):
                return httpx.Response(200, text="# Polyglot\nUses Python, TypeScript, and Rust.")
            if url.endswith("/languages"):
                return httpx.Response(200, json={"Python": 5000, "TypeScript": 4000, "Rust": 3000})
            if "/releases" in url:
                return httpx.Response(200, json=[{"tag_name": "v2.0.0", "name": "v2"}])
            if "/contents" in url:
                return httpx.Response(200, json=[{"name": "Cargo.toml"}, {"name": "package.json"}])
            return httpx.Response(200, json={"full_name": "org/multilang-repo", "description": "Polyglot project", "default_branch": "main"})
        raise AssertionError(f"Unexpected URL: {url}")

    ollama = DesktopOllamaClient(
        desktop_settings.to_pilot_settings(),
        http_client=httpx.Client(transport=httpx.MockTransport(ollama_handler)),
    )
    svc = GitHubProjectService(
        db_session,
        desktop_settings,
        ollama_client=ollama,
        http_client=httpx.Client(transport=httpx.MockTransport(gh_handler)),
    )

    for repo_url in (
        "https://github.com/org/large-repo",
        "https://github.com/org/minimal-repo",
        "https://github.com/org/multilang-repo",
    ):
        res = svc.analyze_and_prepare(GitHubAnalyzeRequest(repo_url=repo_url))
        assert res.post is not None
        assert repo_url in res.post.commentary
        assert res.project.status == "draft_ready"

    # Large README prompt was compacted well below raw 30,000 chars
    assert len(seen_prompts[0]) < 8000
