"""Bootstrap access to reusable modules from the existing linkedin_pilot backend."""

from __future__ import annotations

import importlib
import os
import sys
from pathlib import Path
from typing import TYPE_CHECKING, Any


def ensure_pilot_backend_on_path() -> Path | None:
    """Add the existing linkedin_pilot/backend (or packaged pilot_shared) root to sys.path."""
    candidates: list[Path] = []
    env_root = os.environ.get("LINKEDIN_PILOT_BACKEND_DIR", "").strip()
    if env_root:
        candidates.append(Path(env_root))

    here = Path(__file__).resolve()
    meipass = getattr(sys, "_MEIPASS", None)
    if meipass:
        candidates.append(Path(meipass) / "pilot_shared")

    if getattr(sys, "frozen", False):
        # Packaged layout: resources/backend/pilot_shared
        candidates.append(here.parents[1] / "pilot_shared")
        candidates.append(here.parents[1] / "_internal" / "pilot_shared")
        candidates.append(here.parents[3] / "backend")
    else:
        # Development layout: prefer live linkedin_pilot/backend, fall back to staged pilot_shared
        candidates.append(here.parents[3] / "backend")
        candidates.append(here.parents[1] / "pilot_shared")
        candidates.append(here.parents[1] / "_internal" / "pilot_shared")

    for candidate in candidates:
        if (candidate / "app" / "ai" / "client.py").is_file():
            resolved = str(candidate)
            if resolved not in sys.path:
                sys.path.insert(0, resolved)
            return candidate
    return None


PILOT_BACKEND_ROOT = ensure_pilot_backend_on_path()
if PILOT_BACKEND_ROOT is None:
    raise RuntimeError(
        "Could not locate reusable linkedin_pilot backend modules (app/ai/client.py). "
        "Set LINKEDIN_PILOT_BACKEND_DIR or run from inside linkedin_pilot/linkedin-handler."
    )


def _import_attr(module_name: str, attr_name: str) -> Any:
    """Load an attribute dynamically from the resolved linkedin_pilot backend package."""
    module = importlib.import_module(module_name)
    return getattr(module, attr_name)


EngagementAssistantAgent: Any = _import_attr("app.agents.engagement_assistant", "EngagementAssistantAgent")
LinkedInPostWriterAgent: Any = _import_attr("app.agents.linkedin_post_writer", "LinkedInPostWriterAgent")
ProjectIntelligenceAgent: Any = _import_attr("app.agents.project_intelligence", "ProjectIntelligenceAgent")

EngagementInput: Any = _import_attr("app.agents.schemas", "EngagementInput")
EngagementOutput: Any = _import_attr("app.agents.schemas", "EngagementOutput")
PostWriterInput: Any = _import_attr("app.agents.schemas", "PostWriterInput")
PostWriterOutput: Any = _import_attr("app.agents.schemas", "PostWriterOutput")
ProjectIntelligenceInput: Any = _import_attr("app.agents.schemas", "ProjectIntelligenceInput")
ProjectIntelligenceOutput: Any = _import_attr("app.agents.schemas", "ProjectIntelligenceOutput")

AIIncompleteResponseError: Any = _import_attr("app.ai.client", "AIIncompleteResponseError")
AIUsageMetrics: Any = _import_attr("app.ai.client", "AIUsageMetrics")
AIValidationError: Any = _import_attr("app.ai.client", "AIValidationError")
OllamaClient: Any = _import_attr("app.ai.client", "OllamaClient")
OllamaModelUnavailableError: Any = _import_attr("app.ai.client", "OllamaModelUnavailableError")
OllamaUnavailableError: Any = _import_attr("app.ai.client", "OllamaUnavailableError")
StructuredGenerationResult: Any = _import_attr("app.ai.client", "StructuredGenerationResult")
get_ollama_availability: Any = _import_attr("app.ai.client", "get_ollama_availability")

fetch_authorized_github_project: Any = _import_attr("app.ai.untrusted", "fetch_authorized_github_project")
parse_github_repo_slug: Any = _import_attr("app.ai.untrusted", "parse_github_repo_slug")
sanitize_untrusted_text: Any = _import_attr("app.ai.untrusted", "sanitize_untrusted_text")
validate_safe_public_url: Any = _import_attr("app.ai.untrusted", "validate_safe_public_url")

if TYPE_CHECKING:
    type PilotSettings = Any
else:
    PilotSettings: Any = _import_attr("app.core.config", "Settings")

AppError: Any = _import_attr("app.core.exceptions", "AppError")
AuthorizationError: Any = _import_attr("app.core.exceptions", "AuthorizationError")
ConflictError: Any = _import_attr("app.core.exceptions", "ConflictError")
DomainValidationError: Any = _import_attr("app.core.exceptions", "DomainValidationError")
NotFoundError: Any = _import_attr("app.core.exceptions", "NotFoundError")
ServiceUnavailableError: Any = _import_attr("app.core.exceptions", "ServiceUnavailableError")
UpstreamAIError: Any = _import_attr("app.core.exceptions", "UpstreamAIError")
register_exception_handlers: Any = _import_attr("app.core.exceptions", "register_exception_handlers")

configure_logging: Any = _import_attr("app.core.logging", "configure_logging")
get_logger: Any = _import_attr("app.core.logging", "get_logger")
redact_sensitive_text: Any = _import_attr("app.core.logging", "redact_sensitive_text")
sanitize_log_mapping: Any = _import_attr("app.core.logging", "sanitize_log_mapping")

LinkedInActionResult: Any = _import_attr("app.linkedin.client", "LinkedInActionResult")
LinkedInAPIClient: Any = _import_attr("app.linkedin.client", "LinkedInAPIClient")
LinkedInAPIError: Any = _import_attr("app.linkedin.client", "LinkedInAPIError")
LinkedInTokenResult: Any = _import_attr("app.linkedin.client", "LinkedInTokenResult")
LinkedInUserInfo: Any = _import_attr("app.linkedin.client", "LinkedInUserInfo")
extract_post_urn_from_url_or_urn: Any = _import_attr("app.linkedin.client", "extract_post_urn_from_url_or_urn")
parse_scope_string: Any = _import_attr("app.linkedin.client", "parse_scope_string")

TokenCipher: Any = _import_attr("app.linkedin.crypto", "TokenCipher")
hash_oauth_state: Any = _import_attr("app.linkedin.crypto", "hash_oauth_state")

__all__ = [
    "AIIncompleteResponseError",
    "AIUsageMetrics",
    "AIValidationError",
    "AppError",
    "AuthorizationError",
    "ConflictError",
    "DomainValidationError",
    "EngagementAssistantAgent",
    "EngagementInput",
    "EngagementOutput",
    "LinkedInAPIClient",
    "LinkedInAPIError",
    "LinkedInActionResult",
    "LinkedInPostWriterAgent",
    "LinkedInTokenResult",
    "LinkedInUserInfo",
    "NotFoundError",
    "OllamaClient",
    "OllamaModelUnavailableError",
    "OllamaUnavailableError",
    "PILOT_BACKEND_ROOT",
    "PilotSettings",
    "PostWriterInput",
    "PostWriterOutput",
    "ProjectIntelligenceAgent",
    "ProjectIntelligenceInput",
    "ProjectIntelligenceOutput",
    "ServiceUnavailableError",
    "StructuredGenerationResult",
    "TokenCipher",
    "UpstreamAIError",
    "configure_logging",
    "extract_post_urn_from_url_or_urn",
    "fetch_authorized_github_project",
    "get_logger",
    "get_ollama_availability",
    "hash_oauth_state",
    "parse_github_repo_slug",
    "parse_scope_string",
    "redact_sensitive_text",
    "register_exception_handlers",
    "sanitize_log_mapping",
    "sanitize_untrusted_text",
    "validate_safe_public_url",
]
