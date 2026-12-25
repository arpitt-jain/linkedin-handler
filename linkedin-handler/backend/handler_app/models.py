"""SQLAlchemy models for the LinkedIn Handler desktop application."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime

from sqlalchemy import (
    JSON,
    Boolean,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    Uuid,
)
from sqlalchemy.orm import Mapped, mapped_column

from handler_app.db import Base


def utc_now() -> datetime:
    return datetime.now(UTC)


class TimestampUUIDMixin:
    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, onupdate=utc_now, nullable=False
    )


class LinkedInConnection(TimestampUUIDMixin, Base):
    __tablename__ = "linkedin_connections"

    profile_key: Mapped[str] = mapped_column(String(32), unique=True, nullable=False, default="primary")
    member_sub: Mapped[str] = mapped_column(String(128), nullable=False, default="")
    person_urn: Mapped[str] = mapped_column(String(160), nullable=False, default="")
    display_name: Mapped[str] = mapped_column(String(200), nullable=False, default="")
    email: Mapped[str] = mapped_column(String(320), nullable=False, default="")
    profile_picture_url: Mapped[str] = mapped_column(String(1000), nullable=False, default="")
    encrypted_access_token: Mapped[str] = mapped_column(Text, nullable=False, default="")
    encrypted_refresh_token: Mapped[str | None] = mapped_column(Text, nullable=True)
    token_expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    refresh_token_expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    supports_refresh: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    granted_scopes: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="disconnected")
    last_error: Mapped[str | None] = mapped_column(Text, nullable=True)
    connected_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    disconnected_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class OAuthState(TimestampUUIDMixin, Base):
    __tablename__ = "oauth_states"

    state_hash: Mapped[str] = mapped_column(String(128), unique=True, index=True, nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class AutomationSettings(TimestampUUIDMixin, Base):
    __tablename__ = "automation_settings"

    settings_key: Mapped[str] = mapped_column(String(32), unique=True, nullable=False, default="primary")
    pause_all_automation: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    auto_publish_certificates: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    auto_publish_github: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    auto_comment: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    default_tone: Mapped[str] = mapped_column(String(64), nullable=False, default="authentic")
    preferred_language: Mapped[str] = mapped_column(String(64), nullable=False, default="English")
    max_hashtags: Mapped[int] = mapped_column(Integer, nullable=False, default=4)
    preferred_hashtags: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    blocked_hashtags: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    onboarding_completed: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)

    # Local runtime overrides (encrypted when secret)
    ollama_base_url: Mapped[str | None] = mapped_column(String(300), nullable=True)
    ollama_model: Mapped[str | None] = mapped_column(String(128), nullable=True)
    linkedin_client_id: Mapped[str | None] = mapped_column(String(200), nullable=True)
    encrypted_linkedin_client_secret: Mapped[str | None] = mapped_column(Text, nullable=True)
    linkedin_redirect_uri: Mapped[str | None] = mapped_column(String(500), nullable=True)
    encrypted_github_token: Mapped[str | None] = mapped_column(Text, nullable=True)


class PostRecord(TimestampUUIDMixin, Base):
    __tablename__ = "post_records"
    __table_args__ = (Index("ix_post_records_status_sched", "status", "scheduled_at"),)

    source_type: Mapped[str] = mapped_column(String(32), nullable=False, default="manual")
    source_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    title: Mapped[str] = mapped_column(String(240), nullable=False, default="")
    commentary: Mapped[str] = mapped_column(Text, nullable=False)
    hashtags: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    media_kind: Mapped[str | None] = mapped_column(String(32), nullable=True)  # image | document | none
    media_filename: Mapped[str | None] = mapped_column(String(255), nullable=True)
    media_path: Mapped[str | None] = mapped_column(String(1000), nullable=True)
    media_content_type: Mapped[str | None] = mapped_column(String(120), nullable=True)
    linkedin_media_urn: Mapped[str | None] = mapped_column(String(200), nullable=True)
    status: Mapped[str] = mapped_column(
        String(32), nullable=False, default="draft"
    )  # draft | needs_review | scheduled | publishing | published | failed | cancelled
    auto_triggered: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    idempotency_key: Mapped[str | None] = mapped_column(String(128), unique=True, nullable=True)
    scheduled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    linkedin_post_urn: Mapped[str | None] = mapped_column(String(200), nullable=True)
    api_status: Mapped[int | None] = mapped_column(Integer, nullable=True)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    retry_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    ambiguous_outcome: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)


class PersonalBrandProfile(TimestampUUIDMixin, Base):
    __tablename__ = "personal_brand_profiles"

    profile_key: Mapped[str] = mapped_column(String(32), unique=True, nullable=False, default="primary")
    full_name: Mapped[str] = mapped_column(String(160), nullable=False, default="")
    headline: Mapped[str] = mapped_column(String(260), nullable=False, default="")
    professional_background: Mapped[str] = mapped_column(Text, nullable=False, default="")
    skills: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    preferred_tone: Mapped[str] = mapped_column(String(64), nullable=False, default="authentic")
    writing_style: Mapped[str] = mapped_column(Text, nullable=False, default="concise, technical, grounded")
    preferred_language: Mapped[str] = mapped_column(String(64), nullable=False, default="English")
    project_history_summary: Mapped[str] = mapped_column(Text, nullable=False, default="")


class CertificateRecord(TimestampUUIDMixin, Base):
    __tablename__ = "certificate_records"

    filename: Mapped[str] = mapped_column(String(255), nullable=False)
    file_hash: Mapped[str] = mapped_column(String(64), unique=True, index=True, nullable=False)
    mime_type: Mapped[str] = mapped_column(String(120), nullable=False)
    file_size_bytes: Mapped[int] = mapped_column(Integer, nullable=False)
    stored_path: Mapped[str] = mapped_column(String(1000), nullable=False)
    extraction_method: Mapped[str] = mapped_column(String(64), nullable=False, default="")
    raw_text: Mapped[str] = mapped_column(Text, nullable=False, default="")
    certificate_title: Mapped[str] = mapped_column(String(300), nullable=False, default="")
    issuing_organization: Mapped[str] = mapped_column(String(240), nullable=False, default="")
    recipient_name: Mapped[str] = mapped_column(String(200), nullable=False, default="")
    issue_date: Mapped[str] = mapped_column(String(100), nullable=False, default="")
    credential_id: Mapped[str] = mapped_column(String(160), nullable=False, default="")
    skills_topics: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    uncertain_fields: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    needs_verification: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    confidence_notes: Mapped[str] = mapped_column(Text, nullable=False, default="")
    attach_certificate_file: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    post_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("post_records.id", ondelete="SET NULL"), nullable=True
    )
    status: Mapped[str] = mapped_column(
        String(32), nullable=False, default="extracted"
    )  # extracted | needs_review | draft_ready | published | failed
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)


class GitHubProjectRecord(TimestampUUIDMixin, Base):
    __tablename__ = "github_project_records"

    repo_url: Mapped[str] = mapped_column(String(500), nullable=False)
    repo_full_name: Mapped[str] = mapped_column(String(240), index=True, nullable=False)
    is_private: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    default_branch: Mapped[str] = mapped_column(String(100), nullable=False, default="main")
    description: Mapped[str] = mapped_column(Text, nullable=False, default="")
    purpose: Mapped[str] = mapped_column(Text, nullable=False, default="")
    problem_solved: Mapped[str] = mapped_column(Text, nullable=False, default="")
    key_features: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    technologies: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    technical_work: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    releases: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    evidence_items: Mapped[list[dict]] = mapped_column(JSON, nullable=False, default=list)
    repo_snapshot_hash: Mapped[str] = mapped_column(String(64), nullable=False, default="")
    post_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("post_records.id", ondelete="SET NULL"), nullable=True
    )
    status: Mapped[str] = mapped_column(
        String(32), nullable=False, default="analyzed"
    )  # analyzed | draft_ready | published | failed
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)


class CommentRecord(TimestampUUIDMixin, Base):
    __tablename__ = "comment_records"

    post_url: Mapped[str] = mapped_column(String(1000), nullable=False)
    target_post_urn: Mapped[str] = mapped_column(String(200), nullable=False)
    context_text: Mapped[str] = mapped_column(Text, nullable=False, default="")
    writing_style: Mapped[str] = mapped_column(String(64), nullable=False, default="thoughtful")
    comment_text: Mapped[str] = mapped_column(Text, nullable=False, default="")
    ai_options: Mapped[list[dict]] = mapped_column(JSON, nullable=False, default=list)
    status: Mapped[str] = mapped_column(
        String(32), nullable=False, default="draft"
    )  # draft | approved | submitting | submitted | failed
    auto_triggered: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    linkedin_comment_urn: Mapped[str | None] = mapped_column(String(240), nullable=True)
    api_status: Mapped[int | None] = mapped_column(Integer, nullable=True)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    submitted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class AuditEvent(Base):
    __tablename__ = "audit_events"

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, index=True, nullable=False
    )
    action: Mapped[str] = mapped_column(String(120), index=True, nullable=False)
    resource_type: Mapped[str] = mapped_column(String(64), nullable=False)
    resource_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="info")
    details: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
