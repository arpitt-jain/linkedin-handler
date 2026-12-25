from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Generic, TypeVar

from pydantic import BaseModel

from app.ai.client import AIUsageMetrics, OllamaClient

TInput = TypeVar("TInput", bound=BaseModel)
TOutput = TypeVar("TOutput", bound=BaseModel)


@dataclass(slots=True)
class AgentExecutionResult(Generic[TOutput]):  # noqa: UP046
    agent_name: str
    output: TOutput
    usage: AIUsageMetrics
    response_id: str | None = None


class BaseSpecialistAgent(ABC, Generic[TInput, TOutput]):  # noqa: UP046
    """Base contract for every independent LINKEDIN PILOT AI agent."""

    agent_name: str
    description: str
    input_schema: type[TInput]
    output_schema: type[TOutput]
    temperature: float | None = None

    @property
    @abstractmethod
    def system_prompt(self) -> str:
        """Return the dedicated safety-hardened system instructions for this agent."""

    @abstractmethod
    def build_user_prompt(self, payload: TInput) -> str:
        """Serialize validated input and untrusted context into a structured prompt."""

    def run(
        self,
        payload: TInput,
        client: OllamaClient,
        *,
        model: str | None = None,
        max_output_tokens: int | None = None,
    ) -> AgentExecutionResult[TOutput]:
        validated_input = (
            payload
            if isinstance(payload, self.input_schema)
            else self.input_schema.model_validate(payload)
        )
        prompt = self.build_user_prompt(validated_input)
        result = client.parse_structured(
            instructions=self.system_prompt,
            user_input=prompt,
            text_format=self.output_schema,
            model=model,
            max_output_tokens=max_output_tokens,
            temperature=self.temperature,
        )
        return AgentExecutionResult(
            agent_name=self.agent_name,
            output=result.parsed,
            usage=result.usage,
            response_id=result.response_id,
        )
