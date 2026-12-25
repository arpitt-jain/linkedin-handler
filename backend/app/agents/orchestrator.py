import uuid
from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.agents.base import AgentExecutionResult, BaseSpecialistAgent
from app.agents.content_strategist import ContentStrategistAgent
from app.agents.engagement_assistant import EngagementAssistantAgent
from app.agents.growth_analyst import GrowthAnalystAgent
from app.agents.linkedin_post_writer import LinkedInPostWriterAgent
from app.agents.profile_auditor import ProfileAuditorAgent
from app.agents.project_intelligence import ProjectIntelligenceAgent
from app.agents.schemas import (
    ContentStrategyInput,
    ContentStrategyOutput,
    EngagementInput,
    EngagementOutput,
    GrowthAnalysisInput,
    GrowthAnalysisOutput,
    PostWriterInput,
    PostWriterOutput,
    ProfileAuditInput,
    ProfileAuditOutput,
    ProjectIntelligenceInput,
    ProjectIntelligenceOutput,
)
from app.ai.client import AIRefusalError, OllamaClient
from app.core.config import Settings
from app.core.exceptions import AppError, ConflictError, UpstreamAIError
from app.core.logging import get_logger, redact_sensitive_text, sanitize_log_mapping
from app.db.base import utc_now
from app.models.telemetry import AgentRun
from app.repositories.audit_repo import AuditLogRepository

logger = get_logger("agents.orchestrator")


@dataclass(frozen=True, slots=True)
class AgentDescriptorInfo:
    id: str
    name: str
    responsibility: str
    phase: int


AGENT_CATALOG: tuple[AgentDescriptorInfo, ...] = (
    AgentDescriptorInfo(
        id="central_orchestrator",
        name="Central Orchestrator",
        responsibility=(
            "Coordinates specialist agents, injects user-scoped Knowledge Base context, "
            "prevents duplicate runs, and logs token usage and execution state."
        ),
        phase=3,
    ),
    AgentDescriptorInfo(
        id="profile_auditor",
        name="Profile Auditor Agent",
        responsibility=ProfileAuditorAgent.description,
        phase=3,
    ),
    AgentDescriptorInfo(
        id="project_intelligence",
        name="Project Intelligence Agent",
        responsibility=ProjectIntelligenceAgent.description,
        phase=3,
    ),
    AgentDescriptorInfo(
        id="content_strategist",
        name="Content Strategist Agent",
        responsibility=ContentStrategistAgent.description,
        phase=3,
    ),
    AgentDescriptorInfo(
        id="linkedin_post_writer",
        name="LinkedIn Post Writer Agent",
        responsibility=LinkedInPostWriterAgent.description,
        phase=3,
    ),
    AgentDescriptorInfo(
        id="engagement_assistant",
        name="Engagement Assistant Agent",
        responsibility=EngagementAssistantAgent.description,
        phase=3,
    ),
    AgentDescriptorInfo(
        id="growth_analyst",
        name="Growth Analyst Agent",
        responsibility=GrowthAnalystAgent.description,
        phase=3,
    ),
)


class CentralOrchestrator:
    """Coordinates specialist agents with idempotency, context passing, and run logging."""

    def __init__(
        self,
        db: Session,
        settings: Settings,
        *,
        ai_client: OllamaClient | None = None,
    ) -> None:
        self.db = db
        self.settings = settings
        self.ai_client = ai_client or OllamaClient(settings)
        self.audit = AuditLogRepository(db)

        self.profile_auditor = ProfileAuditorAgent()
        self.project_intelligence = ProjectIntelligenceAgent()
        self.content_strategist = ContentStrategistAgent()
        self.post_writer = LinkedInPostWriterAgent()
        self.engagement_assistant = EngagementAssistantAgent()
        self.growth_analyst = GrowthAnalystAgent()

    def list_runs(
        self,
        user_id: uuid.UUID,
        *,
        agent_name: str | None = None,
        limit: int = 25,
    ) -> list[AgentRun]:
        stmt = select(AgentRun).where(AgentRun.user_id == user_id)
        if agent_name:
            stmt = stmt.where(AgentRun.agent_name == agent_name)
        stmt = stmt.order_by(AgentRun.created_at.desc()).limit(limit)
        return list(self.db.scalars(stmt).all())

    def get_run_for_user(self, user_id: uuid.UUID, run_id: uuid.UUID) -> AgentRun | None:
        stmt = select(AgentRun).where(AgentRun.id == run_id, AgentRun.user_id == user_id)
        return self.db.scalar(stmt)

    def _find_duplicate_run(
        self,
        *,
        user_id: uuid.UUID,
        agent_name: str,
        idempotency_key: str | None,
    ) -> AgentRun | None:
        if not idempotency_key:
            return None
        stmt = (
            select(AgentRun)
            .where(
                AgentRun.user_id == user_id,
                AgentRun.agent_name == agent_name,
                AgentRun.idempotency_key == idempotency_key,
            )
            .order_by(AgentRun.created_at.desc())
        )
        return self.db.scalar(stmt)

    def execute_agent(
        self,
        *,
        user_id: uuid.UUID,
        agent: BaseSpecialistAgent,
        payload: object,
        input_summary: dict,
        idempotency_key: str | None = None,
    ) -> tuple[AgentExecutionResult, AgentRun]:
        """Run a specialist agent under orchestration, persisting AgentRun telemetry."""
        existing = self._find_duplicate_run(
            user_id=user_id,
            agent_name=agent.agent_name,
            idempotency_key=idempotency_key,
        )
        if existing is not None:
            if existing.status == "running":
                raise ConflictError(
                    f"Job '{agent.agent_name}' with this idempotency key is already running."
                )
            if existing.status == "completed":
                raise ConflictError(
                    f"Duplicate execution prevented for '{agent.agent_name}' "
                    f"(idempotency key already completed)."
                )

        run_record = AgentRun(
            user_id=user_id,
            agent_name=agent.agent_name,
            idempotency_key=idempotency_key,
            status="running",
            input_summary=sanitize_log_mapping(input_summary),
            output_summary={},
            model_id=self.settings.ollama_model or None,
            started_at=utc_now(),
        )
        self.db.add(run_record)
        self.db.flush()

        try:
            result = agent.run(payload, self.ai_client)
        except AIRefusalError as exc:
            run_record.status = "refused"
            run_record.error_message = redact_sensitive_text(exc.message)
            run_record.completed_at = utc_now()
            self.audit.log_event(
                user_id=user_id,
                action=f"agent.{agent.agent_name}.refused",
                resource_type="agent_run",
                resource_id=str(run_record.id),
            )
            self.db.commit()
            raise
        except AppError as exc:
            run_record.status = "failed"
            run_record.error_message = redact_sensitive_text(exc.message)
            run_record.completed_at = utc_now()
            self.audit.log_event(
                user_id=user_id,
                action=f"agent.{agent.agent_name}.failed",
                resource_type="agent_run",
                resource_id=str(run_record.id),
            )
            self.db.commit()
            raise
        except Exception as exc:
            safe_err = redact_sensitive_text(str(exc))
            logger.error("Unexpected failure in agent %s: %s", agent.agent_name, safe_err)
            run_record.status = "failed"
            run_record.error_message = f"Unexpected failure ({type(exc).__name__})."
            run_record.completed_at = utc_now()
            self.db.commit()
            raise UpstreamAIError(f"Agent '{agent.agent_name}' execution failed.") from exc

        run_record.status = "completed"
        run_record.model_id = result.usage.model_id
        run_record.input_tokens = result.usage.input_tokens
        run_record.output_tokens = result.usage.output_tokens
        run_record.estimated_cost_usd = result.usage.estimated_cost_usd
        run_record.completed_at = utc_now()
        run_record.output_summary = {
            "response_id": result.response_id,
            "total_tokens": result.usage.total_tokens,
        }
        self.audit.log_event(
            user_id=user_id,
            action=f"agent.{agent.agent_name}.completed",
            resource_type="agent_run",
            resource_id=str(run_record.id),
            metadata={
                "model_id": result.usage.model_id,
                "total_tokens": result.usage.total_tokens,
            },
        )
        self.db.flush()
        return result, run_record

    def run_profile_audit(
        self,
        user_id: uuid.UUID,
        payload: ProfileAuditInput,
        *,
        idempotency_key: str | None = None,
    ) -> tuple[ProfileAuditOutput, AgentRun]:
        res, run_rec = self.execute_agent(
            user_id=user_id,
            agent=self.profile_auditor,
            payload=payload,
            input_summary={"label": payload.label, "target_role": payload.target_role},
            idempotency_key=idempotency_key,
        )
        return res.output, run_rec

    def run_project_intelligence(
        self,
        user_id: uuid.UUID,
        payload: ProjectIntelligenceInput,
        *,
        idempotency_key: str | None = None,
    ) -> tuple[ProjectIntelligenceOutput, AgentRun]:
        res, run_rec = self.execute_agent(
            user_id=user_id,
            agent=self.project_intelligence,
            payload=payload,
            input_summary={"slug": payload.slug, "name": payload.name},
            idempotency_key=idempotency_key,
        )
        return res.output, run_rec

    def run_content_strategy(
        self,
        user_id: uuid.UUID,
        payload: ContentStrategyInput,
        *,
        idempotency_key: str | None = None,
    ) -> tuple[ContentStrategyOutput, AgentRun]:
        res, run_rec = self.execute_agent(
            user_id=user_id,
            agent=self.content_strategist,
            payload=payload,
            input_summary={
                "target_audience": payload.target_audience,
                "pillars_count": len(payload.pillars),
            },
            idempotency_key=idempotency_key,
        )
        return res.output, run_rec

    def run_post_writer(
        self,
        user_id: uuid.UUID,
        payload: PostWriterInput,
        *,
        idempotency_key: str | None = None,
    ) -> tuple[PostWriterOutput, AgentRun]:
        res, run_rec = self.execute_agent(
            user_id=user_id,
            agent=self.post_writer,
            payload=payload,
            input_summary={"topic": payload.topic, "post_format": payload.post_format},
            idempotency_key=idempotency_key,
        )
        return res.output, run_rec

    def run_engagement_assistant(
        self,
        user_id: uuid.UUID,
        payload: EngagementInput,
        *,
        idempotency_key: str | None = None,
    ) -> tuple[EngagementOutput, AgentRun]:
        res, run_rec = self.execute_agent(
            user_id=user_id,
            agent=self.engagement_assistant,
            payload=payload,
            input_summary={"kind": payload.kind, "desired_tone": payload.desired_tone},
            idempotency_key=idempotency_key,
        )
        return res.output, run_rec

    def run_growth_analyst(
        self,
        user_id: uuid.UUID,
        payload: GrowthAnalysisInput,
        *,
        idempotency_key: str | None = None,
    ) -> tuple[GrowthAnalysisOutput, AgentRun]:
        res, run_rec = self.execute_agent(
            user_id=user_id,
            agent=self.growth_analyst,
            payload=payload,
            input_summary={"metrics_count": len(payload.metrics)},
            idempotency_key=idempotency_key,
        )
        return res.output, run_rec
