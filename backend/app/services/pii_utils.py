"""PII hashing and payload redaction helpers for safe database persistence."""

from __future__ import annotations

import hashlib
import re
from typing import Any

from app.core.logging import mask_pii_text

_REDACTED_FIELDS = frozenset({"phone", "customer_phone", "mobile", "name", "customer_name", "line1", "line2", "api_key", "tms_api_key"})


def hash_phone(phone: str | None, salt: str | None = None) -> str | None:
    """Return salted SHA-256 hash of normalized phone digits (never stores raw phone)."""
    if not phone:
        return None
    digits = re.sub(r"\D", "", phone)
    if not digits:
        return None
    if len(digits) > 10 and digits.startswith("91"):
        digits = digits[-10:]
    material = f"{salt or ''}:{digits}".encode("utf-8")
    return hashlib.sha256(material).hexdigest()


def redact_payload(value: Any) -> Any:
    """Recursively redact direct PII fields before storing raw JSON payloads."""
    if isinstance(value, str):
        return mask_pii_text(value)
    if isinstance(value, dict):
        result: dict[str, Any] = {}
        for k, v in value.items():
            if str(k).lower() in _REDACTED_FIELDS:
                result[str(k)] = "[REDACTED]"
            else:
                result[str(k)] = redact_payload(v)
        return result
    if isinstance(value, list):
        return [redact_payload(item) for item in value]
    return value
