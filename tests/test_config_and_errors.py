"""Tests for configuration validation and domain error handling."""

import pytest
from httpx import ASGITransport, AsyncClient
from pydantic import ValidationError

from app.core.config import Settings
from app.core.exceptions import AppError
from app.main import create_app


def test_settings_blank_database_and_cors_list() -> None:
    settings = Settings(
        database_url="   ",
        cors_origins="http://localhost:5173, https://app.example.com ",
        tms_api_key="super-secret-tms-key",
    )
    assert settings.database_url is None
    assert settings.cors_origin_list == ["http://localhost:5173", "https://app.example.com"]
    assert "super-secret-tms-key" not in repr(settings)


def test_settings_enforces_tms_rate_limit_cap() -> None:
    with pytest.raises(ValidationError):
        Settings(tms_rate_limit_per_min=31)


@pytest.mark.asyncio
async def test_app_error_masks_pii_in_response() -> None:
    settings = Settings(app_env="test", database_url=None)
    app = create_app(settings=settings)

    @app.get("/_test-error")
    async def _raise_error() -> None:
        raise AppError(code="TEST_FAIL", message="Failed contacting 9876543210", status_code=400)

    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://testserver") as ac:
        response = await ac.get("/_test-error")

    assert response.status_code == 400
    payload = response.json()
    assert payload["error_code"] == "TEST_FAIL"
    assert "9876543210" not in payload["message"]
    assert "[PHONE_REDACTED]" in payload["message"]
