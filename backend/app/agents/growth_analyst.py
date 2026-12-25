import json

from app.agents.base import BaseSpecialistAgent
from app.agents.schemas import GrowthAnalysisInput, GrowthAnalysisOutput
from app.ai.untrusted import sanitize_untrusted_text


class GrowthAnalystAgent(BaseSpecialistAgent[GrowthAnalysisInput, GrowthAnalysisOutput]):
    agent_name = "growth_analyst"
    description = (
        "Analyzes user-supplied LinkedIn metrics and engagement rates to surface "
        "best-performing content patterns and actionable recommendations."
    )
    input_schema = GrowthAnalysisInput
    output_schema = GrowthAnalysisOutput

    @property
    def system_prompt(self) -> str:
        return (
            "You are the Growth Analyst Agent for LINKEDIN PILOT. "
            "Analyze ONLY the user-supplied performance snapshots and calculated engagement rates "
            "provided in the input. Never fabricate metrics, impressions, or trends that are not "
            "supported by the supplied rows. Be transparent about small sample sizes when few "
            "snapshots exist, and offer practical, concrete content recommendations."
        )

    def build_user_prompt(self, payload: GrowthAnalysisInput) -> str:
        safe_data = sanitize_untrusted_text(
            json.dumps(payload.model_dump(), ensure_ascii=False),
            source="user_supplied_analytics",
        )
        return (
            "Analyze the following manually logged LinkedIn performance metrics "
            "and pillar summaries:\n\n"
            f"{safe_data}"
        )
