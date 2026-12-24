"""Append-only shipment timeline read/write service (PII-free metadata)."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.entities import Shipment, ShipmentTimeline
from app.services.shipment_service import append_timeline_once


class TimelineEventTypes:
    """Canonical Day 4 append-only timeline event types."""

    NDR_CREATED = "NDR_CREATED"
    CONVERSATION_STARTED = "CONVERSATION_STARTED"
    CUSTOMER_CONTACTED = "CUSTOMER_CONTACTED"
    CUSTOMER_RESPONSE_RECEIVED = "CUSTOMER_RESPONSE_RECEIVED"
    INTENT_DETECTED = "INTENT_DETECTED"
    CUSTOMER_CONFIRMED = "CUSTOMER_CONFIRMED"
    ACTION_REQUESTED = "ACTION_REQUESTED"
    TMS_ACTION_STARTED = "TMS_ACTION_STARTED"
    TMS_ACTION_COMPLETED = "TMS_ACTION_COMPLETED"
    TMS_ACTION_FAILED = "TMS_ACTION_FAILED"
    TMS_ACTION_UNKNOWN = "TMS_ACTION_UNKNOWN"
    TMS_ACTION_RECONCILED = "TMS_ACTION_RECONCILED"
    HUMAN_TAKEOVER = "HUMAN_TAKEOVER"
    HUMAN_TAKEOVER_RELEASED = "HUMAN_TAKEOVER_RELEASED"
    CUSTOMER_OPTED_OUT = "CUSTOMER_OPTED_OUT"
    REMINDER_SENT = "REMINDER_SENT"
    FINAL_OUTCOME = "FINAL_OUTCOME"


class TimelineService:
    """Convenience service for recording and querying append-only shipment events."""

    def __init__(self, db: Session) -> None:
        self._db = db

    def record(
        self,
        *,
        shipment_id: str,
        awb: str,
        event_type: str,
        actor: str,
        source: str,
        summary: str,
        dedupe_key: str,
        metadata: dict[str, Any] | None = None,
        occurred_at: datetime | None = None,
    ) -> bool:
        return append_timeline_once(
            self._db,
            shipment_id=shipment_id,
            awb=awb,
            actor_type=actor,
            source=source,
            event_type=event_type,
            summary=summary,
            dedupe_key=dedupe_key,
            event_metadata=metadata or {},
            occurred_at=occurred_at,
        )

    def list_for_awb(self, awb: str) -> list[dict[str, Any]]:
        """Return ordered, PII-free timeline records for a given AWB."""
        rows = (
            self._db.execute(
                select(ShipmentTimeline)
                .join(Shipment, Shipment.id == ShipmentTimeline.shipment_id)
                .where(Shipment.awb == awb)
                .order_by(ShipmentTimeline.id.asc())
            )
            .scalars()
            .all()
        )
        return [
            {
                "event_id": r.id,
                "awb": r.awb or awb,
                "event_type": r.event_type,
                "timestamp": r.occurred_at.isoformat(),
                "actor": r.actor_type,
                "source": r.source,
                "summary": r.summary,
                "metadata": r.event_metadata,
            }
            for r in rows
        ]
