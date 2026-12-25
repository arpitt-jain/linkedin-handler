import json
import logging
import re
from datetime import UTC, datetime
from typing import Any

_SENSITIVE_KEY_PATTERN = re.compile(
    r"(password|secret|token|authorization|cookie|api_key|apikey|csrf)",
    re.IGNORECASE,
)
_BEARER_PATTERN = re.compile(r"(Bearer\s+)[A-Za-z0-9\-._~+/]+=*", re.IGNORECASE)
_JWT_PATTERN = re.compile(r"\beyJ[A-Za-z0-9_\-]+\.[A-Za-z0-9_\-]+\.[A-Za-z0-9_\-]+\b")
_API_KEY_PATTERN = re.compile(r"\bsk-(?:proj-)?[A-Za-z0-9_\-]{12,}\b")
_GITHUB_PAT_PATTERN = re.compile(r"\b(?:github_pat|ghp)_[A-Za-z0-9_]{12,}\b")
_SUPABASE_SECRET_PATTERN = re.compile(r"\bsb_secret_[A-Za-z0-9_\-]{12,}\b")


def redact_sensitive_text(value: str) -> str:
    """Redact tokens and bearer credentials from log strings."""
    redacted = _BEARER_PATTERN.sub(r"\1[REDACTED]", value)
    redacted = _JWT_PATTERN.sub("[REDACTED_JWT]", redacted)
    redacted = _API_KEY_PATTERN.sub("[REDACTED_API_KEY]", redacted)
    redacted = _GITHUB_PAT_PATTERN.sub("[REDACTED_GITHUB_TOKEN]", redacted)
    redacted = _SUPABASE_SECRET_PATTERN.sub("[REDACTED_SUPABASE_KEY]", redacted)
    return redacted


def sanitize_log_mapping(data: dict[str, Any]) -> dict[str, Any]:
    """Recursively mask sensitive fields in structured log payloads."""
    cleaned: dict[str, Any] = {}
    for key, val in data.items():
        if _SENSITIVE_KEY_PATTERN.search(key):
            cleaned[key] = "[REDACTED]"
        elif isinstance(val, dict):
            cleaned[key] = sanitize_log_mapping(val)
        elif isinstance(val, str):
            cleaned[key] = redact_sensitive_text(val)
        else:
            cleaned[key] = val
    return cleaned


class SecretRedactingFilter(logging.Filter):
    """Logging filter that strips secrets from log messages and extra fields."""

    def filter(self, record: logging.LogRecord) -> bool:
        if isinstance(record.msg, str):
            record.msg = redact_sensitive_text(record.msg)
        if isinstance(record.args, tuple):
            record.args = tuple(
                redact_sensitive_text(arg) if isinstance(arg, str) else arg for arg in record.args
            )
        elif isinstance(record.args, dict):
            record.args = sanitize_log_mapping(record.args)
        return True


class StructuredJsonFormatter(logging.Formatter):
    """Format application logs as single-line JSON with secret redaction."""

    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, Any] = {
            "timestamp": datetime.now(UTC).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "message": redact_sensitive_text(record.getMessage()),
        }
        extra = getattr(record, "structured_data", None)
        if isinstance(extra, dict):
            payload["data"] = sanitize_log_mapping(extra)
        if record.exc_info:
            payload["exception"] = redact_sensitive_text(self.formatException(record.exc_info))
        return json.dumps(payload, default=str)


def configure_logging(level: str = "INFO") -> logging.Logger:
    """Configure root application logger with structured JSON formatting."""
    logger = logging.getLogger("linkedin_pilot")
    logger.setLevel(getattr(logging, level.upper(), logging.INFO))
    logger.propagate = False

    if not logger.handlers:
        handler = logging.StreamHandler()
        handler.setFormatter(StructuredJsonFormatter())
        handler.addFilter(SecretRedactingFilter())
        logger.addHandler(handler)

    return logger


def get_logger(name: str) -> logging.Logger:
    configure_logging()
    return logging.getLogger(f"linkedin_pilot.{name}")
