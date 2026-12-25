from functools import lru_cache
from typing import Literal
from urllib.parse import parse_qsl, unquote

from pydantic import AliasChoices, Field, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy.engine import URL


def normalize_sync_database_url(url: str) -> str:
    """Normalize PostgreSQL URLs to psycopg and percent-encode reserved password characters."""
    cleaned = url.strip()
    if "://" not in cleaned:
        return cleaned

    scheme, _, rest = cleaned.partition("://")
    scheme_lower = scheme.lower()
    if scheme_lower not in {"postgresql+asyncpg", "postgres", "postgresql", "postgresql+psycopg"}:
        return cleaned

    last_at = rest.rfind("@")
    search_start = last_at + 1 if last_at != -1 else 0
    slash_idx = rest.find("/", search_start)
    q_idx = rest.find("?", search_start)
    split_candidates = [idx for idx in (slash_idx, q_idx) if idx != -1]
    split_idx = min(split_candidates) if split_candidates else len(rest)

    authority = rest[:split_idx]
    tail = rest[split_idx:]
    userinfo, has_at, hostport = authority.rpartition("@")
    if not has_at:
        hostport = authority
        username = None
        password = None
    else:
        user_part, has_colon, pass_part = userinfo.partition(":")
        username = unquote(user_part)
        password = unquote(pass_part) if has_colon else None

    if ":" in hostport and "]" not in hostport.rpartition(":")[2]:
        host, _, port_str = hostport.rpartition(":")
        port = int(port_str) if port_str.isdigit() else None
    else:
        host = hostport
        port = None

    path_part, _, query_part = tail.partition("?")
    database = unquote(path_part.lstrip("/")) if path_part else None
    query = dict(parse_qsl(query_part)) if query_part else {}

    sa_url = URL.create(
        drivername="postgresql+psycopg",
        username=username,
        password=password,
        host=host or None,
        port=port,
        database=database or None,
        query=query,
    )
    return sa_url.render_as_string(hide_password=False)


class Settings(BaseSettings):
    """Application settings loaded from environment variables."""

    model_config = SettingsConfigDict(
        env_file=(".env", "../.env"),
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
        populate_by_name=True,
    )

    environment: Literal["development", "test", "staging", "production"] = "development"
    app_name: str = "LINKEDIN PILOT API"
    api_v1_prefix: str = "/api/v1"

    # Security & JWT (accepts JWT_SECRET_KEY or APP_SECRET_KEY)
    jwt_secret_key: str = Field(
        default="dev-only-insecure-change-me-32bytes-minimum",
        min_length=32,
        validation_alias=AliasChoices("JWT_SECRET_KEY", "APP_SECRET_KEY"),
    )
    jwt_algorithm: str = "HS256"
    access_token_expire_minutes: int = Field(default=15, ge=1, le=120)
    refresh_token_expire_days: int = Field(default=7, ge=1, le=90)

    # Cookies & CSRF
    access_cookie_name: str = "lp_access_token"
    refresh_cookie_name: str = "lp_refresh_token"
    csrf_cookie_name: str = "lp_csrf_token"
    csrf_header_name: str = "X-CSRF-Token"
    cookie_secure: bool = False
    cookie_samesite: Literal["lax", "strict", "none"] = "lax"

    # CORS
    allowed_origins: str = "http://localhost:3000,http://127.0.0.1:3000"

    # Database
    database_url: str = "postgresql+psycopg://postgres:postgres@localhost:5432/linkedin_pilot"
    test_database_url: str | None = None

    # Redis & Celery
    redis_url: str = "redis://127.0.0.1:6379/0"
    celery_broker_url: str = "redis://127.0.0.1:6379/0"
    celery_result_backend: str = "redis://127.0.0.1:6379/1"

    # Rate limiting
    auth_rate_limit_requests: int = Field(default=20, ge=1)
    auth_rate_limit_window_seconds: int = Field(default=60, ge=1)
    api_rate_limit_requests: int = Field(default=120, ge=1)
    api_rate_limit_window_seconds: int = Field(default=60, ge=1)

    # Local AI (Ollama — No API key required)
    ai_provider: Literal["ollama"] = "ollama"
    ollama_base_url: str = "http://localhost:11434"
    ollama_model: str = "qwen3:8b"
    ollama_num_ctx: int = Field(default=4096, ge=512, le=32768)
    ollama_num_predict: int = Field(default=2048, ge=128, le=8192)
    ollama_request_timeout_seconds: float = Field(default=120.0, ge=5.0, le=600.0)
    ollama_max_retries: int = Field(default=2, ge=0, le=6)
    ollama_retry_base_seconds: float = Field(default=0.5, ge=0.05, le=10.0)
    ollama_temperature: float | None = Field(default=0.2, ge=0.0, le=2.0)
    ollama_keep_alive: str = "5m"
    ollama_num_gpu: int | None = Field(default=None, ge=-1, le=256)
    ollama_max_concurrency: int = Field(default=1, ge=1, le=4)
    ollama_think: bool = False

    # Supabase Object Storage
    supabase_url: str | None = None
    supabase_publishable_key: str | None = None
    supabase_bucket_name: str = "linkedin-pilot-files"
    supabase_secret_key: str | None = None

    # Authorized external project intelligence sources
    github_token: str | None = None
    portfolio_base_url: str | None = None
    external_fetch_timeout_seconds: float = Field(default=15.0, ge=2.0, le=60.0)
    upload_max_bytes: int = Field(default=512000, ge=1024, le=5242880)

    # LinkedIn official OAuth 2.0 & API integration
    linkedin_client_id: str | None = None
    linkedin_client_secret: str | None = None
    linkedin_redirect_uri: str | None = None
    linkedin_token_encryption_key: str | None = None
    linkedin_api_version: str = "202611"
    linkedin_oauth_scopes: str = "openid profile email w_member_social"
    linkedin_frontend_settings_url: str | None = None
    linkedin_request_timeout_seconds: float = Field(default=20.0, ge=5.0, le=60.0)

    @field_validator("database_url", "test_database_url")
    @classmethod
    def normalize_db_urls(cls, value: str | None) -> str | None:
        if value is None:
            return None
        return normalize_sync_database_url(value)

    @field_validator("allowed_origins")
    @classmethod
    def validate_allowed_origins(cls, value: str) -> str:
        origins = [origin.strip() for origin in value.split(",") if origin.strip()]
        if not origins:
            raise ValueError("ALLOWED_ORIGINS must include at least one explicit origin.")
        if "*" in origins:
            raise ValueError("Wildcard '*' is forbidden in ALLOWED_ORIGINS with credentials.")
        return ",".join(origins)

    @model_validator(mode="after")
    def validate_production_secrets(self) -> "Settings":
        if self.cookie_samesite == "none" and not self.cookie_secure:
            raise ValueError("COOKIE_SAMESITE=none requires COOKIE_SECURE=true.")
        if self.environment == "production":
            insecure_markers = ("dev-only-insecure", "replace-with-at-least-32-bytes")
            if any(marker in self.jwt_secret_key for marker in insecure_markers):
                raise ValueError(
                    "Production requires a non-default JWT_SECRET_KEY / APP_SECRET_KEY."
                )
            if not self.cookie_secure:
                raise ValueError("Production requires COOKIE_SECURE=true.")
            if self.database_url.startswith("sqlite"):
                raise ValueError("Production cannot use a SQLite database.")
            if (
                self.linkedin_client_id
                and self.linkedin_client_id.strip()
                and not (
                    self.linkedin_token_encryption_key
                    and self.linkedin_token_encryption_key.strip()
                )
            ):
                raise ValueError(
                    "Production LinkedIn integration requires LINKEDIN_TOKEN_ENCRYPTION_KEY."
                )
        return self

    @property
    def linkedin_is_configured(self) -> bool:
        return bool(
            self.linkedin_client_id
            and self.linkedin_client_id.strip()
            and self.linkedin_client_secret
            and self.linkedin_client_secret.strip()
            and self.linkedin_redirect_uri
            and self.linkedin_redirect_uri.strip()
        )

    @property
    def resolved_linkedin_settings_url(self) -> str:
        if self.linkedin_frontend_settings_url and self.linkedin_frontend_settings_url.strip():
            return self.linkedin_frontend_settings_url.strip().rstrip("/")
        return f"{self.cors_origins_list[0].rstrip('/')}/settings"

    @property
    def ai_is_configured(self) -> bool:
        return bool(
            self.ai_provider == "ollama"
            and self.ollama_base_url.strip()
            and self.ollama_model.strip()
        )

    @property
    def supabase_is_configured(self) -> bool:
        return bool(
            self.supabase_url
            and self.supabase_url.strip()
            and self.supabase_secret_key
            and self.supabase_secret_key.strip()
            and self.supabase_bucket_name.strip()
        )

    @property
    def cors_origins_list(self) -> list[str]:
        return [origin.strip() for origin in self.allowed_origins.split(",") if origin.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()
