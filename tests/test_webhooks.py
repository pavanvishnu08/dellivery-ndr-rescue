"""Tests for POST /api/webhooks/tms (`ndr.created`)."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import func, select

from app.core.config import Settings
from app.database.session import get_db, get_engine
from app.main import create_app
from app.models import Base, NDREvent, Shipment, WebhookEvent


def _webhook_body(ndr_id: str = "NDR_WH_1", awb: str = "DLV_WH_1") -> dict[str, Any]:
    return {
        "event": "ndr.created",
        "data": {
            "ndr_id": ndr_id,
            "awb": awb,
            "brand": "Plum",
            "reason_code": "ADDRESS_ISSUE",
            "courier_remark": "Pincode mismatch",
            "attempt_no": 1,
            "attempted_at": "2026-12-22T11:30:00Z",
            "payment_mode": "COD",
            "cod_amount": 549,
            "customer": {"name": "Webhook Customer", "phone": "9988776655", "preferred_language": "en"},
            "address": {"line1": "22 Park Street", "city": "Pune", "pincode": "411021"},
            "items": [{"sku": "SKU99", "name": "Serum", "qty": 1}],
        },
    }


@pytest.mark.asyncio
async def test_webhook_ingests_deduplicates_and_rejects_invalid_event(tmp_path: Path) -> None:
    db_file = tmp_path / "webhook.db"
    settings = Settings(app_env="test", database_url=f"sqlite:///{db_file.as_posix()}")
    app = create_app(settings=settings)
    transport = ASGITransport(app=app)

    async with app.router.lifespan_context(app):
        engine = get_engine()
        assert engine is not None
        Base.metadata.create_all(engine)

        async with AsyncClient(transport=transport, base_url="http://testserver") as ac:
            r1 = await ac.post("/api/webhooks/tms", json=_webhook_body())
            assert r1.status_code == 202
            p1 = r1.json()
            assert p1["accepted"] is True
            assert p1["duplicate"] is False
            assert p1["ndr_id"] == "NDR_WH_1"

            # Duplicate delivery -> 200 OK with duplicate=True, zero duplicate rows
            r2 = await ac.post("/api/webhooks/tms", json=_webhook_body())
            assert r2.status_code == 200
            p2 = r2.json()
            assert p2["accepted"] is True
            assert p2["duplicate"] is True

            # Unsupported event type -> 422
            bad = _webhook_body()
            bad["event"] = "shipment.unknown"
            r3 = await ac.post("/api/webhooks/tms", json=bad)
            assert r3.status_code == 422

        db_gen = get_db()
        db = next(db_gen)
        try:
            assert db.scalar(select(func.count(Shipment.id))) == 1
            assert db.scalar(select(func.count(NDREvent.id))) == 1
            assert db.scalar(select(func.count(WebhookEvent.id))) == 1
            hook = db.execute(select(WebhookEvent)).scalar_one()
            assert hook.payload["data"]["customer"]["phone"] == "[REDACTED]"
            assert hook.payload["data"]["address"]["line1"] == "[REDACTED]"
        finally:
            db_gen.close()


@pytest.mark.asyncio
async def test_webhook_returns_503_when_database_not_configured(client: AsyncClient) -> None:
    response = await client.post("/api/webhooks/tms", json=_webhook_body())
    assert response.status_code == 503
    assert response.json()["error_code"] == "DATABASE_NOT_CONFIGURED"
