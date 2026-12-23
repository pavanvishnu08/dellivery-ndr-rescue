"""PII redaction and output sanitization before/after Gemini calls."""

from __future__ import annotations

import re

from app.core.logging import mask_pii_text


def redact_for_llm(
    text: str,
    *,
    known_phone: str | None = None,
    known_name: str | None = None,
    known_address_line1: str | None = None,
) -> str:
    """Strip phone numbers, emails, secrets, and known customer identifiers before LLM calls.

    NOTE: Customer-typed corrected address details in an ADDRESS_ISSUE turn may contain
    flat/house numbers intentionally needed for extraction; stored full addresses and
    phone numbers are always stripped.
    """
    cleaned = mask_pii_text(text)

    if known_phone:
        digits = re.sub(r"\D", "", known_phone)
        if len(digits) >= 10:
            last10 = digits[-10:]
            cleaned = cleaned.replace(known_phone, "[PHONE_REDACTED]")
            cleaned = cleaned.replace(last10, "[PHONE_REDACTED]")

    if known_name and len(known_name.strip()) >= 3:
        cleaned = re.sub(
            re.escape(known_name.strip()), "[CUSTOMER_NAME]", cleaned, flags=re.IGNORECASE
        )

    if known_address_line1 and len(known_address_line1.strip()) >= 5:
        cleaned = re.sub(
            re.escape(known_address_line1.strip()),
            "[STORED_ADDRESS]",
            cleaned,
            flags=re.IGNORECASE,
        )

    return cleaned.strip()
