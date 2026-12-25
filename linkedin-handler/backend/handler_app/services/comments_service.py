"""LinkedIn comment management: manual URL + context, AI drafting, and official API submission."""

from __future__ import annotations

import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session

from handler_app.config import DesktopSettings
from handler_app.formatting import format_linkedin_post
from handler_app.models import CommentRecord, utc_now
from handler_app.pilot_reuse import (
    DomainValidationError,
    EngagementAssistantAgent,
    EngagementInput,
    LinkedInAPIError,
    NotFoundError,
    OllamaClient,
    extract_post_urn_from_url_or_urn,
    get_logger,
    redact_sensitive_text,
)
from handler_app.schemas import (
    CommentCreateManualRequest,
    CommentGenerateRequest,
    CommentPublishRequest,
    CommentUpdateRequest,
)
from handler_app.security import record_audit
from handler_app.services.linkedin_desktop_service import LinkedInDesktopService
from handler_app.services.settings_service import SettingsService

logger = get_logger("desktop.comments")


class CommentsService:
    """Manages contextual LinkedIn comment drafting, human review, and API submission."""

    def __init__(
        self,
        db: Session,
        desktop_settings: DesktopSettings,
        *,
        ollama_client: OllamaClient | None = None,
        linkedin_service: LinkedInDesktopService | None = None,
    ) -> None:
        self.db = db
        self.desktop_settings = desktop_settings
        self.settings_service = SettingsService(db, desktop_settings)
        self._explicit_ollama = ollama_client
        self.linkedin = linkedin_service or LinkedInDesktopService(db, desktop_settings)
        self.engagement_agent = EngagementAssistantAgent()

    def _ollama(self) -> OllamaClient:
        return self._explicit_ollama or self.settings_service.build_ollama_client()

    def list_comments(self) -> list[CommentRecord]:
        stmt = select(CommentRecord).order_by(CommentRecord.created_at.desc())
        return list(self.db.scalars(stmt).all())

    def get_comment(self, comment_id: uuid.UUID) -> CommentRecord:
        row = self.db.scalar(select(CommentRecord).where(CommentRecord.id == comment_id))
        if row is None:
            raise NotFoundError("Comment record not found.")
        return row

    def generate_comment(self, payload: CommentGenerateRequest) -> CommentRecord:
        target_urn = extract_post_urn_from_url_or_urn(payload.post_url)
        cfg = self.settings_service.get_or_create_row()
        profile = self.settings_service.get_or_create_profile()
        brand_summary = self.settings_service.build_brand_context_summary()
        lang = profile.preferred_language or cfg.preferred_language

        perspective_parts = [f"Preferred language: {lang}."]
        if brand_summary:
            perspective_parts.append(f"Author style context:\n{brand_summary}")
        if payload.user_perspective.strip():
            perspective_parts.append(payload.user_perspective.strip())

        agent_input = EngagementInput(
            kind="comment",
            source_context=payload.context_text.strip(),
            user_perspective="\n".join(perspective_parts)[:2000],
            desired_tone=payload.writing_style,
        )
        res = self.engagement_agent.run(agent_input, self._ollama())
        options = [opt.model_dump() for opt in res.output.options]
        primary_body = options[0]["body"].strip() if options else ""
        if not primary_body:
            raise DomainValidationError("AI did not return a valid comment draft.")

        comment = CommentRecord(
            post_url=payload.post_url.strip(),
            target_post_urn=target_urn,
            context_text=payload.context_text.strip(),
            writing_style=payload.writing_style,
            comment_text=format_linkedin_post(primary_body)[:1250],
            ai_options=options,
            status="draft",
        )
        self.db.add(comment)
        self.db.flush()

        record_audit(
            self.db,
            action="comment.generated",
            resource_type="comment",
            resource_id=str(comment.id),
            status_label="success",
            details={"target_post_urn": target_urn, "style": payload.writing_style, "draft_only": True},
        )
        self.db.commit()
        self.db.refresh(comment)
        return comment

    def create_manual_comment(self, payload: CommentCreateManualRequest) -> CommentRecord:
        target_urn = extract_post_urn_from_url_or_urn(payload.post_url)
        comment = CommentRecord(
            post_url=payload.post_url.strip(),
            target_post_urn=target_urn,
            context_text=payload.context_text.strip(),
            writing_style=payload.writing_style,
            comment_text=payload.comment_text.strip(),
            ai_options=[],
            status="draft",
        )
        self.db.add(comment)
        self.db.flush()
        record_audit(
            self.db,
            action="comment.created_manual",
            resource_type="comment",
            resource_id=str(comment.id),
            status_label="info",
            details={"target_post_urn": target_urn},
        )
        self.db.commit()
        self.db.refresh(comment)
        return comment

    def update_comment(self, comment_id: uuid.UUID, payload: CommentUpdateRequest) -> CommentRecord:
        comment = self.get_comment(comment_id)
        if comment.status == "submitted":
            raise DomainValidationError("Submitted LinkedIn comments cannot be edited.")
        comment.comment_text = format_linkedin_post(payload.comment_text.strip())
        if payload.approve is True:
            comment.status = "approved"
        elif payload.approve is False or comment.status == "failed":
            comment.status = "draft"
            comment.error_message = None
        self.db.commit()
        self.db.refresh(comment)
        return comment

    def publish_comment(self, comment_id: uuid.UUID, payload: CommentPublishRequest) -> CommentRecord:
        if not payload.confirm_submit:
            raise DomainValidationError(
                "Explicit confirmation (confirm_submit=true) is required to publish a comment."
            )
        comment = self.get_comment(comment_id)
        if comment.status == "submitted" and comment.linkedin_comment_urn:
            raise DomainValidationError("Duplicate comment submission prevented.")
        if not comment.comment_text.strip():
            raise DomainValidationError("Comment text cannot be empty.")

        comment.status = "submitting"
        self.db.flush()
        try:
            res = self.linkedin.submit_comment(
                target_post_urn=comment.target_post_urn,
                comment_text=format_linkedin_post(comment.comment_text.strip()),
            )
        except LinkedInAPIError as exc:
            comment.status = "failed"
            comment.api_status = exc.api_status
            comment.error_message = redact_sensitive_text(exc.message)
            record_audit(
                self.db,
                action="comment.submit.failed",
                resource_type="comment",
                resource_id=str(comment.id),
                status_label="error",
                details={"api_status": exc.api_status, "error": comment.error_message},
            )
            self.db.commit()
            raise

        comment.status = "submitted"
        comment.linkedin_comment_urn = res.urn
        comment.api_status = res.api_status
        comment.submitted_at = utc_now()
        comment.error_message = None

        record_audit(
            self.db,
            action="comment.submitted",
            resource_type="comment",
            resource_id=str(comment.id),
            status_label="success",
            details={"target_post_urn": comment.target_post_urn, "comment_urn": res.urn},
        )
        self.db.commit()
        self.db.refresh(comment)
        return comment

    def retry_failed_comment(self, comment_id: uuid.UUID) -> CommentRecord:
        comment = self.get_comment(comment_id)
        if comment.status != "failed":
            raise DomainValidationError("Only failed comments can be retried.")
        return self.publish_comment(comment_id, CommentPublishRequest(confirm_submit=True))
