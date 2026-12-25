"""FastAPI dependency providers for LinkedIn Handler."""

from __future__ import annotations

import httpx
from fastapi import Depends, Header
from sqlalchemy.orm import Session

from handler_app.config import DesktopSettings, get_desktop_settings
from handler_app.db import get_db
from handler_app.pilot_reuse import LinkedInAPIClient, OllamaClient
from handler_app.security import require_desktop_token
from handler_app.services.certificate_service import CertificateService
from handler_app.services.comments_service import CommentsService
from handler_app.services.github_service import GitHubProjectService
from handler_app.services.linkedin_desktop_service import LinkedInDesktopService
from handler_app.services.posts_service import PostsService
from handler_app.services.settings_service import SettingsService


def verify_desktop_ipc(
    settings: DesktopSettings = Depends(get_desktop_settings),
    x_desktop_token: str | None = Header(default=None, alias="X-Desktop-Token"),
) -> None:
    require_desktop_token(settings, x_desktop_token=x_desktop_token)


def get_optional_ollama_override() -> OllamaClient | None:
    return None


def get_optional_linkedin_api_override() -> LinkedInAPIClient | None:
    return None


def get_optional_github_http_override() -> httpx.Client | None:
    return None


def get_settings_service(
    db: Session = Depends(get_db),
    settings: DesktopSettings = Depends(get_desktop_settings),
) -> SettingsService:
    return SettingsService(db, settings)


def get_linkedin_service(
    db: Session = Depends(get_db),
    settings: DesktopSettings = Depends(get_desktop_settings),
    api_client: LinkedInAPIClient | None = Depends(get_optional_linkedin_api_override),
) -> LinkedInDesktopService:
    return LinkedInDesktopService(db, settings, api_client=api_client)


def get_certificate_service(
    db: Session = Depends(get_db),
    settings: DesktopSettings = Depends(get_desktop_settings),
    ollama: OllamaClient | None = Depends(get_optional_ollama_override),
    linkedin: LinkedInDesktopService = Depends(get_linkedin_service),
) -> CertificateService:
    return CertificateService(db, settings, ollama_client=ollama, linkedin_service=linkedin)


def get_github_service(
    db: Session = Depends(get_db),
    settings: DesktopSettings = Depends(get_desktop_settings),
    ollama: OllamaClient | None = Depends(get_optional_ollama_override),
    linkedin: LinkedInDesktopService = Depends(get_linkedin_service),
    http_client: httpx.Client | None = Depends(get_optional_github_http_override),
) -> GitHubProjectService:
    return GitHubProjectService(
        db,
        settings,
        ollama_client=ollama,
        linkedin_service=linkedin,
        http_client=http_client,
    )


def get_posts_service(
    db: Session = Depends(get_db),
    settings: DesktopSettings = Depends(get_desktop_settings),
    ollama: OllamaClient | None = Depends(get_optional_ollama_override),
    linkedin: LinkedInDesktopService = Depends(get_linkedin_service),
) -> PostsService:
    return PostsService(db, settings, ollama_client=ollama, linkedin_service=linkedin)


def get_comments_service(
    db: Session = Depends(get_db),
    settings: DesktopSettings = Depends(get_desktop_settings),
    ollama: OllamaClient | None = Depends(get_optional_ollama_override),
    linkedin: LinkedInDesktopService = Depends(get_linkedin_service),
) -> CommentsService:
    return CommentsService(db, settings, ollama_client=ollama, linkedin_service=linkedin)
