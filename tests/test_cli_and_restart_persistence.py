"""Tests for restart-safe encrypted eval sessions and repeatable NDR sync CLI."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import httpx
import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import create_engine, func, select
from sqlalchemy.orm import sessionmaker

from app.core.config import Settings
from app.database.session import get_db, get_engine
from app.integrations.tms_client import DelliveryTMSClient
from app.main import create_app
from app.models import Base, EvalSessionRecord, NDREvent, Shipment, ShipmentTimeline
from app.services.ndr_service import NDRService
from app.services.tms_action_service import IST
from tests.test_eval_endpoints import StatefulMockTMS


def _next_valid_date() -> str:
    d = datetime.now(IST).date() + timedelta(days=1)
    if d.weekday() == 6:
        d += timedelta(days=1)
    return d.isoformat()


@pytest.mark.asyncio
async def test_eval_session_survives_full_app_restart_and_encrypts_key(tmp_path: Path) -> None:
    db_file = tmp_path / "restart.db"
    secret = "super-secret-eval-fernet-seed-123456"
    mock_tms = StatefulMockTMS("RESTART_SURVIVAL_KEY_XYZ")
    mock_tms.seed("AWB_RESTART", "FUTURE_DELIVERY_REQUESTED")

    def make_app() -> Any:
        settings = Settings(
            app_env="test",
            database_url=f"sqlite:///{db_file.as_posix()}",
            enable_eval_endpoints=True,
            eval_agent_mode="offline-baseline",
            eval_session_secret=secret,
            tms_api_key="WRONG_GLOBAL_KEY",
            tms_max_retries=0,
        )
        app = create_app(settings=settings)
        app.state.eval_tms_transport_override = mock_tms.transport()
        return app

    # Process 1: create conversation
    app1 = make_app()
    async with app1.router.lifespan_context(app1):
        Base.metadata.create_all(get_engine())
        async with AsyncClient(transport=ASGITransport(app=app1), base_url="http://testserver") as ac1:
            r_start = await ac1.post(
                "/api/eval/conversations",
                json={"awb": "AWB_RESTART", "tms_api_key": "RESTART_SURVIVAL_KEY_XYZ"},
            )
            assert r_start.status_code == 200
            cid = r_start.json()["conversation_id"]

        # Verify key & PII are encrypted at rest — never plaintext in DB
        db = next(get_db())
        try:
            row = db.execute(select(EvalSessionRecord).where(EvalSessionRecord.conversation_id == cid)).scalar_one()
            assert "RESTART_SURVIVAL_KEY_XYZ" not in row.tms_api_key_enc
            assert row.known_phone_enc is not None
            assert "9000000001" not in row.known_phone_enc
        finally:
            db.close()

    # Process 2 (simulated restart — brand new FastAPI app instance on same DB!)
    app2 = make_app()
    async with app2.router.lifespan_context(app2):
        async with AsyncClient(transport=ASGITransport(app=app2), base_url="http://testserver") as ac2:
            d = _next_valid_date()
            t1 = await ac2.post(f"/api/eval/conversations/{cid}/messages", json={"text": f"Deliver {d} morning"})
            assert t1.status_code == 200
            t2 = await ac2.post(f"/api/eval/conversations/{cid}/messages", json={"text": "Yes, correct"})
            assert t2.status_code == 200
            assert mock_tms.shipments["AWB_RESTART"]["status"] == "REATTEMPT_SCHEDULED"

    assert all(h == "Bearer RESTART_SURVIVAL_KEY_XYZ" for h in mock_tms.seen_auth_headers)


@pytest.mark.asyncio
async def test_ndr_sync_is_repeatable_with_zero_duplicates(tmp_path: Path) -> None:
    db_file = tmp_path / "sync_cli.db"
    engine = create_engine(f"sqlite:///{db_file.as_posix()}", future=True)
    Base.metadata.create_all(engine)
    db = sessionmaker(bind=engine, expire_on_commit=False)()

    payload = {
        "data": [
            {
                "ndr_id": "NDR_CLI_1",
                "awb": "AWB_CLI_1",
                "brand": "boAt",
                "reason_code": "CUSTOMER_NOT_REACHABLE",
                "courier_remark": "No answer",
                "attempt_no": 1,
                "attempted_at": "2026-12-27T05:00:00Z",
                "payment_mode": "COD",
                "cod_amount": 599,
                "customer": {"name": "CLI User", "phone": "9000000099", "preferred_language": None},
                "address": {"line1": "1 Test Lane", "city": "Bengaluru", "pincode": "560038"},
                "items": [{"sku": "SKU1", "name": "Buds", "qty": 1}],
            }
        ],
        "page": 1,
        "per_page": 50,
        "total": 1,
        "next_page": None,
    }

    def handler(_: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json=payload)

    async with DelliveryTMSClient(
        base_url="https://tms.test", api_key="k", transport=httpx.MockTransport(handler)
    ) as client:
        svc = NDRService(db, client, pii_hash_salt="salt")
        s1 = await svc.sync_ndr_feed(status="open", per_page=50, max_pages=1)
        s2 = await svc.sync_ndr_feed(status="open", per_page=50, max_pages=1)

    assert s1.events_inserted == 1 and s1.duplicates_skipped == 0
    assert s2.events_inserted == 0 and s2.duplicates_skipped == 1
    assert db.scalar(select(func.count(Shipment.id))) == 1
    assert db.scalar(select(func.count(NDREvent.id))) == 1
    assert db.scalar(select(func.count(ShipmentTimeline.id))) == 1
    db.close()
    engine.dispose()
