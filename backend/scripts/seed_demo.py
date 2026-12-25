"""Opt-in LOCAL DEMO DATA seeder — never run automatically, never used in production.

Creates clearly labelled demo shipments/conversations across all NDR states so
the operations console can be explored visually when no live TMS DB is attached.

Usage:
  $env:DATABASE_URL="sqlite:///./demo_ndr.db"
  python backend/scripts/seed_demo.py
"""

from __future__ import annotations

import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app.core.config import get_settings
from app.database.session import init_database
from app.models import (
    Base,
    Conversation,
    CustomerOptOut,
    HumanTakeover,
    Message,
    NDREvent,
    Reminder,
    Shipment,
    ShipmentAction,
)
from app.services.shipment_service import get_or_create_brand
from app.services.timeline_service import TimelineEventTypes, TimelineService


def main() -> None:
    settings = get_settings()
    if not settings.database_url:
        raise SystemExit("Set DATABASE_URL before running seed_demo.py")

    engine = init_database(settings)
    assert engine is not None
    Base.metadata.create_all(engine)

    from sqlalchemy.orm import sessionmaker

    db = sessionmaker(bind=engine, expire_on_commit=False)()
    now = datetime.now(timezone.utc)
    ts = TimelineService(db)

    try:
        # 1. Reattempt scheduled (NOT delivered!)
        b1 = get_or_create_brand(db, "boAt (DEMO)")
        s1 = Shipment(
            awb="DLV_DEMO_1001",
            brand_id=b1.id,
            payment_mode="COD",
            cod_amount_paise=99900,
            customer_phone_hash="demo_hash_a1b2",
            preferred_language="hinglish",
            address_city="Mumbai",
            address_pincode="400013",
            status="REATTEMPT_SCHEDULED",
            next_attempt_date=(now + timedelta(days=1)).date().isoformat(),
            next_attempt_slot="evening",
        )
        db.add(s1)
        db.flush()
        n1 = NDREvent(
            shipment_id=s1.id,
            ndr_id="NDR_DEMO_1001",
            source="SANDBOX",
            status="open",
            reason_code="CUSTOMER_NOT_REACHABLE",
            courier_remark="Phone switched off (DEMO)",
            attempt_no=2,
            attempted_at=now - timedelta(hours=3),
            raw_payload={},
        )
        db.add(n1)
        db.flush()
        c1 = Conversation(
            shipment_id=s1.id,
            ndr_event_id=n1.id,
            channel="DEMO",
            detected_language="hinglish",
            state="resolved",
            last_intent="reschedule_delivery",
            last_confidence=0.95,
            resolution_outcome="reattempt",
            started_at=now - timedelta(hours=2, minutes=45),
            first_outbound_at=now - timedelta(hours=2, minutes=44),
            resolved_at=now - timedelta(hours=2, minutes=10),
        )
        db.add(c1)
        db.flush()
        db.add_all(
            [
                Message(conversation_id=c1.id, direction="OUTBOUND", sender_type="AGENT", seq_no=1, text="Namaste! Pichli delivery attempt par aapse sampark nahi ho paya. Kal kaunsa slot sahi rahega?", detected_language="hinglish"),
                Message(conversation_id=c1.id, direction="INBOUND", sender_type="CUSTOMER", seq_no=2, text="Kal shaam bhej do bhaiya", detected_intent="reschedule_delivery", detected_language="hinglish", confidence=0.95),
                Message(conversation_id=c1.id, direction="OUTBOUND", sender_type="AGENT", seq_no=3, text="Kripya confirm karein: kal shaam re-attempt karein?", detected_language="hinglish"),
                Message(conversation_id=c1.id, direction="INBOUND", sender_type="CUSTOMER", seq_no=4, text="Haan sahi hai", detected_language="hinglish"),
            ]
        )
        db.add(
            ShipmentAction(
                shipment_id=s1.id,
                ndr_event_id=n1.id,
                action_type="reattempt",
                idempotency_key="demo:1001:reattempt:v:demo",
                request_payload={"slot": "evening"},
                status="succeeded",
                attempt_count=1,
                tms_response_code=200,
                executed_at=now - timedelta(hours=2, minutes=10),
            )
        )
        ts.record(shipment_id=s1.id, awb=s1.awb, event_type=TimelineEventTypes.NDR_CREATED, actor="TMS", source="demo_seed", dedupe_key="demo_1_ndr", summary="DEMO NDR created", occurred_at=now - timedelta(hours=3))
        ts.record(shipment_id=s1.id, awb=s1.awb, event_type=TimelineEventTypes.TMS_ACTION_COMPLETED, actor="TMS", source="demo_seed", dedupe_key="demo_1_act", summary="DEMO reattempt scheduled (not delivered yet)", occurred_at=now - timedelta(hours=2, minutes=10))

        # 2. Human takeover active
        b2 = get_or_create_brand(db, "Bewakoof (DEMO)")
        s2 = Shipment(
            awb="DLV_DEMO_1002",
            brand_id=b2.id,
            payment_mode="COD",
            cod_amount_paise=64900,
            customer_phone_hash="demo_hash_c3d4",
            preferred_language="hi",
            address_city="Lucknow",
            address_pincode="226010",
            status="NDR",
        )
        db.add(s2)
        db.flush()
        n2 = NDREvent(
            shipment_id=s2.id,
            ndr_id="NDR_DEMO_1002",
            source="SANDBOX",
            status="open",
            reason_code="ADDRESS_ISSUE",
            courier_remark="Landmark needed (DEMO)",
            attempt_no=1,
            attempted_at=now - timedelta(hours=1, minutes=30),
            raw_payload={},
        )
        db.add(n2)
        db.flush()
        c2 = Conversation(
            shipment_id=s2.id,
            ndr_event_id=n2.id,
            channel="DEMO",
            detected_language="hi",
            state="human_takeover",
            human_takeover_active=True,
            pending_action_type="address",
            pending_action_payload={"landmark": "Reliance Fresh", "pincode": "226010"},
            started_at=now - timedelta(hours=1, minutes=20),
            first_outbound_at=now - timedelta(hours=1, minutes=19),
        )
        db.add(c2)
        db.flush()
        db.add(
            HumanTakeover(
                conversation_id=c2.id,
                assigned_operator="fatima@dellivery.example",
                reason="Customer requested manual verification (DEMO)",
                previous_state="awaiting_details",
                status="active",
                taken_over_at=now - timedelta(minutes=40),
            )
        )
        db.add(
            Reminder(
                shipment_id=s2.id,
                conversation_id=c2.id,
                reminder_no=1,
                scheduled_for=now + timedelta(minutes=15),
                status="cancelled_takeover",
            )
        )
        ts.record(shipment_id=s2.id, awb=s2.awb, event_type=TimelineEventTypes.HUMAN_TAKEOVER, actor="HUMAN_OPS", source="demo_seed", dedupe_key="demo_2_tk", summary="DEMO human takeover started", occurred_at=now - timedelta(minutes=40))

        # 3. Unknown write outcome awaiting reconcile
        s3 = Shipment(
            awb="DLV_DEMO_1003",
            brand_id=b1.id,
            payment_mode="COD",
            cod_amount_paise=124900,
            customer_phone_hash="demo_hash_e5f6",
            preferred_language="ta",
            address_city="Chennai",
            address_pincode="600040",
            status="NDR",
        )
        db.add(s3)
        db.flush()
        n3 = NDREvent(
            shipment_id=s3.id,
            ndr_id="NDR_DEMO_1003",
            source="SANDBOX",
            status="open",
            reason_code="COD_NOT_READY",
            courier_remark="Cash not ready (DEMO)",
            attempt_no=2,
            attempted_at=now - timedelta(minutes=50),
            raw_payload={},
        )
        db.add(n3)
        db.flush()
        c3 = Conversation(
            shipment_id=s3.id,
            ndr_event_id=n3.id,
            channel="DEMO",
            detected_language="ta",
            state="action_pending",
            last_intent="switch_to_prepaid",
            resolution_outcome="prepaid",
            started_at=now - timedelta(minutes=45),
            first_outbound_at=now - timedelta(minutes=44),
        )
        db.add(c3)
        db.flush()
        db.add(
            ShipmentAction(
                shipment_id=s3.id,
                ndr_event_id=n3.id,
                action_type="payment_mode",
                idempotency_key="demo:1003:payment_mode:v:demo",
                request_payload={"mode": "prepaid"},
                status="unknown",
                attempt_count=1,
                last_error="ReadTimeout during TMS write (DEMO)",
            )
        )

        # 4. Opted out
        s4 = Shipment(
            awb="DLV_DEMO_1004",
            brand_id=b2.id,
            payment_mode="COD",
            cod_amount_paise=39900,
            customer_phone_hash="demo_hash_9999",
            preferred_language="en",
            address_city="Pune",
            address_pincode="411021",
            status="NDR",
            opted_out=True,
        )
        db.add(s4)
        db.flush()
        c4 = Conversation(
            shipment_id=s4.id,
            channel="DEMO",
            detected_language="en",
            state="opted_out",
            resolution_outcome="opt_out",
            started_at=now - timedelta(hours=4),
            first_outbound_at=now - timedelta(hours=4),
            resolved_at=now - timedelta(hours=3, minutes=55),
        )
        db.add(c4)
        db.flush()
        db.add(
            CustomerOptOut(
                phone_hash="demo_hash_9999",
                source_conversation_id=c4.id,
                trigger_phrase="STOP",
                tms_synced=True,
            )
        )

        db.commit()
        print("Seeded 4 clearly labelled DEMO shipments (zero fake delivered counts or fake cost).")
    finally:
        db.close()


if __name__ == "__main__":
    main()
