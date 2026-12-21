"""Tests for PII and secret masking in structured logs."""

import json
import logging

from app.core.logging import JsonLogFormatter, PIIMaskingFilter, mask_pii_data, mask_pii_text


def test_mask_pii_text_redacts_phones_emails_and_secrets() -> None:
    raw = (
        "Calling 9876543210 and +91 9123456789; email ops@example.com; "
        "Authorization: Bearer abc123.def456; {\"tms_api_key\": \"sk-live-secret\"}"
    )
    masked = mask_pii_text(raw)

    assert "9876543210" not in masked
    assert "9123456789" not in masked
    assert "ops@example.com" not in masked
    assert "abc123.def456" not in masked
    assert "sk-live-secret" not in masked
    assert "[PHONE_REDACTED]" in masked
    assert "[EMAIL_REDACTED]" in masked
    assert "[REDACTED]" in masked


def test_mask_pii_data_redacts_nested_sensitive_keys() -> None:
    payload = {
        "awb": "DLV12345",
        "customer": {"name": "A", "phone": "9876543210"},
        "address": "Flat 302, Sector 21",
        "nested": [{"tms_api_key": "secret-val", "ok": "hello"}],
    }
    masked = mask_pii_data(payload)

    assert masked["awb"] == "DLV12345"
    assert masked["customer"]["phone"] == "[REDACTED]"
    assert masked["address"] == "[REDACTED]"
    assert masked["nested"][0]["tms_api_key"] == "[REDACTED]"
    assert masked["nested"][0]["ok"] == "hello"


def test_logging_filter_and_json_formatter() -> None:
    record = logging.LogRecord(
        name="app.test",
        level=logging.INFO,
        pathname=__file__,
        lineno=1,
        msg="Customer %s reached with key tms_api_key=mysecret",
        args=("9988776655",),
        exc_info=None,
    )
    record.phone = "9988776655"
    record.address = "108 Civil Lines"

    PIIMaskingFilter().filter(record)
    output = JsonLogFormatter().format(record)
    parsed = json.loads(output)

    assert "9988776655" not in output
    assert "mysecret" not in output
    assert "108 Civil Lines" not in output
    assert parsed["phone"] == "[REDACTED]"
    assert parsed["address"] == "[REDACTED]"
