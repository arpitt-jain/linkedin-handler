"""Pydantic schemas for LinkedIn Handler API and structured Ollama outputs."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

# ---------------------------------------------------------------------------
# Structured AI Schemas (Ollama qwen3.5:4b)
# ---------------------------------------------------------------------------


class CertificateExtractionAIOutput(BaseModel):
    certificate_title: str = Field(default="")
    issuing_organization: str = Field(default="")
    recipient_name: str = Field(default="")
    issue_date: str = Field(default="")
    credential_id: str = Field(default="")
    skills_topics: list[str] = Field(default_factory=list)
    uncertain_fields: list[str] = Field(default_factory=list)
    confidence_notes: str = Field(default="")


class CertificatePostAIOutput(BaseModel):
    title: str = Field(min_length=3, max_length=200)
    post_text: str = Field(min_length=40, max_length=3000)
    hashtags: list[str] = Field(default_factory=list, max_length=8)
    grounded_facts: list[str] = Field(default_factory=list)


class GitHubAnnouncementAIOutput(BaseModel):
    title: str = Field(min_length=3, max_length=200)
    project_purpose: str = Field(min_length=10, max_length=500)
    problem_solved: str = Field(min_length=10, max_length=500)
    key_features: list[str] = Field(default_factory=list, max_length=6)
    technologies_used: list[str] = Field(default_factory=list, max_length=10)
    important_technical_work: list[str] = Field(default_factory=list, max_length=5)
    post_text: str = Field(min_length=60, max_length=2200)
    hashtags: list[str] = Field(default_factory=list, max_length=5)


class DesktopPostAIOutput(BaseModel):
    title: str = Field(min_length=3, max_length=200)
    post_text: str = Field(min_length=60, max_length=2600)
    hashtags: list[str] = Field(default_factory=list, max_length=6)
    supporting_evidence: list[str] = Field(default_factory=list, max_length=5)


# ---------------------------------------------------------------------------
# Account / OAuth Schemas
# ---------------------------------------------------------------------------


class PermissionCapability(BaseModel):
    scope: str
    granted: bool
    status: Literal["granted", "missing", "restricted_by_linkedin"]
    description: str


class LinkedInAccountStatusRead(BaseModel):
    oauth_configured: bool
    client_id_preview: str | None = None
    redirect_uri: str
    connected: bool
    status: str
    member_sub: str | None = None
    person_urn: str | None = None
    display_name: str | None = None
    email: str | None = None
    profile_picture_url: str | None = None
    granted_scopes: list[str] = Field(default_factory=list)
    missing_permissions: list[str] = Field(default_factory=list)
    permissions: list[PermissionCapability] = Field(default_factory=list)
    can_publish: bool = False
    can_comment: bool = False
    supports_refresh: bool = False
    token_expires_at: datetime | None = None
    token_expired: bool = False
    connected_at: datetime | None = None
    last_error: str | None = None
    reason: str


class LinkedInOAuthStartResponse(BaseModel):
    authorization_url: str
    expires_in_seconds: int


class LinkedInAppConfigUpdate(BaseModel):
    client_id: str | None = Field(default=None, max_length=200)
    client_secret: str | None = Field(default=None, max_length=300)
    redirect_uri: str | None = Field(default=None, max_length=500)


# ---------------------------------------------------------------------------
# Settings & Audit Schemas
# ---------------------------------------------------------------------------


class AutomationSettingsRead(BaseModel):
    pause_all_automation: bool
    auto_publish_certificates: bool
    auto_publish_github: bool
    auto_comment: bool
    default_tone: str
    preferred_language: str
    max_hashtags: int
    preferred_hashtags: list[str]
    blocked_hashtags: list[str]
    onboarding_completed: bool
    ollama_base_url: str
    ollama_model: str
    github_token_configured: bool
    linkedin_client_configured: bool
    linkedin_redirect_uri: str
    updated_at: datetime


class AutomationSettingsUpdate(BaseModel):
    pause_all_automation: bool | None = None
    auto_publish_certificates: bool | None = None
    auto_publish_github: bool | None = None
    auto_comment: bool | None = None
    default_tone: str | None = Field(default=None, min_length=2, max_length=64)
    preferred_language: str | None = Field(default=None, min_length=2, max_length=64)
    max_hashtags: int | None = Field(default=None, ge=0, le=8)
    preferred_hashtags: list[str] | None = None
    blocked_hashtags: list[str] | None = None
    onboarding_completed: bool | None = None
    ollama_base_url: str | None = Field(default=None, max_length=300)
    ollama_model: str | None = Field(default=None, max_length=128)
    github_token: str | None = Field(default=None, max_length=400)
    clear_github_token: bool = False


class PersonalBrandProfileRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    full_name: str
    headline: str
    professional_background: str
    skills: list[str]
    preferred_tone: str
    writing_style: str
    preferred_language: str
    project_history_summary: str
    updated_at: datetime


class PersonalBrandProfileUpdate(BaseModel):
    full_name: str | None = Field(default=None, max_length=160)
    headline: str | None = Field(default=None, max_length=260)
    professional_background: str | None = Field(default=None, max_length=4000)
    skills: list[str] | None = Field(default=None, max_length=40)
    preferred_tone: str | None = Field(default=None, min_length=2, max_length=64)
    writing_style: str | None = Field(default=None, max_length=500)
    preferred_language: str | None = Field(default=None, min_length=2, max_length=64)
    project_history_summary: str | None = Field(default=None, max_length=4000)


class AuditEventRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    created_at: datetime
    action: str
    resource_type: str
    resource_id: str | None
    status: str
    details: dict


# ---------------------------------------------------------------------------
# Posts Schemas
# ---------------------------------------------------------------------------


class PostRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    created_at: datetime
    updated_at: datetime
    source_type: str
    source_id: str | None
    title: str
    commentary: str
    hashtags: list[str]
    media_kind: str | None
    media_filename: str | None
    media_content_type: str | None
    linkedin_media_urn: str | None
    status: str
    auto_triggered: bool
    scheduled_at: datetime | None
    published_at: datetime | None
    linkedin_post_urn: str | None
    api_status: int | None
    error_message: str | None
    retry_count: int
    ambiguous_outcome: bool = False


class PostRetryRequest(BaseModel):
    confirm_ambiguous_retry: bool = False


class PostCreateRequest(BaseModel):
    title: str = Field(default="", max_length=240)
    commentary: str = Field(min_length=1, max_length=3000)
    hashtags: list[str] = Field(default_factory=list, max_length=10)


class PostUpdateRequest(BaseModel):
    title: str | None = Field(default=None, max_length=240)
    commentary: str | None = Field(default=None, min_length=1, max_length=3000)
    hashtags: list[str] | None = None


class PostGenerateRequest(BaseModel):
    topic: str = Field(min_length=3, max_length=500)
    post_format: Literal[
        "technical",
        "project_launch",
        "case_study",
        "learning",
        "career_update",
        "educational",
        "storytelling",
    ] = "technical"
    tone: str | None = Field(default=None, max_length=64)
    user_notes: str = Field(default="", max_length=4000)
    target_audience: str = Field(default="Software engineers and technical leaders", max_length=200)


class PostPublishRequest(BaseModel):
    confirm_publish: bool = False
    commentary: str | None = Field(default=None, max_length=3000)


class PostScheduleRequest(BaseModel):
    confirm_publish: bool = False
    scheduled_at: datetime
    commentary: str | None = Field(default=None, max_length=3000)


class PostFormatRequest(BaseModel):
    text: str = Field(default="", max_length=5000)


class PostFormatResponse(BaseModel):
    formatted_text: str


# ---------------------------------------------------------------------------
# Certificates Schemas
# ---------------------------------------------------------------------------


class CertificateRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    created_at: datetime
    updated_at: datetime
    filename: str
    file_hash: str
    mime_type: str
    file_size_bytes: int
    extraction_method: str
    raw_text: str
    certificate_title: str
    issuing_organization: str
    recipient_name: str
    issue_date: str
    credential_id: str
    skills_topics: list[str]
    uncertain_fields: list[str]
    needs_verification: bool
    confidence_notes: str
    attach_certificate_file: bool
    post_id: uuid.UUID | None
    status: str
    error_message: str | None


class CertificateProcessResponse(BaseModel):
    certificate: CertificateRead
    post: PostRead | None = None
    duplicate_detected: bool = False
    auto_published: bool = False
    message: str


class CertificateVerifyAndGenerateRequest(BaseModel):
    certificate_title: str = Field(min_length=2, max_length=300)
    issuing_organization: str = Field(min_length=2, max_length=240)
    recipient_name: str = Field(default="", max_length=200)
    issue_date: str = Field(default="", max_length=100)
    credential_id: str = Field(default="", max_length=160)
    skills_topics: list[str] = Field(default_factory=list, max_length=20)
    attach_certificate_file: bool = True
    regenerate_post: bool = True
    auto_publish_if_enabled: bool = False


class CertificatePreviewRead(BaseModel):
    filename: str
    mime_type: str
    data_url: str | None = None
    note: str = ""


# ---------------------------------------------------------------------------
# GitHub Project Schemas
# ---------------------------------------------------------------------------


class GitHubProjectRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    created_at: datetime
    updated_at: datetime
    repo_url: str
    repo_full_name: str
    is_private: bool
    default_branch: str
    description: str
    purpose: str
    problem_solved: str
    key_features: list[str]
    technologies: list[str]
    technical_work: list[str]
    releases: list[str]
    evidence_items: list[dict]
    repo_snapshot_hash: str
    post_id: uuid.UUID | None
    status: str
    error_message: str | None


class GitHubAnalyzeRequest(BaseModel):
    repo_url: str = Field(min_length=10, max_length=500)
    user_notes: str = Field(default="", max_length=2000)
    force_regenerate: bool = False


class GitHubAnalyzeResponse(BaseModel):
    project: GitHubProjectRead
    post: PostRead | None = None
    duplicate_detected: bool = False
    auto_published: bool = False
    message: str


class GitHubAnalyzeJobStartResponse(BaseModel):
    job_id: str
    status: str
    stage_key: str
    stage_label: str
    description: str
    step_index: int
    total_steps: int


class GitHubAnalyzeJobStatusResponse(BaseModel):
    job_id: str
    repo_url: str
    status: Literal["running", "completed", "failed"]
    stage_key: str
    stage_label: str
    description: str
    step_index: int
    total_steps: int
    elapsed_seconds: float
    error_code: str | None = None
    error_message: str | None = None
    result: GitHubAnalyzeResponse | None = None


# ---------------------------------------------------------------------------
# Comment Schemas
# ---------------------------------------------------------------------------


class CommentRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    created_at: datetime
    updated_at: datetime
    post_url: str
    target_post_urn: str
    context_text: str
    writing_style: str
    comment_text: str
    ai_options: list[dict]
    status: str
    auto_triggered: bool
    linkedin_comment_urn: str | None
    api_status: int | None
    error_message: str | None
    submitted_at: datetime | None


class CommentGenerateRequest(BaseModel):
    post_url: str = Field(min_length=10, max_length=1000)
    context_text: str = Field(min_length=5, max_length=8000)
    writing_style: Literal[
        "thoughtful",
        "technical",
        "supportive",
        "question",
        "concise",
    ] = "thoughtful"
    user_perspective: str = Field(default="", max_length=2000)
    auto_publish_if_enabled: bool = False


class CommentCreateManualRequest(BaseModel):
    post_url: str = Field(min_length=10, max_length=1000)
    context_text: str = Field(default="", max_length=8000)
    writing_style: str = Field(default="manual", max_length=64)
    comment_text: str = Field(min_length=1, max_length=1250)


class CommentUpdateRequest(BaseModel):
    comment_text: str = Field(min_length=1, max_length=1250)
    approve: bool | None = None


class CommentPublishRequest(BaseModel):
    confirm_submit: bool = False


# ---------------------------------------------------------------------------
# Dashboard Schemas
# ---------------------------------------------------------------------------


class OllamaStatusRead(BaseModel):
    provider: str
    configured: bool
    available: bool
    connected: bool
    model_available: bool
    model_id: str | None
    base_url: str | None
    installed_models: list[str]
    reason: str
    state: str = "ready"
    runtime_available: bool = True
    model_installed: bool = True
    model_verified: bool = True
    inference_verified: bool = True
    gpu_mode: str = "unknown"
    last_benchmark: dict | None = None
    last_error: str | None = None
    models_dir: str | None = None


class HardwareInfoRead(BaseModel):
    cpu_name: str
    cpu_cores: int
    total_ram_gb: float
    available_ram_gb: float
    disk_free_gb: float
    gpu_name: str | None = None
    gpu_vram_gb: float = 0.0
    gpu_devices: list[dict] = Field(default_factory=list)
    recommended_model_id: str
    recommendation_reason: str
    models_dir: str


class CatalogModelRead(BaseModel):
    model_id: str
    display_name: str
    family: str
    quantization: str
    repo_id: str
    filename: str
    size_bytes: int
    sha256: str
    min_ram_gb: float
    recommended_vram_gb: float
    description: str
    installed: bool
    verified: bool
    integrity_note: str
    partial_bytes: int = 0
    file_path: str | None = None


class ModelDownloadStatusRead(BaseModel):
    model_id: str | None = None
    phase: str
    downloaded_bytes: int
    total_bytes: int
    percent: float
    speed_bps: float
    eta_seconds: float | None = None
    sha256_verified: bool
    error_message: str | None = None
    elapsed_seconds: float


class AISetupOverviewRead(BaseModel):
    hardware: HardwareInfoRead
    models: list[CatalogModelRead]
    runtime: OllamaStatusRead
    download: ModelDownloadStatusRead


class ModelActionRequest(BaseModel):
    model_id: str = Field(min_length=2, max_length=120)
    force_full_hash: bool = False


class DashboardSummaryRead(BaseModel):
    account: LinkedInAccountStatusRead
    ollama: OllamaStatusRead
    automation_paused: bool
    onboarding_completed: bool
    total_posts_published: int
    pending_drafts_count: int = 0
    certificates_processed: int
    github_projects_processed: int
    scheduled_posts_count: int
    failed_publications_count: int
    failed_comments_count: int
    comments_submitted_count: int
    recent_posts: list[PostRead]
    recent_audit_events: list[AuditEventRead]
