"""Human takeover lifecycle service pausing AI automation and reminders."""

from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.agents.state_machine import validate_transition
from app.models.entities import Conversation, HumanTakeover, Reminder, Shipment
from app.services.timeline_service import TimelineEventTypes, TimelineService


class TakeoverError(ValueError):
    """Raised on invalid takeover or resume operations."""


class TakeoverService:
    """Manages human takeover flag, operator assignment, audit trail, and safe resume."""

    def __init__(self, db: Session) -> None:
        self._db = db
        self._timeline = TimelineService(db)

    def is_takeover_active(self, conversation_id: str) -> bool:
        conv = self._db.execute(
            select(Conversation).where(Conversation.id == conversation_id)
        ).scalar_one_or_none()
        if conv is None:
            return False
        return bool(conv.human_takeover_active or conv.state == "human_takeover")

    def start_takeover(
        self,
        *,
        conversation_id: str,
        assigned_operator: str,
        reason: str,
        notes: str | None = None,
    ) -> HumanTakeover:
        """Pause AI agent, cancel pending reminders, and create audited takeover record."""
        if not assigned_operator.strip():
            raise TakeoverError("assigned_operator is required for human takeover.")
        if not reason.strip():
            raise TakeoverError("reason is required for human takeover.")

        conv = self._db.execute(
            select(Conversation).where(Conversation.id == conversation_id)
        ).scalar_one()
        if conv.state == "opted_out":
            raise TakeoverError("Cannot override an opted-out conversation with takeover.")

        existing = self._db.execute(
            select(HumanTakeover).where(
                HumanTakeover.conversation_id == conversation_id,
                HumanTakeover.status == "active",
            )
        ).scalar_one_or_none()
        if existing is not None:
            return existing

        shipment = self._db.execute(
            select(Shipment).where(Shipment.id == conv.shipment_id)
        ).scalar_one()

        previous_state = conv.state
        conv.human_takeover_active = True
        conv.state = validate_transition(conv.state, "human_takeover")  # type: ignore[arg-type]

        # Cancel any scheduled automated reminders immediately
        due_reminders = (
            self._db.execute(
                select(Reminder).where(
                    Reminder.conversation_id == conversation_id,
                    Reminder.status == "scheduled",
                )
            )
            .scalars()
            .all()
        )
        for rem in due_reminders:
            rem.status = "cancelled_takeover"

        record = HumanTakeover(
            conversation_id=conversation_id,
            assigned_operator=assigned_operator.strip(),
            reason=reason.strip(),
            previous_state=previous_state,
            status="active",
            notes=notes,
            taken_over_at=datetime.now(timezone.utc),
        )
        self._db.add(record)
        self._db.flush()

        self._timeline.record(
            shipment_id=shipment.id,
            awb=shipment.awb,
            event_type=TimelineEventTypes.HUMAN_TAKEOVER,
            actor="HUMAN_OPS",
            source="takeover_service",
            dedupe_key=f"takeover_start:{record.id}",
            summary=f"Human takeover started by operator ({reason.strip()}).",
            metadata={
                "conversation_id": conversation_id,
                "takeover_id": record.id,
                "assigned_operator": assigned_operator.strip(),
                "reason": reason.strip(),
                "previous_state": previous_state,
            },
        )
        self._db.commit()
        self._db.refresh(record)
        return record

    def resume_automation(
        self,
        *,
        conversation_id: str,
        released_by: str,
        notes: str | None = None,
    ) -> Conversation:
        """Release human takeover safely without auto-executing unapproved pending AI actions."""
        conv = self._db.execute(
            select(Conversation).where(Conversation.id == conversation_id)
        ).scalar_one()
        if conv.state == "opted_out":
            raise TakeoverError("Cannot resume automation on an opted-out conversation.")

        active = self._db.execute(
            select(HumanTakeover).where(
                HumanTakeover.conversation_id == conversation_id,
                HumanTakeover.status == "active",
            )
        ).scalar_one_or_none()
        if active is None and not conv.human_takeover_active:
            return conv

        shipment = self._db.execute(
            select(Shipment).where(Shipment.id == conv.shipment_id)
        ).scalar_one()

        now = datetime.now(timezone.utc)
        if active is not None:
            active.status = "released"
            active.released_at = now
            active.released_by = released_by.strip() or "system"
            active.release_notes = notes

        conv.human_takeover_active = False
        # Clear pending AI action on resume so nothing executes without fresh approval
        conv.pending_action_type = None
        conv.pending_action_payload = None
        # Note: human_takeover -> awaiting_customer happens strictly via explicit operator release
        if conv.state == "human_takeover":
            conv.state = "awaiting_customer"

        self._timeline.record(
            shipment_id=shipment.id,
            awb=shipment.awb,
            event_type=TimelineEventTypes.HUMAN_TAKEOVER_RELEASED,
            actor="HUMAN_OPS",
            source="takeover_service",
            dedupe_key=f"takeover_release:{active.id if active else conv.id}:{int(now.timestamp())}",
            summary="Human takeover released; automation resumed cleanly.",
            metadata={
                "conversation_id": conversation_id,
                "released_by": released_by.strip() or "system",
                "takeover_id": active.id if active else None,
            },
        )
        self._db.commit()
        self._db.refresh(conv)
        return conv
