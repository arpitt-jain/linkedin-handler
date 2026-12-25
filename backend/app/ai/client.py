import json
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass
from typing import TypeVar

import httpx
from pydantic import BaseModel, ValidationError

from app.core.config import Settings
from app.core.exceptions import (
    DomainValidationError,
    ServiceUnavailableError,
    UpstreamAIError,
)
from app.core.logging import get_logger

logger = get_logger("ai.client")

TModel = TypeVar("TModel", bound=BaseModel)

_RETRYABLE_STATUS_CODES = {500, 502, 503, 504}
_RETRYABLE_HTTPX_ERRORS = (
    httpx.TimeoutException,
    httpx.ConnectError,
    httpx.RemoteProtocolError,
)

_SEMAPHORE_LOCK = threading.Lock()
_INFERENCE_SEMAPHORES: dict[int, threading.BoundedSemaphore] = {}


def _get_inference_semaphore(max_concurrency: int) -> threading.BoundedSemaphore:
    """Bound concurrent local inference calls to protect RAM and laptop VRAM."""
    limit = max(1, max_concurrency)
    with _SEMAPHORE_LOCK:
        if limit not in _INFERENCE_SEMAPHORES:
            _INFERENCE_SEMAPHORES[limit] = threading.BoundedSemaphore(limit)
        return _INFERENCE_SEMAPHORES[limit]


class AIConfigurationError(ServiceUnavailableError):
    def __init__(self, message: str = "Local AI provider is not configured.") -> None:
        super().__init__(message, code="ai_not_configured")


class OllamaUnavailableError(ServiceUnavailableError):
    def __init__(
        self,
        message: str = "Local Ollama server is unavailable. Start Ollama and retry.",
    ) -> None:
        super().__init__(message, code="ollama_unavailable")


class OllamaModelUnavailableError(ServiceUnavailableError):
    def __init__(self, message: str) -> None:
        super().__init__(message, code="ollama_model_unavailable")


class AIRefusalError(DomainValidationError):
    def __init__(self, reason: str) -> None:
        super().__init__(f"AI request refused: {reason}")


class AIIncompleteResponseError(UpstreamAIError):
    def __init__(self, reason: str) -> None:
        super().__init__(
            f"AI response did not complete ({reason}).",
            code="ai_incomplete_response",
        )


class AIValidationError(UpstreamAIError):
    def __init__(self, message: str) -> None:
        super().__init__(message, code="ai_invalid_output")


@dataclass(slots=True)
class AIUsageMetrics:
    model_id: str
    input_tokens: int
    output_tokens: int
    total_tokens: int
    estimated_cost_usd: float = 0.0


@dataclass(slots=True)
class StructuredGenerationResult[TModel: BaseModel]:
    parsed: TModel
    usage: AIUsageMetrics
    response_id: str | None = None


def _is_model_installed(requested_model: str, installed_models: list[str]) -> bool:
    normalized = requested_model.strip()
    if not normalized:
        return False
    if normalized in installed_models:
        return True
    if ":" not in normalized and f"{normalized}:latest" in installed_models:
        return True
    return False


def _strip_json_fences(raw_text: str) -> str:
    cleaned = raw_text.strip()
    if cleaned.startswith("```"):
        lines = cleaned.splitlines()
        if lines and lines[0].startswith("```"):
            lines = lines[1:]
        if lines and lines[-1].strip() == "```":
            lines = lines[:-1]
        cleaned = "\n".join(lines).strip()
    return cleaned


def get_ollama_availability(
    settings: Settings,
    *,
    http_client: httpx.Client | None = None,
) -> dict[str, object]:
    """Probe the local Ollama HTTP API for connectivity and requested model availability."""
    base_url = settings.ollama_base_url.strip().rstrip("/")
    model_id = settings.ollama_model.strip()
    configured = bool(settings.ai_provider == "ollama" and base_url and model_id)

    base_payload: dict[str, object] = {
        "provider": settings.ai_provider,
        "configured": configured,
        "available": False,
        "connected": False,
        "model_available": False,
        "model_id": model_id or None,
        "base_url": base_url or None,
        "installed_models": [],
        "num_ctx": settings.ollama_num_ctx,
        "max_output_tokens": settings.ollama_num_predict,
        "timeout_seconds": settings.ollama_request_timeout_seconds,
        "reason": "",
    }

    if not base_url or not model_id:
        base_payload["reason"] = "OLLAMA_BASE_URL and OLLAMA_MODEL must both be set."
        return base_payload

    probe_timeout = min(settings.ollama_request_timeout_seconds, 3.0)
    try:
        if http_client is not None:
            resp = http_client.get(f"{base_url}/api/tags", timeout=probe_timeout)
        else:
            with httpx.Client(timeout=probe_timeout) as client:
                resp = client.get(f"{base_url}/api/tags")
    except httpx.TimeoutException:
        base_payload["reason"] = (
            f"Timed out connecting to local Ollama server at {base_url}. "
            "Ensure Ollama is running."
        )
        return base_payload
    except httpx.HTTPError:
        base_payload["reason"] = (
            f"Ollama server is not reachable at {base_url}. "
            "Start Ollama locally (e.g. 'ollama serve')."
        )
        return base_payload

    if resp.status_code != 200:
        base_payload["reason"] = (
            f"Ollama health probe returned HTTP {resp.status_code} at {base_url}."
        )
        return base_payload

    try:
        data = resp.json()
    except ValueError:
        base_payload["reason"] = "Ollama returned non-JSON metadata from /api/tags."
        return base_payload

    installed: list[str] = []
    for item in data.get("models") or []:
        if isinstance(item, dict) and item.get("name"):
            installed.append(str(item["name"]))

    model_present = _is_model_installed(model_id, installed)
    base_payload["connected"] = True
    base_payload["installed_models"] = installed
    base_payload["model_available"] = model_present
    base_payload["available"] = model_present

    if model_present:
        base_payload["reason"] = (
            f"Ollama is running at {base_url} and local model '{model_id}' is ready."
        )
    else:
        installed_summary = ", ".join(installed) if installed else "none"
        base_payload["reason"] = (
            f"Ollama is running, but model '{model_id}' is not installed "
            f"(installed: {installed_summary}). Run 'ollama pull {model_id}'."
        )
    return base_payload


class OllamaClient:
    """Centralized local Ollama HTTP client with retries, timeouts, and Pydantic validation."""

    def __init__(
        self,
        settings: Settings,
        *,
        http_client: httpx.Client | None = None,
        sleep_fn: Callable[[float], None] = time.sleep,
    ) -> None:
        self.settings = settings
        self._http_client = http_client
        self._sleep = sleep_fn

    def check_availability(self) -> dict[str, object]:
        return get_ollama_availability(self.settings, http_client=self._http_client)

    def _build_request_payload(
        self,
        *,
        resolved_model: str,
        instructions: str,
        user_input: str,
        text_format: type[TModel],
        max_output_tokens: int | None,
        temperature: float | None,
    ) -> dict[str, object]:
        token_limit = max_output_tokens or self.settings.ollama_num_predict
        resolved_temp = (
            temperature if temperature is not None else self.settings.ollama_temperature
        )
        options: dict[str, object] = {
            "num_ctx": self.settings.ollama_num_ctx,
            "num_predict": token_limit,
        }
        if resolved_temp is not None:
            options["temperature"] = resolved_temp
        if self.settings.ollama_num_gpu is not None:
            options["num_gpu"] = self.settings.ollama_num_gpu

        return {
            "model": resolved_model,
            "messages": [
                {"role": "system", "content": instructions},
                {"role": "user", "content": user_input},
            ],
            "format": text_format.model_json_schema(),
            "stream": False,
            "keep_alive": self.settings.ollama_keep_alive,
            "think": self.settings.ollama_think,
            "options": options,
        }

    def _post_chat(self, payload: dict[str, object]) -> httpx.Response:
        base_url = self.settings.ollama_base_url.strip().rstrip("/")
        url = f"{base_url}/api/chat"
        timeout = self.settings.ollama_request_timeout_seconds
        if self._http_client is not None:
            return self._http_client.post(url, json=payload, timeout=timeout)
        with httpx.Client(timeout=timeout) as client:
            return client.post(url, json=payload)

    def parse_structured(
        self,
        *,
        instructions: str,
        user_input: str,
        text_format: type[TModel],
        model: str | None = None,
        max_output_tokens: int | None = None,
        temperature: float | None = None,
    ) -> StructuredGenerationResult[TModel]:
        """Execute a structured JSON call against local Ollama with full Pydantic validation."""
        base_url = self.settings.ollama_base_url.strip().rstrip("/")
        resolved_model = (model or self.settings.ollama_model).strip()
        if not base_url:
            raise AIConfigurationError("OLLAMA_BASE_URL is not configured.")
        if not resolved_model:
            raise AIConfigurationError("OLLAMA_MODEL is not configured.")

        payload = self._build_request_payload(
            resolved_model=resolved_model,
            instructions=instructions,
            user_input=user_input,
            text_format=text_format,
            max_output_tokens=max_output_tokens,
            temperature=temperature,
        )

        max_attempts = self.settings.ollama_max_retries + 1
        last_error: Exception | None = None
        response: httpx.Response | None = None
        semaphore = _get_inference_semaphore(self.settings.ollama_max_concurrency)

        with semaphore:
            for attempt in range(1, max_attempts + 1):
                try:
                    candidate = self._post_chat(payload)
                except _RETRYABLE_HTTPX_ERRORS as exc:
                    last_error = exc
                    logger.warning(
                        "Transient Ollama error on attempt %d/%d: %s",
                        attempt,
                        max_attempts,
                        type(exc).__name__,
                    )
                    if attempt < max_attempts:
                        delay = self.settings.ollama_retry_base_seconds * (2 ** (attempt - 1))
                        self._sleep(delay)
                    continue

                if candidate.status_code == 404:
                    raise OllamaModelUnavailableError(
                        f"Local model '{resolved_model}' is not available in Ollama. "
                        f"Run 'ollama pull {resolved_model}' or choose an installed model."
                    )

                if candidate.status_code in _RETRYABLE_STATUS_CODES:
                    last_error = UpstreamAIError(
                        f"Ollama returned HTTP {candidate.status_code}."
                    )
                    logger.warning(
                        "Transient Ollama HTTP %d on attempt %d/%d",
                        candidate.status_code,
                        attempt,
                        max_attempts,
                    )
                    if attempt < max_attempts:
                        delay = self.settings.ollama_retry_base_seconds * (2 ** (attempt - 1))
                        self._sleep(delay)
                    continue

                if candidate.status_code >= 400:
                    err_detail = _extract_error_message(candidate)
                    if "not found" in err_detail.lower():
                        raise OllamaModelUnavailableError(
                            f"Local model '{resolved_model}' is not available in Ollama."
                        )
                    raise UpstreamAIError(
                        f"Ollama request failed ({candidate.status_code}): {err_detail}"
                    )

                response = candidate
                break

        if response is None:
            if isinstance(last_error, httpx.ConnectError):
                raise OllamaUnavailableError(
                    f"Ollama server is not reachable at {base_url}. "
                    "Start Ollama locally and retry."
                ) from last_error
            err_name = type(last_error).__name__ if last_error else "UnknownError"
            raise UpstreamAIError(
                f"Local Ollama request failed after {max_attempts} attempts ({err_name})."
            ) from last_error

        try:
            data = response.json()
        except ValueError as exc:
            raise AIValidationError("Ollama response was not valid JSON.") from exc

        if not isinstance(data, dict):
            raise AIValidationError("Ollama response payload must be a JSON object.")

        if data.get("error"):
            err_text = str(data["error"])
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
        cleaned = _strip_json_fences(str(raw_content))

        if not cleaned:
            if done_reason == "length":
                raise AIIncompleteResponseError("length")
            raise AIValidationError("Ollama returned empty output instead of JSON.")

        try:
            parsed_json = json.loads(cleaned)
        except ValueError as exc:
            if done_reason == "length":
                raise AIIncompleteResponseError("length") from exc
            raise AIValidationError("Model output was not valid JSON.") from exc

        if isinstance(parsed_json, dict) and isinstance(parsed_json.get("refusal"), str):
            # Only treat as refusal if it looks like a refusal envelope rather than model content
            if "refusal" not in text_format.model_fields:
                raise AIRefusalError(parsed_json["refusal"])

        try:
            validated = text_format.model_validate(parsed_json)
        except ValidationError as exc:
            if done_reason == "length":
                raise AIIncompleteResponseError("length") from exc
            raise AIValidationError("Model output failed structured schema validation.") from exc

        input_tokens = int(data.get("prompt_eval_count") or 0)
        output_tokens = int(data.get("eval_count") or 0)
        total_tokens = input_tokens + output_tokens
        used_model = str(data.get("model") or resolved_model)

        metrics = AIUsageMetrics(
            model_id=used_model,
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            total_tokens=total_tokens,
            estimated_cost_usd=0.0,
        )
        response_id = str(data["created_at"]) if data.get("created_at") else None
        return StructuredGenerationResult(
            parsed=validated,
            usage=metrics,
            response_id=response_id,
        )


def _extract_error_message(response: httpx.Response) -> str:
    try:
        payload = response.json()
        if isinstance(payload, dict) and payload.get("error"):
            return str(payload["error"])
    except ValueError:
        pass
    return response.text[:200] or f"HTTP {response.status_code}"
