"""Structured JSON logging with mandatory PII and secret masking."""

from __future__ import annotations

import json
import logging
import re
import sys
from datetime import datetime, timezone
from typing import Any

# Sensitive key names scrubbed recursively from structured payloads
SENSITIVE_KEYS = frozenset(
    {
        "phone",
        "customer_phone",
        "customer_name",
        "mobile",
        "phone_number",
        "email",
        "address",
        "line1",
        "line2",
        "full_address",
        "street",
        "authorization",
        "api_key",
        "x-api-key",
        "x_api_key",
        "tms_api_key",
        "gemini_api_key",
        "password",
        "password_hash",
        "token",
        "secret",
    }
)

# Regex patterns for accidental PII/secrets inside free-text log messages
_PHONE_IN_RE = re.compile(r"(?<!\d)(?:\+?91[\s-]?)?[6-9]\d{9}(?!\d)")
_EMAIL_RE = re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")
_BEARER_RE = re.compile(r"(?i)\bBearer\s+[A-Za-z0-9\-._~+/]+=*")
_KV_SECRET_RE = re.compile(
    r"(?i)([\"']?(?:tms_api_key|gemini_api_key|api_key|x-api-key|password|token|secret)[\"']?\s*[:=]\s*[\"']?)([^\"',\s}]+)"
)

_STANDARD_RECORD_ATTRS = frozenset(
    {
        "args",
        "asctime",
        "created",
        "exc_info",
        "exc_text",
        "filename",
        "funcName",
        "levelname",
        "levelno",
        "lineno",
        "module",
        "msecs",
        "message",
        "msg",
        "name",
        "pathname",
        "process",
        "processName",
        "relativeCreated",
        "stack_info",
        "thread",
        "threadName",
        "taskName",
    }
)


def mask_pii_text(value: str) -> str:
    """Mask phone numbers, emails, bearer tokens, and secret assignments in text."""
    masked = _BEARER_RE.sub("Bearer [REDACTED]", value)
    masked = _KV_SECRET_RE.sub(r"\1[REDACTED]", masked)
    masked = _EMAIL_RE.sub("[EMAIL_REDACTED]", masked)
    masked = _PHONE_IN_RE.sub("[PHONE_REDACTED]", masked)
    return masked


def mask_pii_data(value: Any) -> Any:
    """Recursively mask PII and secrets in mappings, sequences, and strings."""
    if isinstance(value, str):
        return mask_pii_text(value)
    if isinstance(value, dict):
        return {
            str(k): ("[REDACTED]" if str(k).lower() in SENSITIVE_KEYS else mask_pii_data(v))
            for k, v in value.items()
        }
    if isinstance(value, (list, tuple)):
        return [mask_pii_data(item) for item in value]
    return value


class PIIMaskingFilter(logging.Filter):
    """Logging filter that scrubs PII and secrets before formatting."""

    def filter(self, record: logging.LogRecord) -> bool:
        try:
            rendered = record.getMessage()
            record.msg = mask_pii_text(rendered)
            record.args = ()
        except Exception:
            if isinstance(record.msg, str):
                record.msg = mask_pii_text(record.msg)
            record.args = ()

        for key in list(record.__dict__.keys()):
            if key in _STANDARD_RECORD_ATTRS:
                continue
            if key.lower() in SENSITIVE_KEYS:
                record.__dict__[key] = "[REDACTED]"
            else:
                record.__dict__[key] = mask_pii_data(record.__dict__[key])
        return True


class JsonLogFormatter(logging.Formatter):
    """Emit structured single-line JSON log records."""

    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, Any] = {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "message": mask_pii_text(record.getMessage()),
        }

        for key, value in record.__dict__.items():
            if key not in _STANDARD_RECORD_ATTRS and not key.startswith("_"):
                payload[key] = value

        if record.exc_info:
            payload["exception"] = mask_pii_text(self.formatException(record.exc_info))

        return json.dumps(payload, default=str, ensure_ascii=False)


def configure_logging(log_level: str = "INFO") -> None:
    """Configure root logger with structured JSON output and PII masking."""
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(JsonLogFormatter())
    handler.addFilter(PIIMaskingFilter())

    root_logger = logging.getLogger()
    root_logger.handlers.clear()
    root_logger.addHandler(handler)
    root_logger.setLevel(getattr(logging, log_level.upper(), logging.INFO))
