"""End-to-end tests for public customer-facing web chat (`/api/chat/*`)."""

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select

from app.core.config import Settings
from app.database.session import get_db, get_engine
from app.main import create_app
from app.models import Base, Reminder
from app.services.reminder_service import ReminderService
from app.services.tms_action_service import IST
from tests.test_eval_endpoints import StatefulMockTMS


def _next_valid_date() -> str:
    d = datetime.now(IST).date() + timedelta(days=1)
    if d.weekday() == 6:
        d += timedelta(days=1)
    return d.isoformat()


def _make_chat_app(tmp_path: Path, mock_tms: StatefulMockTMS):
    db_file = tmp_path / "chat_e2e.db"
    settings = Settings(
        app_env="test",
        database_url=f"sqlite:///{db_file.as_posix()}",
        enable_eval_endpoints=True,
        eval_agent_mode="offline-baseline",
        tms_api_key="CHAT_BACKEND_KEY",
        tms_max_retries=0,
        ops_auth_enabled=True,
        ops_admin_username="ops-eval",
        ops_admin_password="ops-password-123",
    )
    app = create_app(settings=settings)
    app.state.chat_tms_transport_override = mock_tms.transport()
    app.state.eval_tms_transport_override = mock_tms.transport()
    return app


@pytest.mark.asyncio
async def test_customer_chat_full_journey_ops_visibility_and_no_secret_leak(tmp_path: Path) -> None:
    mock_tms = StatefulMockTMS("CHAT_BACKEND_KEY")
    mock_tms.seed("AWB_CHAT_1", "CUSTOMER_NOT_REACHABLE")
    app = _make_chat_app(tmp_path, mock_tms)

    async with app.router.lifespan_context(app):
        Base.metadata.create_all(get_engine())
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://testserver") as ac:
            # 1. Start public customer chat (no Ops auth required)
            r_start = await ac.post("/api/chat/sessions", json={"awb": "AWB_CHAT_1"})
            assert r_start.status_code == 200
            s0 = r_start.json()
            cid = s0["conversation_id"]
            assert len(s0["messages"]) == 1
            assert "CHAT_BACKEND_KEY" not in json.dumps(s0)
            assert "9000000001" not in json.dumps(s0)

            # Reloading returns the same session (no duplicate conversation)
            r_again = await ac.post("/api/chat/sessions", json={"awb": "AWB_CHAT_1"})
            assert r_again.json()["conversation_id"] == cid

            # 2. Reply with valid date + slot -> read-back confirmation (not written yet!)
            d = _next_valid_date()
            r1 = await ac.post(
                f"/api/chat/sessions/{cid}/messages",
                json={"text": f"{d} shaam bhej do bhaiya"},
            )
            assert r1.status_code == 200
            assert r1.json()["state"] == "awaiting_confirmation"
            assert mock_tms.shipments["AWB_CHAT_1"]["status"] == "NDR"

            # 3. Confirm -> TMS reattempt executed -> evidence-backed reply!
            r2 = await ac.post(
                f"/api/chat/sessions/{cid}/messages",
                json={"text": "Haan sahi hai"},
            )
            assert r2.status_code == 200
            final_body = r2.json()
            assert final_body["state"] == "resolved"
            assert mock_tms.shipments["AWB_CHAT_1"]["status"] == "REATTEMPT_SCHEDULED"
            assert "deliver nahi hua" in final_body["messages"][-1]["text"].lower()

            # 4. Appears in authenticated Ops Console
            ops_list = await ac.get("/api/ops/shipments", auth=("ops-eval", "ops-password-123"))
            assert ops_list.status_code == 200
            assert any(i["awb"] == "AWB_CHAT_1" for i in ops_list.json()["items"])

            ops_det = await ac.get("/api/ops/shipments/AWB_CHAT_1", auth=("ops-eval", "ops-password-123"))
            assert ops_det.status_code == 200
            assert len(ops_det.json()["messages"]) == 5
            assert len(ops_det.json()["actions"]) == 1

            # 5. Customer chat cannot access an EVAL conversation
            eval_start = await ac.post(
                "/api/eval/conversations",
                json={"awb": "AWB_CHAT_1", "tms_api_key": "CHAT_BACKEND_KEY"},
            )
            eval_cid = eval_start.json()["conversation_id"]
            assert (await ac.get(f"/api/chat/sessions/{eval_cid}")).status_code == 404


@pytest.mark.asyncio
async def test_customer_chat_takeover_reminder_and_opt_out(tmp_path: Path) -> None:
    mock_tms = StatefulMockTMS("CHAT_BACKEND_KEY")
    mock_tms.seed("AWB_CHAT_TK", "CUSTOMER_NOT_REACHABLE")
    mock_tms.seed("AWB_CHAT_STOP", "ADDRESS_ISSUE")
    app = _make_chat_app(tmp_path, mock_tms)

    async with app.router.lifespan_context(app):
        Base.metadata.create_all(get_engine())
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://testserver") as ac:
            # --- Reminder + Human Takeover ---
            tk_start = (await ac.post("/api/chat/sessions", json={"awb": "AWB_CHAT_TK"})).json()
            cid_tk = tk_start["conversation_id"]

            # Dispatch due reminder (fast-forward past 30 min) -> appears in customer chat!
            db = next(get_db())
            try:
                sent = ReminderService(db).dispatch_due_reminders(
                    now_utc=datetime.now(timezone.utc) + timedelta(minutes=45)
                )
                assert len(sent) == 1
            finally:
                db.close()

            polled = (await ac.get(f"/api/chat/sessions/{cid_tk}")).json()
            assert len(polled["messages"]) == 2
            assert "reminder" in polled["messages"][-1]["text"].lower()

            # Operator takes over
            tk = await ac.post(
                f"/api/ops/conversations/{cid_tk}/takeover",
                auth=("ops-eval", "ops-password-123"),
                json={"assigned_operator": "fatima", "reason": "VIP check"},
            )
            assert tk.status_code == 200

            # Customer replies during takeover -> persisted for operator, NO AI reply
            c_rep = (
                await ac.post(f"/api/chat/sessions/{cid_tk}/messages", json={"text": "Need help please"})
            ).json()
            assert c_rep["human_takeover_active"] is True
            assert c_rep["messages"][-1]["sender_type"] == "CUSTOMER"

            # Operator sends manual reply -> customer sees it via polling
            op_rep = await ac.post(
                f"/api/ops/conversations/{cid_tk}/messages",
                auth=("ops-eval", "ops-password-123"),
                json={"operator": "fatima", "text": "Hi, I am arranging your slot now."},
            )
            assert op_rep.status_code == 200
            polled2 = (await ac.get(f"/api/chat/sessions/{cid_tk}")).json()
            assert polled2["messages"][-1]["sender_type"] == "HUMAN_OPS"

            # --- STOP opt-out ---
            st_start = (await ac.post("/api/chat/sessions", json={"awb": "AWB_CHAT_STOP"})).json()
            cid_stop = st_start["conversation_id"]
            stopped = (
                await ac.post(f"/api/chat/sessions/{cid_stop}/messages", json={"text": "STOP"})
            ).json()
            assert stopped["opted_out"] is True
            assert mock_tms.shipments["AWB_CHAT_STOP"]["opted_out"] is True

            db = next(get_db())
            try:
                rem = db.execute(
                    select(Reminder).where(Reminder.conversation_id == cid_stop)
                ).scalar_one()
                assert rem.status in ("cancelled_optout", "cancelled_replied")
            finally:
                db.close()

            # Follow-up message adds zero new replies
            count_before = len(stopped["messages"])
            after = (
                await ac.post(f"/api/chat/sessions/{cid_stop}/messages", json={"text": "hello?"})
            ).json()
            assert len(after["messages"]) == count_before
