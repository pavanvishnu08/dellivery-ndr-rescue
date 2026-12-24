"""Comprehensive Day 4 tests: write-back orchestration, validation, timeline, reminders, takeover, opt-out."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import httpx
import pytest
from sqlalchemy import create_engine, func, select
from sqlalchemy.orm import Session, sessionmaker

from app.integrations.tms_client import DelliveryTMSClient
from app.models import (
    Base,
    Conversation,
    CustomerOptOut,
    HumanTakeover,
    NDREvent,
    Reminder,
    Shipment,
    ShipmentAction,
    ShipmentTimeline,
)
from app.schemas.conversation import ProposedAction
from app.services.action_orchestrator import (
    ActionOrchestrator,
    ActionValidationError,
    DuplicateActionError,
)
from app.services.conversation_service import ConversationService
from app.services.reminder_service import ReminderService
from app.services.shipment_service import get_or_create_brand
from app.services.takeover_service import TakeoverError, TakeoverService
from app.services.timeline_service import TimelineEventTypes, TimelineService

TUESDAY_UTC = datetime(2026, 12, 22, 6, 0, tzinfo=timezone.utc)
FRIDAY_UTC = datetime(2026, 12, 25, 6, 0, tzinfo=timezone.utc)


def _setup_env(
    tmp_path: Path,
    *,
    awb: str = "DLV_DAY4_1",
    status: str = "NDR",
    ndr_status: str = "open",
    phone_hash: str = "phash_day4",
) -> tuple[Session, Shipment, NDREvent, Conversation]:
    tmp_path.mkdir(parents=True, exist_ok=True)
    db_file = tmp_path / "day4.db"
    engine = create_engine(f"sqlite:///{db_file.as_posix()}", future=True)
    Base.metadata.create_all(engine)
    db = sessionmaker(bind=engine, expire_on_commit=False)()
    brand = get_or_create_brand(db, "boAt")
    shipment = Shipment(
        awb=awb,
        brand_id=brand.id,
        payment_mode="COD",
        cod_amount_paise=64900,
        customer_phone_hash=phone_hash,
        preferred_language="en",
        address_city="Bengaluru",
        address_pincode="560038",
        status=status,
    )
    db.add(shipment)
    db.flush()
    ndr = NDREvent(
        shipment_id=shipment.id,
        ndr_id=f"NDR_{awb}",
        source="POLL",
        status=ndr_status,
        reason_code="CUSTOMER_NOT_REACHABLE",
        attempt_no=1,
        attempted_at=TUESDAY_UTC,
        raw_payload={},
    )
    db.add(ndr)
    db.flush()
    conv = Conversation(
        shipment_id=shipment.id,
        ndr_event_id=ndr.id,
        channel="EVAL",
        detected_language="en",
        state="awaiting_confirmation",
    )
    db.add(conv)
    db.commit()
    return db, shipment, ndr, conv


def _write_resp(awb: str, **overrides: Any) -> dict[str, Any]:
    body: dict[str, Any] = {
        "awb": awb,
        "status": "REATTEMPT_SCHEDULED",
        "next_attempt": {"date": "2026-12-23", "slot": "evening"},
        "address": {"line1": "12 MG Road", "city": "Bengaluru", "pincode": "560038"},
        "payment_mode": "COD",
        "payment_link": None,
        "opted_out": False,
    }
    body.update(overrides)
    return body


@pytest.mark.asyncio
async def test_valid_reattempt_and_evidence_backed_reply(tmp_path: Path) -> None:
    db, shipment, ndr, conv = _setup_env(tmp_path)

    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path == f"/v1/shipments/{shipment.awb}/reattempt"
        assert request.headers.get("idempotency-key")
        return httpx.Response(200, json=_write_resp(shipment.awb))

    async with DelliveryTMSClient(
        base_url="https://tms.test", api_key="k", transport=httpx.MockTransport(handler)
    ) as client:
        orch = ActionOrchestrator(db, client)
        res = await orch.execute_confirmed_action(
            awb=shipment.awb,
            conversation_id=conv.id,
            ndr_event_id=ndr.id,
            proposed=ProposedAction(
                action_type="reattempt",
                payload={"date": "2026-12-23", "slot": "evening", "note": "confirmed"},
                confirmed=True,
            ),
            now_utc=TUESDAY_UTC,
        )

    assert res.status == "succeeded"
    assert conv.state == "resolved"
    assert "not delivered yet" in res.customer_message.lower()
    events = [e["event_type"] for e in TimelineService(db).list_for_awb(shipment.awb)]
    assert TimelineEventTypes.ACTION_REQUESTED in events
    assert TimelineEventTypes.TMS_ACTION_STARTED in events
    assert TimelineEventTypes.TMS_ACTION_COMPLETED in events
    assert TimelineEventTypes.FINAL_OUTCOME in events


@pytest.mark.asyncio
async def test_sunday_and_out_of_range_dates_rejected_without_tms_call(tmp_path: Path) -> None:
    db, shipment, ndr, conv = _setup_env(tmp_path)
    called = False

    def handler(_: httpx.Request) -> httpx.Response:
        nonlocal called
        called = True
        return httpx.Response(200, json=_write_resp(shipment.awb))

    async with DelliveryTMSClient(
        base_url="https://tms.test", api_key="k", transport=httpx.MockTransport(handler)
    ) as client:
        orch = ActionOrchestrator(db, client)

        # Sunday 2026-12-27 from Friday 2026-12-25
        with pytest.raises(ActionValidationError, match="Sunday"):
            await orch.execute_confirmed_action(
                awb=shipment.awb,
                conversation_id=conv.id,
                proposed=ProposedAction(
                    action_type="reattempt",
                    payload={"date": "2026-12-27", "slot": "morning"},
                    confirmed=True,
                ),
                now_utc=FRIDAY_UTC,
            )

        # Past date
        with pytest.raises(ActionValidationError, match="past"):
            await orch.execute_confirmed_action(
                awb=shipment.awb,
                conversation_id=conv.id,
                proposed=ProposedAction(
                    action_type="reattempt",
                    payload={"date": "2026-12-21", "slot": "morning"},
                    confirmed=True,
                ),
                now_utc=TUESDAY_UTC,
            )

        # Beyond +3 days
        with pytest.raises(ActionValidationError, match="3 days"):
            await orch.execute_confirmed_action(
                awb=shipment.awb,
                conversation_id=conv.id,
                proposed=ProposedAction(
                    action_type="reattempt",
                    payload={"date": "2026-12-26", "slot": "morning"},
                    confirmed=True,
                ),
                now_utc=TUESDAY_UTC,
            )

    assert called is False


@pytest.mark.asyncio
async def test_invalid_address_unserviceable_pincode_and_lookup_failure(tmp_path: Path) -> None:
    db, shipment, ndr, conv = _setup_env(tmp_path)
    write_called = False
    mode = "unserviceable"

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal write_called
        if request.url.path.startswith("/v1/pincodes/"):
            if mode == "lookup_error":
                return httpx.Response(500, json={"error": {"code": "DOWN", "message": "boom"}})
            return httpx.Response(200, json={"pincode": "560099", "valid": True, "serviceable": False})
        write_called = True
        return httpx.Response(200, json=_write_resp(shipment.awb))

    async def no_sleep(_: float) -> None:
        return None

    async with DelliveryTMSClient(
        base_url="https://tms.test",
        api_key="k",
        max_retries=0,
        transport=httpx.MockTransport(handler),
        sleep_fn=no_sleep,
    ) as client:
        orch = ActionOrchestrator(db, client)

        # Missing landmark
        with pytest.raises(ActionValidationError) as exc1:
            await orch.execute_confirmed_action(
                awb=shipment.awb,
                conversation_id=conv.id,
                proposed=ProposedAction(
                    action_type="address",
                    payload={"line1": "Flat 101", "landmark": "", "city": "Bengaluru", "pincode": "560038"},
                    confirmed=True,
                ),
            )
        assert exc1.value.code == "MISSING_ADDRESS_FIELDS"

        # Unserviceable pincode
        with pytest.raises(ActionValidationError) as exc2:
            await orch.execute_confirmed_action(
                awb=shipment.awb,
                conversation_id=conv.id,
                proposed=ProposedAction(
                    action_type="address",
                    payload={"line1": "Flat 101", "landmark": "Park", "city": "Bengaluru", "pincode": "560099"},
                    confirmed=True,
                ),
            )
        assert exc2.value.code == "PINCODE_UNSERVICEABLE"

        # TMS lookup failure -> never invents serviceability
        mode = "lookup_error"
        with pytest.raises(ActionValidationError) as exc3:
            await orch.execute_confirmed_action(
                awb=shipment.awb,
                conversation_id=conv.id,
                proposed=ProposedAction(
                    action_type="address",
                    payload={"line1": "Flat 101", "landmark": "Park", "city": "Bengaluru", "pincode": "560099"},
                    confirmed=True,
                ),
            )
        assert exc3.value.code == "PINCODE_LOOKUP_FAILED"

    assert write_called is False


@pytest.mark.asyncio
async def test_unconfirmed_action_and_duplicate_action_blocked(tmp_path: Path) -> None:
    db, shipment, ndr, conv = _setup_env(tmp_path)
    calls = 0

    def handler(_: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        return httpx.Response(200, json=_write_resp(shipment.awb))

    async with DelliveryTMSClient(
        base_url="https://tms.test", api_key="k", transport=httpx.MockTransport(handler)
    ) as client:
        orch = ActionOrchestrator(db, client)

        # Unconfirmed action rejected before TMS write
        with pytest.raises(ActionValidationError) as exc:
            await orch.execute_confirmed_action(
                awb=shipment.awb,
                conversation_id=conv.id,
                proposed=ProposedAction(
                    action_type="reattempt",
                    payload={"date": "2026-12-23", "slot": "evening"},
                    confirmed=False,
                ),
                now_utc=TUESDAY_UTC,
            )
        assert exc.value.code == "CONFIRMATION_REQUIRED"
        assert calls == 0

        # First confirmed call succeeds
        r1 = await orch.execute_confirmed_action(
            awb=shipment.awb,
            conversation_id=conv.id,
            ndr_event_id=ndr.id,
            proposed=ProposedAction(
                action_type="reattempt",
                payload={"date": "2026-12-23", "slot": "evening"},
                confirmed=True,
            ),
            now_utc=TUESDAY_UTC,
        )
        assert r1.status == "succeeded"
        assert calls == 1

        # Exact same logical action reuses existing succeeded record (no second TMS write!)
        r2 = await orch.execute_confirmed_action(
            awb=shipment.awb,
            conversation_id=conv.id,
            ndr_event_id=ndr.id,
            proposed=ProposedAction(
                action_type="reattempt",
                payload={"date": "2026-12-23", "slot": "evening"},
                confirmed=True,
            ),
            now_utc=TUESDAY_UTC,
        )
        assert r2.duplicate_reused is True
        assert calls == 1

        # Conflicting duplicate reattempt with different slot rejected
        with pytest.raises(DuplicateActionError):
            await orch.execute_confirmed_action(
                awb=shipment.awb,
                conversation_id=conv.id,
                ndr_event_id=ndr.id,
                proposed=ProposedAction(
                    action_type="reattempt",
                    payload={"date": "2026-12-24", "slot": "morning"},
                    confirmed=True,
                ),
                now_utc=TUESDAY_UTC,
            )
        assert calls == 1


@pytest.mark.asyncio
async def test_lost_tms_response_reconciled_and_unresolved_stays_unknown(tmp_path: Path) -> None:
    db, shipment, ndr, conv = _setup_env(tmp_path)
    sent_keys: list[str | None] = []
    remote_applied = True

    def handler(request: httpx.Request) -> httpx.Response:
        if request.method == "POST":
            sent_keys.append(request.headers.get("idempotency-key"))
            raise httpx.ReadTimeout("lost response", request=request)
        if remote_applied:
            return httpx.Response(
                200,
                json={
                    "awb": shipment.awb,
                    "brand": "boAt",
                    "status": "REATTEMPT_SCHEDULED",
                    "payment_mode": "COD",
                    "cod_amount": 649,
                    "address": {"line1": "12 MG Road", "city": "Bengaluru", "pincode": "560038"},
                    "next_attempt": {"date": "2026-12-23", "slot": "evening"},
                    "opted_out": False,
                    "timeline": [{"at": "2026-12-22T06:10:00Z", "event": "REATTEMPT_SCHEDULED", "detail": "ok"}],
                },
            )
        return httpx.Response(
            200,
            json={
                "awb": shipment.awb,
                "brand": "boAt",
                "status": "NDR",
                "payment_mode": "COD",
                "cod_amount": 649,
                "address": {"line1": "12 MG Road", "city": "Bengaluru", "pincode": "560038"},
                "next_attempt": None,
                "opted_out": False,
                "timeline": [{"at": "2026-12-22T05:00:00Z", "event": "DELIVERY_FAILED", "detail": "no answer"}],
            },
        )

    async def no_sleep(_: float) -> None:
        return None

    async with DelliveryTMSClient(
        base_url="https://tms.test",
        api_key="k",
        max_retries=1,
        transport=httpx.MockTransport(handler),
        sleep_fn=no_sleep,
    ) as client:
        orch = ActionOrchestrator(db, client)
        res = await orch.execute_confirmed_action(
            awb=shipment.awb,
            conversation_id=conv.id,
            ndr_event_id=ndr.id,
            proposed=ProposedAction(
                action_type="reattempt",
                payload={"date": "2026-12-23", "slot": "evening"},
                confirmed=True,
            ),
            now_utc=TUESDAY_UTC,
        )
        assert res.status == "succeeded"
        assert res.reconciled is True
        assert len(set(sent_keys)) == 1  # Same idempotency key on retry!

    # Second shipment: remote never applied -> stays unknown safely
    db2, sh2, ndr2, conv2 = _setup_env(tmp_path / "case2", awb="DLV_UNK_2")
    remote_applied = False
    async with DelliveryTMSClient(
        base_url="https://tms.test",
        api_key="k",
        max_retries=0,
        transport=httpx.MockTransport(handler),
        sleep_fn=no_sleep,
    ) as client:
        orch2 = ActionOrchestrator(db2, client)
        res2 = await orch2.execute_confirmed_action(
            awb=sh2.awb,
            conversation_id=conv2.id,
            ndr_event_id=ndr2.id,
            proposed=ProposedAction(
                action_type="reattempt",
                payload={"date": "2026-12-23", "slot": "evening"},
                confirmed=True,
            ),
            now_utc=TUESDAY_UTC,
        )
        assert res2.status == "unknown"
        assert "without creating a duplicate" in res2.customer_message.lower()


@pytest.mark.asyncio
async def test_opt_out_cancels_reminders_calls_tms_and_blocks_future_actions(tmp_path: Path) -> None:
    db, shipment, ndr, conv = _setup_env(tmp_path)
    conv.state = "awaiting_customer"
    db.commit()

    rem_svc = ReminderService(db)
    rem = rem_svc.schedule_reminder(conversation_id=conv.id, delay_minutes=5, now_utc=TUESDAY_UTC)
    assert rem is not None and rem.status == "scheduled"

    tms_opt_out_called = False

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal tms_opt_out_called
        if request.url.path.endswith("/opt-out"):
            tms_opt_out_called = True
            return httpx.Response(200, json=_write_resp(shipment.awb, opted_out=True))
        return httpx.Response(200, json=_write_resp(shipment.awb))

    async with DelliveryTMSClient(
        base_url="https://tms.test", api_key="k", transport=httpx.MockTransport(handler)
    ) as client:
        orch = ActionOrchestrator(db, client)
        res = await orch.handle_opt_out(
            awb=shipment.awb, conversation_id=conv.id, trigger_phrase="STOP"
        )

        assert res.status == "succeeded"
        assert tms_opt_out_called is True
        assert db.execute(select(CustomerOptOut)).scalar_one().tms_synced is True
        assert db.execute(select(Reminder)).scalar_one().status == "cancelled_optout"

        # Future automated action blocked permanently
        with pytest.raises(ActionValidationError) as exc:
            await orch.execute_confirmed_action(
                awb=shipment.awb,
                conversation_id=conv.id,
                proposed=ProposedAction(
                    action_type="reattempt",
                    payload={"date": "2026-12-23", "slot": "morning"},
                    confirmed=True,
                ),
                now_utc=TUESDAY_UTC,
            )
        assert exc.value.code == "CUSTOMER_OPTED_OUT"

        # Reminder dispatch sends zero messages
        assert rem_svc.dispatch_due_reminders(now_utc=TUESDAY_UTC + timedelta(hours=1)) == []


@pytest.mark.asyncio
async def test_reminder_runs_at_most_once_and_respects_takeover_and_eligibility(tmp_path: Path) -> None:
    db, shipment, ndr, conv = _setup_env(tmp_path)
    conv.state = "awaiting_customer"
    db.commit()

    rem_svc = ReminderService(db)
    r1 = rem_svc.schedule_reminder(conversation_id=conv.id, delay_minutes=15, now_utc=TUESDAY_UTC)
    r2 = rem_svc.schedule_reminder(conversation_id=conv.id, delay_minutes=15, now_utc=TUESDAY_UTC)
    assert r1 is not None and r2 is not None and r1.id == r2.id
    assert db.scalar(select(func.count(Reminder.id))) == 1

    # Dispatch twice after restart -> sent ONLY once!
    sent1 = rem_svc.dispatch_due_reminders(now_utc=TUESDAY_UTC + timedelta(minutes=20))
    sent2 = rem_svc.dispatch_due_reminders(now_utc=TUESDAY_UTC + timedelta(hours=2))
    assert len(sent1) == 1
    assert len(sent2) == 0

    # Delivered shipment -> ineligible for reminder
    db2, sh2, _, conv2 = _setup_env(tmp_path / "delivered", awb="DLV_DONE", status="DELIVERED")
    conv2.state = "awaiting_customer"
    db2.commit()
    assert ReminderService(db2).schedule_reminder(conversation_id=conv2.id) is None


@pytest.mark.asyncio
async def test_human_takeover_pauses_ai_reminders_and_blocks_pending_actions(tmp_path: Path) -> None:
    db, shipment, ndr, conv = _setup_env(tmp_path)
    conv.state = "awaiting_customer"
    db.commit()

    rem_svc = ReminderService(db)
    rem_svc.schedule_reminder(conversation_id=conv.id, delay_minutes=10, now_utc=TUESDAY_UTC)

    tk = TakeoverService(db)
    record = tk.start_takeover(
        conversation_id=conv.id,
        assigned_operator="fatima@dellivery.example",
        reason="Escalated by customer",
    )
    assert record.status == "active"
    assert tk.is_takeover_active(conv.id) is True
    assert db.execute(select(Reminder)).scalar_one().status == "cancelled_takeover"

    # AI agent paused while takeover active
    class DummyAgent:
        model_name = "dummy"

        async def extract_turn(self, _ctx: Any) -> Any:
            raise AssertionError("AI agent must NOT be called during human takeover!")

    cs = ConversationService(db, DummyAgent())
    paused_out = await cs.handle_customer_message(conv.id, "hello?")
    assert paused_out.suppressed is True
    assert paused_out.reply_text is None

    # Action orchestrator blocks unapproved pending AI action
    def handler(_: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json=_write_resp(shipment.awb))

    async with DelliveryTMSClient(
        base_url="https://tms.test", api_key="k", transport=httpx.MockTransport(handler)
    ) as client:
        orch = ActionOrchestrator(db, client)
        with pytest.raises(ActionValidationError) as exc:
            await orch.execute_confirmed_action(
                awb=shipment.awb,
                conversation_id=conv.id,
                proposed=ProposedAction(
                    action_type="rto", payload={"reason": "customer refused"}, confirmed=True
                ),
            )
        assert exc.value.code == "HUMAN_TAKEOVER_ACTIVE"

        # Operator approval allows execution explicitly
        ok = await orch.execute_confirmed_action(
            awb=shipment.awb,
            conversation_id=conv.id,
            proposed=ProposedAction(
                action_type="rto", payload={"reason": "operator verified"}, confirmed=True
            ),
            operator_approved=True,
        )
        assert ok.status == "succeeded"

    # Resume automation clears takeover flag & logs audit trail
    resumed = tk.resume_automation(conversation_id=conv.id, released_by="fatima@dellivery.example")
    assert resumed.human_takeover_active is False
    assert db.execute(select(HumanTakeover)).scalar_one().status == "released"
    timeline_events = [e["event_type"] for e in TimelineService(db).list_for_awb(shipment.awb)]
    assert TimelineEventTypes.HUMAN_TAKEOVER in timeline_events
    assert TimelineEventTypes.HUMAN_TAKEOVER_RELEASED in timeline_events


def test_timeline_is_append_only_and_pii_free(tmp_path: Path) -> None:
    db, shipment, _, _ = _setup_env(tmp_path)
    ts = TimelineService(db)
    ts.record(
        shipment_id=shipment.id,
        awb=shipment.awb,
        event_type=TimelineEventTypes.NDR_CREATED,
        actor="TMS",
        source="poll",
        dedupe_key="ev1",
        summary="NDR created",
        metadata={"phone": "9876543210", "line1": "Secret Street 12", "reason_code": "ADDRESS_ISSUE"},
    )
    db.commit()

    rows = ts.list_for_awb(shipment.awb)
    assert len(rows) == 1
    assert rows[0]["awb"] == shipment.awb
    assert rows[0]["metadata"]["phone"] == "[REDACTED]"
    assert rows[0]["metadata"]["line1"] == "[REDACTED]"

    orm_row = db.execute(select(ShipmentTimeline)).scalar_one()
    orm_row.summary = "tampered"
    with pytest.raises(ValueError, match="append-only"):
        db.commit()
    db.rollback()
    db.delete(orm_row)
    with pytest.raises(ValueError, match="append-only"):
        db.commit()
    db.rollback()


@pytest.mark.asyncio
async def test_customer_refusal_rto_and_idempotent_retry_same_key(tmp_path: Path) -> None:
    db, shipment, ndr, conv = _setup_env(tmp_path)
    sent_keys: list[str | None] = []
    calls = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        sent_keys.append(request.headers.get("idempotency-key"))
        if calls == 1:
            return httpx.Response(503, json={"error": {"code": "DOWN", "message": "transient"}})
        return httpx.Response(
            200,
            json=_write_resp(shipment.awb, status="RTO_INITIATED", next_attempt=None),
        )

    async def no_sleep(_: float) -> None:
        return None

    async with DelliveryTMSClient(
        base_url="https://tms.test",
        api_key="k",
        max_retries=2,
        transport=httpx.MockTransport(handler),
        sleep_fn=no_sleep,
    ) as client:
        orch = ActionOrchestrator(db, client)
        res = await orch.execute_confirmed_action(
            awb=shipment.awb,
            conversation_id=conv.id,
            ndr_event_id=ndr.id,
            proposed=ProposedAction(
                action_type="rto",
                payload={"reason": "Customer declined order"},
                confirmed=True,
            ),
        )

    assert res.status == "succeeded"
    assert calls == 2
    assert sent_keys[0] == sent_keys[1]  # Exact same Idempotency-Key across retry
    assert "rto" in res.customer_message.lower()
    assert conv.state == "resolved"
    assert db.scalar(select(func.count(ShipmentAction.id))) == 1
