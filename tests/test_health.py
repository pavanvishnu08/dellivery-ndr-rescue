"""Tests for GET /health, CORS, and database readiness reporting."""

from pathlib import Path

import pytest
from httpx import ASGITransport, AsyncClient

from app.core.config import Settings
from app.main import create_app


@pytest.mark.asyncio
async def test_health_without_database(client: AsyncClient) -> None:
    response = await client.get("/health", headers={"Origin": "http://localhost:5173"})

    assert response.status_code == 200
    payload = response.json()
    assert payload["status"] == "ok"
    assert payload["service"] == "Dellivery NDR Rescue"
    assert payload["environment"] == "test"
    assert payload["version"] == "0.1.0"
    assert payload["database"] == "not_configured"
    assert "timestamp" in payload
    assert response.headers["x-request-id"]
    assert response.headers["access-control-allow-origin"] == "http://localhost:5173"


@pytest.mark.asyncio
async def test_health_with_connected_sqlite(tmp_path: Path) -> None:
    db_file = tmp_path / "health_check.db"
    settings = Settings(
        app_env="test",
        database_url=f"sqlite:///{db_file.as_posix()}",
    )
    app = create_app(settings=settings)
    transport = ASGITransport(app=app)

    async with app.router.lifespan_context(app):
        async with AsyncClient(transport=transport, base_url="http://testserver") as ac:
            response = await ac.get("/health")

    assert response.status_code == 200
    payload = response.json()
    assert payload["status"] == "ok"
    assert payload["database"] == "connected"


@pytest.mark.asyncio
async def test_health_reports_dynamic_ai_provider_state(tmp_path: Path) -> None:
    db_file = tmp_path / "ai_state.db"

    # 1. No Gemini key -> honest deterministic_fallback + fallback_reason
    s_no_key = Settings(
        app_env="test",
        database_url=f"sqlite:///{db_file.as_posix()}",
        eval_agent_mode="auto",
        gemini_api_key=None,
    )
    app1 = create_app(settings=s_no_key)
    async with app1.router.lifespan_context(app1):
        async with AsyncClient(transport=ASGITransport(app=app1), base_url="http://testserver") as ac:
            p1 = (await ac.get("/health")).json()
    assert p1["ai_mode"] == "deterministic_fallback"
    assert p1["ai_provider"] == "local_deterministic"
    assert p1["gemini_configured"] is False
    assert p1["fallback_reason"] == "missing_gemini_api_key"

    # 2. Gemini key present + auto -> reports active gemini and configured model
    s_gemini = Settings(
        app_env="test",
        database_url=f"sqlite:///{db_file.as_posix()}",
        eval_agent_mode="auto",
        gemini_api_key="synthetic-test-key-never-real",
    )
    app2 = create_app(settings=s_gemini)
    async with app2.router.lifespan_context(app2):
        async with AsyncClient(transport=ASGITransport(app=app2), base_url="http://testserver") as ac:
            p2 = (await ac.get("/health")).json()
    assert p2["ai_mode"] == "gemini"
    assert p2["ai_provider"] == "gemini"
    assert p2["ai_model"] == "gemini-3.5-flash-lite"
    assert p2["gemini_configured"] is True
    assert p2["fallback_reason"] is None

    # 3. Gemini key present + offline-baseline -> honest deterministic_fallback
    s_offline = Settings(
        app_env="test",
        database_url=f"sqlite:///{db_file.as_posix()}",
        eval_agent_mode="offline-baseline",
        gemini_api_key="synthetic-test-key-never-real",
    )
    app3 = create_app(settings=s_offline)
    async with app3.router.lifespan_context(app3):
        async with AsyncClient(transport=ASGITransport(app=app3), base_url="http://testserver") as ac:
            p3 = (await ac.get("/health")).json()
    assert p3["ai_mode"] == "deterministic_fallback"
    assert p3["fallback_reason"] == "eval_agent_mode_offline"


@pytest.mark.asyncio
async def test_not_found_returns_standard_error(client: AsyncClient) -> None:
    response = await client.get("/does-not-exist")

    assert response.status_code == 404
    payload = response.json()
    assert payload["error_code"] == "HTTP_404"
    assert payload["request_id"]
