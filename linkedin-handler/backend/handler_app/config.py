"""Configuration for the LinkedIn Handler Windows desktop backend."""

from __future__ import annotations

import hashlib
import os
import secrets
import sys
from functools import lru_cache
from pathlib import Path

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

from handler_app.dpapi import dpapi_protect, dpapi_unprotect, macos_keychain_store
from handler_app.pilot_reuse import PilotSettings, TokenCipher


def default_data_dir() -> Path:
    """Return the per-user OS application data directory for desktop state."""
    override = os.environ.get("LINKEDIN_HANDLER_DATA_DIR", "").strip()
    if override:
        path = Path(override)
    elif sys.platform == "win32":
        local_app_data = os.environ.get("LOCALAPPDATA", "").strip()
        if local_app_data:
            path = Path(local_app_data) / "LinkedInHandler"
        else:
            path = Path.home() / "AppData" / "Local" / "LinkedInHandler"
    elif sys.platform == "darwin":
        path = Path.home() / "Library" / "Application Support" / "LinkedInHandler"
    else:
        path = Path.home() / ".local" / "share" / "linkedin-handler"
    path.mkdir(parents=True, exist_ok=True)
    return path


def _keychain_account_for(data_dir: Path) -> str:
    digest = hashlib.sha256(str(data_dir.resolve()).encode("utf-8")).hexdigest()[:16]
    return f"master-{digest}"


def _write_protected_key(dpapi_file: Path, data_dir: Path, raw_key: str) -> None:
    if sys.platform == "darwin":
        account = _keychain_account_for(data_dir)
        if macos_keychain_store(account, raw_key):
            dpapi_file.write_bytes(f"KEYCHAIN:{account}".encode())
            try:
                os.chmod(dpapi_file, 0o600)
            except OSError:
                pass
            return
    dpapi_file.write_bytes(dpapi_protect(raw_key.encode()))
    if sys.platform != "win32":
        try:
            os.chmod(dpapi_file, 0o600)
        except OSError:
            pass


def load_or_create_machine_key(data_dir: Path) -> str:
    """Generate and persist a DPAPI/Keychain-protected per-user encryption key."""
    dpapi_file = data_dir / ".master.key.dpapi"
    legacy_file = data_dir / ".master.key"

    if dpapi_file.is_file():
        try:
            raw = dpapi_file.read_bytes()
            decoded = dpapi_unprotect(raw).decode("utf-8").strip()
            if len(decoded) >= 32:
                return decoded
        except Exception:
            if sys.platform != "darwin":
                raise

    if legacy_file.is_file():
        existing = legacy_file.read_text(encoding="utf-8").strip()
        if len(existing) >= 32:
            _write_protected_key(dpapi_file, data_dir, existing)
            legacy_file.unlink(missing_ok=True)
            return existing

    generated = secrets.token_urlsafe(48)
    _write_protected_key(dpapi_file, data_dir, generated)
    return generated


class DesktopSettings(BaseSettings):
    """Settings loaded from linkedin-handler/.env, environment, and desktop defaults."""

    model_config = SettingsConfigDict(
        env_file=(".env", "../.env"),
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
        populate_by_name=True,
    )

    environment: str = "development"
    app_name: str = "LinkedIn Handler Desktop API"
    linkedin_handler_host: str = "127.0.0.1"
    linkedin_handler_port: int = Field(default=8765, ge=1024, le=65535)

    # Local IPC authentication token injected by Electron main process
    desktop_api_secret: str = Field(default="")

    # Local persistent storage
    database_url: str | None = None
    upload_max_bytes: int = Field(default=20 * 1024 * 1024, ge=1024, le=100 * 1024 * 1024)

    # Local AI (Standalone embedded llama.cpp — No paid APIs, no Ollama required)
    ai_provider: str = "llamacpp"
    ollama_base_url: str = "http://127.0.0.1:11435"
    ollama_model: str = "qwen3.5:4b"
    ollama_num_ctx: int = Field(default=6144, ge=512, le=32768)
    ollama_num_predict: int = Field(default=2560, ge=128, le=8192)
    ollama_request_timeout_seconds: float = Field(default=120.0, ge=5.0, le=600.0)
    ollama_max_retries: int = Field(default=2, ge=0, le=6)
    ollama_retry_base_seconds: float = Field(default=0.5, ge=0.05, le=10.0)
    ollama_temperature: float | None = Field(default=0.2, ge=0.0, le=2.0)
    ollama_keep_alive: str = "5m"
    ollama_num_gpu: int | None = Field(default=None, ge=-1, le=256)
    ollama_max_concurrency: int = Field(default=1, ge=1, le=4)
    ollama_think: bool = False

    # LinkedIn OAuth 2.0 & APIs
    linkedin_client_id: str | None = None
    linkedin_client_secret: str | None = None
    linkedin_redirect_uri: str | None = None
    linkedin_token_encryption_key: str | None = None
    linkedin_api_version: str = "202611"
    linkedin_oauth_scopes: str = "openid profile email w_member_social"
    linkedin_request_timeout_seconds: float = Field(default=20.0, ge=5.0, le=60.0)

    # GitHub API
    github_token: str | None = None
    external_fetch_timeout_seconds: float = Field(default=15.0, ge=2.0, le=60.0)

    # OCR
    tesseract_cmd: str | None = None

    @property
    def data_dir(self) -> Path:
        return default_data_dir()

    @property
    def uploads_dir(self) -> Path:
        path = self.data_dir / "uploads"
        path.mkdir(parents=True, exist_ok=True)
        return path

    @property
    def models_dir(self) -> Path:
        path = self.data_dir / "models"
        path.mkdir(parents=True, exist_ok=True)
        return path

    @property
    def resolved_database_url(self) -> str:
        if self.database_url and self.database_url.strip():
            return self.database_url.strip()
        db_file = self.data_dir / "linkedin_handler.db"
        return f"sqlite:///{db_file.as_posix()}"

    @property
    def resolved_redirect_uri(self) -> str:
        if self.linkedin_redirect_uri and self.linkedin_redirect_uri.strip():
            return self.linkedin_redirect_uri.strip()
        return f"http://{self.linkedin_handler_host}:{self.linkedin_handler_port}/api/linkedin/oauth/callback"

    @property
    def resolved_encryption_key(self) -> str:
        if self.linkedin_token_encryption_key and self.linkedin_token_encryption_key.strip():
            return self.linkedin_token_encryption_key.strip()
        return load_or_create_machine_key(self.data_dir)

    def to_pilot_settings(
        self,
        *,
        client_id: str | None = None,
        client_secret: str | None = None,
        redirect_uri: str | None = None,
        ollama_base_url: str | None = None,
        ollama_model: str | None = None,
        github_token: str | None = None,
    ) -> PilotSettings:
        """Build a PilotSettings instance to pass cleanly into reused linkedin_pilot modules."""
        return PilotSettings(
            _env_file=None,
            environment="development",
            allowed_origins="http://127.0.0.1:5173,http://localhost:5173",
            ai_provider="ollama",
            ollama_base_url=(ollama_base_url or self.ollama_base_url).strip(),
            ollama_model=(ollama_model or self.ollama_model).strip(),
            ollama_num_ctx=self.ollama_num_ctx,
            ollama_num_predict=self.ollama_num_predict,
            ollama_request_timeout_seconds=self.ollama_request_timeout_seconds,
            ollama_max_retries=self.ollama_max_retries,
            ollama_retry_base_seconds=self.ollama_retry_base_seconds,
            ollama_temperature=self.ollama_temperature,
            ollama_keep_alive=self.ollama_keep_alive,
            ollama_num_gpu=self.ollama_num_gpu,
            ollama_max_concurrency=self.ollama_max_concurrency,
            ollama_think=self.ollama_think,
            github_token=(github_token if github_token is not None else self.github_token),
            external_fetch_timeout_seconds=self.external_fetch_timeout_seconds,
            linkedin_client_id=(client_id if client_id is not None else self.linkedin_client_id),
            linkedin_client_secret=(
                client_secret if client_secret is not None else self.linkedin_client_secret
            ),
            linkedin_redirect_uri=(redirect_uri or self.resolved_redirect_uri),
            linkedin_token_encryption_key=self.resolved_encryption_key,
            linkedin_api_version=self.linkedin_api_version,
            linkedin_oauth_scopes=self.linkedin_oauth_scopes,
            linkedin_request_timeout_seconds=self.linkedin_request_timeout_seconds,
        )

    def build_cipher(self) -> TokenCipher:
        return TokenCipher(self.to_pilot_settings())


@lru_cache
def get_desktop_settings() -> DesktopSettings:
    return DesktopSettings()
