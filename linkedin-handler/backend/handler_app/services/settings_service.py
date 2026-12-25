"""Settings, runtime configuration, and automation policy helpers."""

from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from handler_app.ai_desktop import DesktopOllamaClient
from handler_app.config import DesktopSettings
from handler_app.models import AutomationSettings, PersonalBrandProfile
from handler_app.pilot_reuse import OllamaClient, OllamaModelUnavailableError, PilotSettings
from handler_app.schemas import (
    AutomationSettingsRead,
    AutomationSettingsUpdate,
    PersonalBrandProfileRead,
    PersonalBrandProfileUpdate,
)
from handler_app.security import record_audit
from handler_app.services.llama_runtime import DesktopLlamaCppClient, llama_runtime_manager
from handler_app.services.model_catalog import MODEL_BY_ID, find_any_ready_model


class SettingsService:
    """Manages persisted desktop automation policies, AI settings, and encrypted local credentials."""

    def __init__(self, db: Session, desktop_settings: DesktopSettings) -> None:
        self.db = db
        self.desktop_settings = desktop_settings

    def get_or_create_row(self) -> AutomationSettings:
        row = self.db.scalar(
            select(AutomationSettings).where(AutomationSettings.settings_key == "primary")
        )
        if row is None:
            row = AutomationSettings(
                settings_key="primary",
                pause_all_automation=False,
                auto_publish_certificates=False,
                auto_publish_github=False,
                auto_comment=False,
                default_tone="authentic",
                preferred_language="English",
                max_hashtags=4,
                preferred_hashtags=[],
                blocked_hashtags=[],
            )
            self.db.add(row)
            self.db.commit()
            self.db.refresh(row)
        elif row.auto_publish_certificates or row.auto_publish_github or row.auto_comment:
            # Strict draft-first safety: automatic public actions cannot remain enabled.
            row.auto_publish_certificates = False
            row.auto_publish_github = False
            row.auto_comment = False
            self.db.commit()
            self.db.refresh(row)
        return row

    def resolved_pilot_settings(self) -> PilotSettings:
        row = self.get_or_create_row()
        cipher = self.desktop_settings.build_cipher()

        client_id = (row.linkedin_client_id or "").strip() or (
            self.desktop_settings.linkedin_client_id or ""
        ).strip() or None

        client_secret: str | None = None
        if row.encrypted_linkedin_client_secret:
            client_secret = cipher.decrypt(row.encrypted_linkedin_client_secret)
        elif self.desktop_settings.linkedin_client_secret:
            client_secret = self.desktop_settings.linkedin_client_secret.strip()

        redirect_uri = (row.linkedin_redirect_uri or "").strip() or (
            self.desktop_settings.resolved_redirect_uri
        )

        github_token: str | None = None
        if row.encrypted_github_token:
            github_token = cipher.decrypt(row.encrypted_github_token)
        elif self.desktop_settings.github_token:
            github_token = self.desktop_settings.github_token.strip()

        return self.desktop_settings.to_pilot_settings(
            client_id=client_id,
            client_secret=client_secret,
            redirect_uri=redirect_uri,
            ollama_base_url=(row.ollama_base_url or self.desktop_settings.ollama_base_url),
            ollama_model=(row.ollama_model or self.desktop_settings.ollama_model),
            github_token=github_token,
        )

    def resolve_preferred_gguf_id(self) -> str:
        row = self.get_or_create_row()
        raw = (row.ollama_model or "").strip()
        if raw in MODEL_BY_ID:
            return raw
        return "qwen3.5-4b-q4_k_m"

    def build_ollama_client(self) -> OllamaClient:
        if self.desktop_settings.ai_provider == "ollama":
            return DesktopOllamaClient(self.resolved_pilot_settings())

        preferred_id = self.resolve_preferred_gguf_id()
        ready_spec = find_any_ready_model(
            self.desktop_settings.models_dir, preferred_model_id=preferred_id
        )
        if ready_spec is None:
            raise OllamaModelUnavailableError(
                "No verified local GGUF AI model is installed yet. Open Setup & Models to download a local model."
            )

        status = llama_runtime_manager.ensure_started(
            models_dir=self.desktop_settings.models_dir,
            preferred_model_id=ready_spec.model_id,
            run_startup_test=False,
        )
        base_url = str(status.get("base_url") or "")
        if not status.get("server_running") or not base_url:
            raise OllamaModelUnavailableError(
                str(status.get("reason") or "Embedded llama.cpp server is not running.")
            )
        return DesktopLlamaCppClient(
            self.resolved_pilot_settings(),
            base_url=base_url,
            model_id=ready_spec.model_id,
        )

    def get_embedded_ai_status(self) -> dict[str, object]:
        preferred_id = self.resolve_preferred_gguf_id()
        status = llama_runtime_manager.get_status(
            models_dir=self.desktop_settings.models_dir,
            preferred_model_id=preferred_id,
        )
        installed_list = [str(status["active_model_id"])] if status.get("model_installed") and status.get("active_model_id") else []
        ready = bool(status.get("ready"))
        server_running = bool(status.get("server_running"))
        model_verified = bool(status.get("model_verified"))
        return {
            "provider": "llama.cpp",
            "configured": bool(status.get("runtime_available")),
            "available": ready,
            "connected": server_running,
            "model_available": model_verified and ready,
            "model_id": status.get("active_model_name") or status.get("active_model_id"),
            "base_url": status.get("base_url"),
            "installed_models": installed_list,
            "reason": str(status.get("reason") or ""),
            "state": str(status.get("state") or "model_missing"),
            "runtime_available": bool(status.get("runtime_available")),
            "model_installed": bool(status.get("model_installed")),
            "model_verified": model_verified,
            "inference_verified": bool(status.get("inference_verified")),
            "gpu_mode": str(status.get("gpu_mode") or "unknown"),
            "last_benchmark": status.get("last_benchmark"),
            "last_error": status.get("last_error"),
            "models_dir": str(self.desktop_settings.models_dir),
        }

    def to_read_schema(self) -> AutomationSettingsRead:
        row = self.get_or_create_row()
        pilot = self.resolved_pilot_settings()
        return AutomationSettingsRead(
            pause_all_automation=row.pause_all_automation,
            auto_publish_certificates=row.auto_publish_certificates,
            auto_publish_github=row.auto_publish_github,
            auto_comment=row.auto_comment,
            default_tone=row.default_tone,
            preferred_language=row.preferred_language,
            max_hashtags=row.max_hashtags,
            preferred_hashtags=list(row.preferred_hashtags or []),
            blocked_hashtags=list(row.blocked_hashtags or []),
            onboarding_completed=bool(row.onboarding_completed),
            ollama_base_url=pilot.ollama_base_url,
            ollama_model=pilot.ollama_model,
            github_token_configured=bool(pilot.github_token and pilot.github_token.strip()),
            linkedin_client_configured=pilot.linkedin_is_configured,
            linkedin_redirect_uri=pilot.linkedin_redirect_uri or self.desktop_settings.resolved_redirect_uri,
            updated_at=row.updated_at,
        )

    def update_settings(self, payload: AutomationSettingsUpdate) -> AutomationSettingsRead:
        row = self.get_or_create_row()
        cipher = self.desktop_settings.build_cipher()

        if payload.pause_all_automation is not None:
            row.pause_all_automation = payload.pause_all_automation
        # Explicit confirmation policy: automatic publishing and auto-commenting stay disabled.
        row.auto_publish_certificates = False
        row.auto_publish_github = False
        row.auto_comment = False
        if payload.default_tone is not None:
            row.default_tone = payload.default_tone.strip()
        if payload.preferred_language is not None:
            row.preferred_language = payload.preferred_language.strip()
        if payload.max_hashtags is not None:
            row.max_hashtags = payload.max_hashtags
        if payload.preferred_hashtags is not None:
            row.preferred_hashtags = [
                h.strip().lstrip("#") for h in payload.preferred_hashtags if h.strip()
            ][:15]
        if payload.blocked_hashtags is not None:
            row.blocked_hashtags = [
                h.strip().lstrip("#").lower() for h in payload.blocked_hashtags if h.strip()
            ][:20]
        if payload.onboarding_completed is not None:
            row.onboarding_completed = payload.onboarding_completed
        if payload.ollama_base_url is not None:
            row.ollama_base_url = payload.ollama_base_url.strip() or None
        if payload.ollama_model is not None:
            row.ollama_model = payload.ollama_model.strip() or None
        if payload.clear_github_token:
            row.encrypted_github_token = None
        elif payload.github_token is not None and payload.github_token.strip():
            row.encrypted_github_token = cipher.encrypt(payload.github_token.strip())

        record_audit(
            self.db,
            action="settings.updated",
            resource_type="automation_settings",
            resource_id="primary",
            status_label="success",
            details={
                "pause_all_automation": row.pause_all_automation,
                "auto_publish_certificates": row.auto_publish_certificates,
                "auto_publish_github": row.auto_publish_github,
                "auto_comment": row.auto_comment,
                "default_tone": row.default_tone,
                "preferred_language": row.preferred_language,
            },
        )
        self.db.commit()
        self.db.refresh(row)
        return self.to_read_schema()

    def update_linkedin_app_config(
        self,
        *,
        client_id: str | None = None,
        client_secret: str | None = None,
        redirect_uri: str | None = None,
    ) -> None:
        from urllib.parse import urlparse

        from handler_app.pilot_reuse import DomainValidationError

        row = self.get_or_create_row()
        cipher = self.desktop_settings.build_cipher()
        if client_id is not None:
            row.linkedin_client_id = client_id.strip() or None
        if client_secret is not None and client_secret.strip():
            row.encrypted_linkedin_client_secret = cipher.encrypt(client_secret.strip())
        if redirect_uri is not None:
            cleaned_uri = redirect_uri.strip()
            if cleaned_uri:
                parsed = urlparse(cleaned_uri)
                if parsed.scheme not in {"http", "https"} or not parsed.netloc:
                    raise DomainValidationError(
                        "Redirect URI must be a valid http:// or https:// callback URL."
                    )
            row.linkedin_redirect_uri = cleaned_uri or None

        record_audit(
            self.db,
            action="linkedin.app_config.updated",
            resource_type="automation_settings",
            resource_id="primary",
            status_label="info",
            details={"has_client_id": bool(row.linkedin_client_id)},
        )
        self.db.commit()

    def get_or_create_profile(self) -> PersonalBrandProfile:
        profile = self.db.scalar(
            select(PersonalBrandProfile).where(PersonalBrandProfile.profile_key == "primary")
        )
        if profile is None:
            cfg = self.get_or_create_row()
            profile = PersonalBrandProfile(
                profile_key="primary",
                preferred_tone=cfg.default_tone,
                preferred_language=cfg.preferred_language,
            )
            self.db.add(profile)
            self.db.commit()
            self.db.refresh(profile)
        return profile

    def get_profile_read(self) -> PersonalBrandProfileRead:
        return PersonalBrandProfileRead.model_validate(self.get_or_create_profile())

    def update_profile(self, payload: PersonalBrandProfileUpdate) -> PersonalBrandProfileRead:
        profile = self.get_or_create_profile()
        if payload.full_name is not None:
            profile.full_name = payload.full_name.strip()
        if payload.headline is not None:
            profile.headline = payload.headline.strip()
        if payload.professional_background is not None:
            profile.professional_background = payload.professional_background.strip()
        if payload.skills is not None:
            profile.skills = [s.strip() for s in payload.skills if s.strip()][:40]
        if payload.preferred_tone is not None:
            profile.preferred_tone = payload.preferred_tone.strip()
        if payload.writing_style is not None:
            profile.writing_style = payload.writing_style.strip()
        if payload.preferred_language is not None:
            profile.preferred_language = payload.preferred_language.strip()
        if payload.project_history_summary is not None:
            profile.project_history_summary = payload.project_history_summary.strip()

        record_audit(
            self.db,
            action="profile.brand_updated",
            resource_type="personal_brand_profile",
            resource_id="primary",
            status_label="success",
        )
        self.db.commit()
        self.db.refresh(profile)
        return PersonalBrandProfileRead.model_validate(profile)

    def build_brand_context_summary(self) -> str:
        """Build a concise, strictly factual personal-brand style context for AI prompts."""
        profile = self.get_or_create_profile()
        parts: list[str] = []
        if profile.full_name:
            parts.append(f"Author name: {profile.full_name}")
        if profile.headline:
            parts.append(f"Headline: {profile.headline}")
        if profile.professional_background:
            parts.append(f"Background: {profile.professional_background}")
        if profile.skills:
            parts.append(f"Verified skills: {', '.join(profile.skills[:20])}")
        if profile.writing_style:
            parts.append(f"Writing style: {profile.writing_style}")
        if profile.project_history_summary:
            parts.append(f"Project history: {profile.project_history_summary}")
        return "\n".join(parts).strip()
