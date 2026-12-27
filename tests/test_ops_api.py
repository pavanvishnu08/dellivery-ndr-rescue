"""Tests for Day 5 Operations Console APIs (`/api/ops/*`)."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select

from app.core.config import Settings
from app.database.session import get_db, get_engine
from app.main import create_app
from app.models import (
    AIUsageLog,
    Base,
    Conversation,
    CustomerOptOut,
    HumanTakeover,
    Message,
    NDREvent,
    Shipment,
    ShipmentAction,
)
from app.services.shipment_service import get_or_create_brand
from app.services.timeline_service import TimelineEventTypes, TimelineService

NOW = datetime(2026, 12, 25, 10, 0, tzinfo=timezone.utc)


def _seed_ops_db() -> dict[str, str]:
    db_gen = get_db()
    db = next(db_gen)
    try:
        b1 = get_or_create_brand(db, "boAt")
        b2 = get_or_create_brand(db, "Plum")

        # 1. Reattempt scheduled (NOT delivered yet!)
        s1 = Shipment(
            awb="DLV_OPS_1",
            brand_id=b1.id,
            payment_mode="COD",
            cod_amount_paise=89900,
            customer_phone_hash="hash_ops_1111",
            preferred_language="hinglish",
            address_city="Mumbai",
            address_pincode="400013",
            status="REATTEMPT_SCHEDULED",
            next_attempt_date="2026-12-26",
            next_attempt_slot="evening",
            created_at=NOW - timedelta(hours=3),
            updated_at=NOW - timedelta(hours=1),
        )
        db.add(s1)
        db.flush()
        n1 = NDREvent(
            shipment_id=s1.id,
            ndr_id="NDR_OPS_1",
            source="POLL",
            status="open",
            reason_code="CUSTOMER_NOT_REACHABLE",
            attempt_no=1,
            attempted_at=NOW - timedelta(hours=3),
            raw_payload={},
        )
        db.add(n1)
        db.flush()
        c1 = Conversation(
            shipment_id=s1.id,
            ndr_event_id=n1.id,
            channel="EVAL",
            detected_language="hinglish",
            state="resolved",
            last_intent="reschedule_delivery",
            last_confidence=0.95,
            resolution_outcome="reattempt",
            started_at=NOW - timedelta(hours=2),
            first_outbound_at=NOW - timedelta(hours=2),
            resolved_at=NOW - timedelta(hours=1, minutes=30),
            updated_at=NOW - timedelta(hours=1),
        )
        db.add(c1)
        db.flush()
        db.add(
            Message(
                conversation_id=c1.id,
                direction="INBOUND",
                sender_type="CUSTOMER",
                seq_no=1,
                text="Kal shaam bhej do",
                detected_intent="reschedule_delivery",
                detected_language="hinglish",
                confidence=0.95,
            )
        )
        db.add(
            ShipmentAction(
                shipment_id=s1.id,
                ndr_event_id=n1.id,
                action_type="reattempt",
                idempotency_key="ops:1:reattempt:k1",
                request_payload={"date": "2026-12-26", "slot": "evening"},
                status="succeeded",
                attempt_count=1,
                tms_response_code=200,
                created_at=NOW - timedelta(hours=1, minutes=30),
            )
        )
        db.add(
            AIUsageLog(
                conversation_id=c1.id,
                model_name="gemini-2.5-flash",
                prompt_tokens=100,
                completion_tokens=40,
                total_tokens=140,
                estimated_cost_inr=None,
                created_at=NOW - timedelta(hours=2),
            )
        )
        TimelineService(db).record(
            shipment_id=s1.id,
            awb=s1.awb,
            event_type=TimelineEventTypes.NDR_CREATED,
            actor="TMS",
            source="poll",
            dedupe_key="ops_tl_1",
            summary="NDR created",
            metadata={"phone": "9876543210"},
            occurred_at=NOW - timedelta(hours=3),
        )

        # 2. Active conversation awaiting response (eligible for takeover)
        s2 = Shipment(
            awb="DLV_OPS_2",
            brand_id=b2.id,
            payment_mode="COD",
            cod_amount_paise=49900,
            customer_phone_hash="hash_ops_2222",
            preferred_language="hi",
            address_city="Lucknow",
            address_pincode="226010",
            status="NDR",
            created_at=NOW - timedelta(hours=2),
            updated_at=NOW - timedelta(minutes=30),
        )
        db.add(s2)
        db.flush()
        n2 = NDREvent(
            shipment_id=s2.id,
            ndr_id="NDR_OPS_2",
            source="POLL",
            status="open",
            reason_code="ADDRESS_ISSUE",
            attempt_no=2,
            attempted_at=NOW - timedelta(hours=2),
            raw_payload={},
        )
        db.add(n2)
        db.flush()
        c2 = Conversation(
            shipment_id=s2.id,
            ndr_event_id=n2.id,
            channel="EVAL",
            detected_language="hi",
            state="awaiting_customer",
            started_at=NOW - timedelta(hours=1),
            first_outbound_at=NOW - timedelta(hours=1),
            updated_at=NOW - timedelta(minutes=30),
        )
        db.add(c2)

        # 3. Opted-out shipment
        s3 = Shipment(
            awb="DLV_OPS_3",
            brand_id=b2.id,
            payment_mode="COD",
            cod_amount_paise=39900,
            customer_phone_hash="hash_ops_3333",
            preferred_language="en",
            address_city="Pune",
            address_pincode="411021",
            status="NDR",
            opted_out=True,
            created_at=NOW - timedelta(hours=4),
            updated_at=NOW - timedelta(hours=3),
        )
        db.add(s3)
        db.flush()
        c3 = Conversation(
            shipment_id=s3.id,
            channel="EVAL",
            detected_language="en",
            state="opted_out",
            resolution_outcome="opt_out",
            started_at=NOW - timedelta(hours=4),
            updated_at=NOW - timedelta(hours=3),
        )
        db.add(c3)
        db.flush()
        db.add(
            CustomerOptOut(
                phone_hash="hash_ops_3333",
                source_conversation_id=c3.id,
                trigger_phrase="STOP",
                opted_out_at=NOW - timedelta(hours=3),
            )
        )
        db.commit()
        return {"c1": c1.id, "c2": c2.id, "c3": c3.id}
    finally:
        db_gen.close()


@pytest.mark.asyncio
async def test_ops_auth_fail_closed_and_basic_auth(tmp_path: Path) -> None:
    db_file = tmp_path / "ops_auth.db"
    # Fail closed when OPS_AUTH_ENABLED=true and credentials unset -> 503
    unconfigured_settings = Settings(
        app_env="test",
        database_url=f"sqlite:///{db_file.as_posix()}",
        ops_auth_enabled=True,
        ops_admin_username=None,
        ops_admin_password=None,
    )
    app_unconf = create_app(settings=unconfigured_settings)
    async with app_unconf.router.lifespan_context(app_unconf):
        Base.metadata.create_all(get_engine())
        async with AsyncClient(transport=ASGITransport(app=app_unconf), base_url="http://testserver") as ac:
            r = await ac.get("/api/ops/overview")
            assert r.status_code == 503
            assert r.json()["error_code"] == "OPS_AUTH_NOT_CONFIGURED"

    # Configured auth: missing/wrong -> 401, valid -> 200
    auth_settings = Settings(
        app_env="test",
        database_url=f"sqlite:///{db_file.as_posix()}",
        ops_auth_enabled=True,
        ops_admin_username="ops-eval",
        ops_admin_password="test-strong-password",
    )
    app_auth = create_app(settings=auth_settings)
    async with app_auth.router.lifespan_context(app_auth):
        async with AsyncClient(transport=ASGITransport(app=app_auth), base_url="http://testserver") as ac:
            assert (await ac.get("/api/ops/overview")).status_code == 401
            assert (
                await ac.get("/api/ops/overview", auth=("ops-eval", "wrong"))
            ).status_code == 401
            ok = await ac.get("/api/ops/overview", auth=("ops-eval", "test-strong-password"))
            assert ok.status_code == 200


@pytest.mark.asyncio
async def test_ops_endpoints_return_503_when_db_unconfigured() -> None:
    settings = Settings(app_env="test", database_url=None, ops_auth_enabled=False)
    app = create_app(settings=settings)
    async with app.router.lifespan_context(app):
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://testserver") as client:
            r1 = await client.get("/api/ops/overview")
            r2 = await client.get("/api/ops/shipments")
            assert r1.status_code == 503
            assert r2.status_code == 503
            assert r1.json()["error_code"] == "DATABASE_NOT_CONFIGURED"


@pytest.mark.asyncio
async def test_ops_overview_shipments_detail_takeover_and_resume(tmp_path: Path) -> None:
    db_file = tmp_path / "ops_api.db"
    settings = Settings(
        app_env="test",
        database_url=f"sqlite:///{db_file.as_posix()}",
        ops_auth_enabled=False,
    )
    app = create_app(settings=settings)
    transport = ASGITransport(app=app)

    async with app.router.lifespan_context(app):
        engine = get_engine()
        assert engine is not None
        Base.metadata.create_all(engine)

        async with AsyncClient(transport=transport, base_url="http://testserver") as ac:
            # Empty state first
            empty = await ac.get("/api/ops/overview")
            assert empty.status_code == 200
            assert empty.json()["total_open_ndrs"] == 0
            assert empty.json()["metrics"]["actual_reattempt_success_rate_pct"] is None

            ids = _seed_ops_db()

            # Populated overview separates scheduled reattempt from verified delivery
            ov = (await ac.get("/api/ops/overview")).json()
            assert ov["total_open_ndrs"] == 2
            assert ov["reattempts_scheduled"] == 1
            assert ov["verified_delivered_shipments"] == 0
            assert ov["opt_outs"] == 1
            assert ov["metrics"]["actual_reattempt_success_rate_pct"] == 0.0
            assert ov["metrics"]["ai_cost_per_conversation_inr"] is None  # Pricing not invented
            assert len(ov["metrics"]["definitions"]) >= 7

            # Filtering, search, sorting, pagination
            all_sh = (await ac.get("/api/ops/shipments?page=1&per_page=2")).json()
            assert all_sh["total"] == 3
            assert all_sh["total_pages"] == 2
            assert len(all_sh["items"]) == 2
            # Customer reference is masked
            assert all("9876543210" not in item["customer_masked"] for item in all_sh["items"])

            by_reason = (await ac.get("/api/ops/shipments?reason_code=ADDRESS_ISSUE")).json()
            assert [i["awb"] for i in by_reason["items"]] == ["DLV_OPS_2"]

            by_opt = (await ac.get("/api/ops/shipments?opted_out=true")).json()
            assert [i["awb"] for i in by_opt["items"]] == ["DLV_OPS_3"]

            by_search = (await ac.get("/api/ops/shipments?search=Mumbai")).json()
            assert [i["awb"] for i in by_search["items"]] == ["DLV_OPS_1"]

            # Detail view masks PII in timeline metadata
            det_resp = await ac.get("/api/ops/shipments/DLV_OPS_1")
            assert det_resp.status_code == 200
            det = det_resp.json()
            assert det["awb"] == "DLV_OPS_1"
            assert det["delivered_at"] is None
            assert det["timeline"][0]["metadata"]["phone"] == "[REDACTED]"

            # Unknown AWB -> 404
            assert (await ac.get("/api/ops/shipments/DOES_NOT_EXIST")).status_code == 404

            # Operator message before takeover -> 409
            pre_msg = await ac.post(
                f"/api/ops/conversations/{ids['c2']}/messages",
                json={"operator": "fatima", "text": "Hello"},
            )
            assert pre_msg.status_code == 409

            # Take over -> send operator message -> resume automation
            tk = await ac.post(
                f"/api/ops/conversations/{ids['c2']}/takeover",
                json={"assigned_operator": "fatima", "reason": "Manual check"},
            )
            assert tk.status_code == 200

            tk_filter = (await ac.get("/api/ops/shipments?human_takeover=true")).json()
            assert [i["awb"] for i in tk_filter["items"]] == ["DLV_OPS_2"]

            op_msg = await ac.post(
                f"/api/ops/conversations/{ids['c2']}/messages",
                json={"operator": "fatima", "text": "Hi, confirming landmark."},
            )
            assert op_msg.status_code == 200
            assert op_msg.json()["message"]["sender_type"] == "HUMAN_OPS"

            # Opted-out conversation blocks takeover & operator messaging
            opt_msg = await ac.post(
                f"/api/ops/conversations/{ids['c3']}/messages",
                json={"operator": "fatima", "text": "Please reply"},
            )
            assert opt_msg.status_code == 409
            opt_tk = await ac.post(
                f"/api/ops/conversations/{ids['c3']}/takeover",
                json={"assigned_operator": "fatima", "reason": "test"},
            )
            assert opt_tk.status_code == 409

            # Resume automation clears flag
            res = await ac.post(
                f"/api/ops/conversations/{ids['c2']}/resume",
                json={"released_by": "fatima"},
            )
            assert res.status_code == 200
            assert res.json()["human_takeover_active"] is False

        db_gen = get_db()
        db = next(db_gen)
        try:
            assert db.execute(select(HumanTakeover)).scalar_one().status == "released"
        finally:
            db_gen.close()
