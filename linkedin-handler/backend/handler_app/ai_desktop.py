"""Desktop Ollama client wrapper with diagnostic metadata, truncation detection, and length retry."""

from __future__ import annotations

import json
import threading
import time
from collections.abc import Callable
from typing import TypeVar

import httpx
from pydantic import BaseModel, ValidationError

from handler_app.pilot_reuse import (
    AIUsageMetrics,
    OllamaClient,
    OllamaModelUnavailableError,
    OllamaUnavailableError,
    PilotSettings,
    UpstreamAIError,
    get_logger,
    redact_sensitive_text,
)

logger = get_logger("desktop.ai")

TModel = TypeVar("TModel", bound=BaseModel)

_RETRYABLE_STATUS_CODES = {500, 502, 503, 504}
_RETRYABLE_HTTPX_ERRORS = (
    httpx.TimeoutException,
    httpx.ConnectError,
    httpx.RemoteProtocolError,
)
_LOCK = threading.Lock()
_SEMAPHORES: dict[int, threading.BoundedSemaphore] = {}


def _get_semaphore(limit: int) -> threading.BoundedSemaphore:
    bounded = max(1, limit)
    with _LOCK:
        if bounded not in _SEMAPHORES:
            _SEMAPHORES[bounded] = threading.BoundedSemaphore(bounded)
        return _SEMAPHORES[bounded]


def _strip_fences(raw_text: str) -> str:
    cleaned = raw_text.strip()
    if cleaned.startswith("```"):
        lines = cleaned.splitlines()
        if lines and lines[0].startswith("```"):
            lines = lines[1:]
        if lines and lines[-1].strip() == "```":
            lines = lines[:-1]
        cleaned = "\n".join(lines).strip()
    return cleaned


class DesktopAILengthError(UpstreamAIError):
    """Raised when Ollama hits output/context limits even after controlled concise retry."""

    def __init__(self, message: str) -> None:
        super().__init__(message, code="ai_output_limit")


class DesktopOllamaClient(OllamaClient):
    """Hardened local Ollama client capturing safe metadata and retrying truncated JSON once."""

    def __init__(
        self,
        settings: PilotSettings,
        *,
        http_client: httpx.Client | None = None,
        sleep_fn: Callable[[float], None] = time.sleep,
    ) -> None:
        super().__init__(settings, http_client=http_client, sleep_fn=sleep_fn)

    def _run_single_attempt(
        self,
        *,
        resolved_model: str,
        instructions: str,
        user_input: str,
        text_format: type[TModel],
        token_limit: int,
        temperature: float | None,
    ):
        from app.ai.client import (  # type: ignore[import-not-found]
            AIIncompleteResponseError,
            AIRefusalError,
            AIValidationError,
            StructuredGenerationResult,
            _extract_error_message,
        )

        payload = self._build_request_payload(
            resolved_model=resolved_model,
            instructions=instructions,
            user_input=user_input,
            text_format=text_format,
            max_output_tokens=token_limit,
            temperature=temperature,
        )

        max_http_attempts = self.settings.ollama_max_retries + 1
        last_error: Exception | None = None
        response: httpx.Response | None = None

        with _get_semaphore(self.settings.ollama_max_concurrency):
            for attempt in range(1, max_http_attempts + 1):
                try:
                    candidate = self._post_chat(payload)
                except _RETRYABLE_HTTPX_ERRORS as exc:
                    last_error = exc
                    logger.warning(
                        "Transient Ollama error on attempt %d/%d: %s",
                        attempt,
                        max_http_attempts,
                        type(exc).__name__,
                    )
                    if attempt < max_http_attempts:
                        self._sleep(self.settings.ollama_retry_base_seconds * (2 ** (attempt - 1)))
                    continue

                if candidate.status_code == 404:
                    raise OllamaModelUnavailableError(
                        f"Local model '{resolved_model}' is not available in Ollama. "
                        f"Run 'ollama pull {resolved_model}'."
                    )
                if candidate.status_code in _RETRYABLE_STATUS_CODES:
                    last_error = UpstreamAIError(f"Ollama returned HTTP {candidate.status_code}.")
                    if attempt < max_http_attempts:
                        self._sleep(self.settings.ollama_retry_base_seconds * (2 ** (attempt - 1)))
                    continue
                if candidate.status_code >= 400:
                    detail = redact_sensitive_text(_extract_error_message(candidate))
                    if "not found" in detail.lower():
                        raise OllamaModelUnavailableError(
                            f"Local model '{resolved_model}' is not available in Ollama."
                        )
                    raise UpstreamAIError(f"Ollama request failed ({candidate.status_code}): {detail}")

                response = candidate
                break

        if response is None:
            if isinstance(last_error, httpx.ConnectError):
                raise OllamaUnavailableError(
                    f"Ollama server is not reachable at {self.settings.ollama_base_url}. "
                    "Start Ollama locally (ollama serve) and retry."
                ) from last_error
            err_name = type(last_error).__name__ if last_error else "UnknownError"
            raise UpstreamAIError(
                f"Local Ollama request failed after {max_http_attempts} attempts ({err_name})."
            ) from last_error

        try:
            data = response.json()
        except ValueError as exc:
            raise AIValidationError("Ollama response was not valid JSON.") from exc

        if not isinstance(data, dict):
            raise AIValidationError("Ollama response payload must be a JSON object.")

        if data.get("error"):
            err_text = redact_sensitive_text(str(data["error"]))
            if "not found" in err_text.lower():
                raise OllamaModelUnavailableError(
                    f"Local model '{resolved_model}' is not available in Ollama."
                )
            raise UpstreamAIError(f"Ollama returned an error: {err_text}")

        message = data.get("message")
        raw_content = (
            message.get("content", "")
            if isinstance(message, dict)
            else str(data.get("response", ""))
        )
        done_reason = str(data.get("done_reason") or "")
        prompt_tokens = int(data.get("prompt_eval_count") or 0)
        output_tokens = int(data.get("eval_count") or 0)
        cleaned = _strip_fences(str(raw_content))

        json_truncated = False
        parsed_json: object = None
        if not cleaned:
            json_truncated = True
        else:
            try:
                parsed_json = json.loads(cleaned)
            except ValueError:
                json_truncated = True

        logger.info(
            "Ollama inference diagnostic",
            extra={
                "structured_data": {
                    "model": str(data.get("model") or resolved_model),
                    "http_status": response.status_code,
                    "done_reason": done_reason or "unknown",
                    "prompt_eval_count": prompt_tokens,
                    "eval_count": output_tokens,
                    "num_ctx": self.settings.ollama_num_ctx,
                    "num_predict": token_limit,
                    "json_truncated": json_truncated,
                }
            },
        )

        if not cleaned:
            if done_reason == "length":
                raise AIIncompleteResponseError("length")
            raise AIValidationError("Ollama returned empty output instead of JSON.")

        if json_truncated:
            if done_reason == "length":
                raise AIIncompleteResponseError("length")
            raise AIValidationError("Model output was truncated or not valid JSON.")

        if isinstance(parsed_json, dict) and isinstance(parsed_json.get("refusal"), str):
            if "refusal" not in text_format.model_fields:
                raise AIRefusalError(parsed_json["refusal"])

        try:
            validated = text_format.model_validate(parsed_json)
        except ValidationError as exc:
            if done_reason == "length":
                raise AIIncompleteResponseError("length") from exc
            raise AIValidationError("Model output failed structured schema validation.") from exc

        metrics = AIUsageMetrics(
            model_id=str(data.get("model") or resolved_model),
            input_tokens=prompt_tokens,
            output_tokens=output_tokens,
            total_tokens=prompt_tokens + output_tokens,
            estimated_cost_usd=0.0,
        )
        response_id = str(data["created_at"]) if data.get("created_at") else None
        return StructuredGenerationResult(
            parsed=validated,
            usage=metrics,
            response_id=response_id,
        )

    def parse_structured(
        self,
        *,
        instructions: str,
        user_input: str,
        text_format: type[TModel],
        model: str | None = None,
        max_output_tokens: int | None = None,
        temperature: float | None = None,
    ):
        from app.ai.client import (  # type: ignore[import-not-found]
            AIConfigurationError,
            AIIncompleteResponseError,
            AIValidationError,
        )

        base_url = self.settings.ollama_base_url.strip().rstrip("/")
        resolved_model = (model or self.settings.ollama_model).strip()
        if not base_url:
            raise AIConfigurationError("OLLAMA_BASE_URL is not configured.")
        if not resolved_model:
            raise AIConfigurationError("OLLAMA_MODEL is not configured.")

        base_limit = max_output_tokens or self.settings.ollama_num_predict
        try:
            return self._run_single_attempt(
                resolved_model=resolved_model,
                instructions=instructions,
                user_input=user_input,
                text_format=text_format,
                token_limit=base_limit,
                temperature=temperature,
            )
        except (AIIncompleteResponseError, AIValidationError) as first_exc:
            # One controlled retry with higher output budget and explicit conciseness constraint
            boosted_limit = min(4096, max(base_limit + 1024, 3072))
            concise_instructions = (
                f"{instructions}\n"
                "CRITICAL: Keep every JSON field and array concise so the entire JSON object "
                "completes well within the output token limit (max 5 items per array)."
            )
            concise_input = (
                f"{user_input}\n\n"
                "[System retry note: Previous generation was truncated. Produce a shorter, valid JSON object.]"
            )
            logger.warning(
                "Retrying Ollama structured generation after %s (num_predict=%d -> %d)",
                type(first_exc).__name__,
                base_limit,
                boosted_limit,
            )
            try:
                return self._run_single_attempt(
                    resolved_model=resolved_model,
                    instructions=concise_instructions,
                    user_input=concise_input,
                    text_format=text_format,
                    token_limit=boosted_limit,
                    temperature=temperature,
                )
            except (AIIncompleteResponseError, AIValidationError) as retry_exc:
                raise DesktopAILengthError(
                    "AI generation reached its output limit even after retrying with a shorter response. "
                    "Please retry or shorten your optional notes."
                ) from retry_exc
