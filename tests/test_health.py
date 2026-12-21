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
async def test_not_found_returns_standard_error(client: AsyncClient) -> None:
    response = await client.get("/does-not-exist")

    assert response.status_code == 404
    payload = response.json()
    assert payload["error_code"] == "HTTP_404"
    assert payload["request_id"]
