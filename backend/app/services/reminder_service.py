"""Durable database-backed single-reminder scheduler and dispatcher."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.entities import (
    Conversation,
    CustomerOptOut,
    Message,
    Reminder,
    Shipment,
)
from app.schemas.conversation import SupportedLanguage
from app.services.timeline_service import TimelineEventTypes, TimelineService

_INELIGIBLE_SHIPMENT_STATUSES = frozenset(
    {"DELIVERED", "RTO", "RTO_CONFIRMED", "RTO_INITIATED", "CANCELLED"}
)
_BLOCKED_CONV_STATES = frozenset(
    {"opted_out", "human_takeover", "resolved", "closed", "action_pending"}
)
_VALID_LANGS = frozenset({"en", "hinglish", "hi", "ta"})


def _reminder_text(lang: SupportedLanguage) -> str:
    return {
        "en": "Gentle reminder: we're still waiting for your reply to reschedule, update your address, or cancel your COD order.",
        "hinglish": "Reminder: aapke reply ka intezaar hai. Delivery reschedule, address update ya cancel karne ke liye reply karein.",
        "hi": "अनुस्मारक: आपके उत्तर की प्रतीक्षा है। डिलीवरी रीशेड्यूल, पता अपडेट या रद्द करने के लिए कृपया उत्तर दें।",
        "ta": "நினைவூட்டல்: டெலிவரி நேரம் மாற்ற, முகவரி புதுப்பிக்க அல்லது ரத்து செய்ய உங்கள் பதிலுக்கு காத்திருக்கிறோம்.",
    }[lang]


class ReminderService:
    """Guarantees at most ONE automated reminder per conversation across restarts."""

    def __init__(self, db: Session) -> None:
        self._db = db
        self._timeline = TimelineService(db)

    def _is_globally_opted_out(self, shipment: Shipment) -> bool:
        if shipment.opted_out:
            return True
        if not shipment.customer_phone_hash:
            return False
        return (
            self._db.execute(
                select(CustomerOptOut.id).where(
                    CustomerOptOut.phone_hash == shipment.customer_phone_hash
                )
            ).scalar_one_or_none()
            is not None
        )

    def _is_eligible(self, conv: Conversation, shipment: Shipment) -> tuple[bool, str | None]:
        if self._is_globally_opted_out(shipment) or conv.state == "opted_out":
            return False, "cancelled_optout"
        if conv.human_takeover_active or conv.state == "human_takeover":
            return False, "cancelled_takeover"
        if conv.state in _BLOCKED_CONV_STATES:
            return False, "cancelled_resolved"
        if shipment.status.upper() in _INELIGIBLE_SHIPMENT_STATUSES:
            return False, "cancelled_ineligible"
        return True, None

    def schedule_reminder(
        self,
        *,
        conversation_id: str,
        delay_minutes: int = 30,
        now_utc: datetime | None = None,
    ) -> Reminder | None:
        """Persist a durable scheduled reminder idempotently (no-op if one already exists)."""
        existing = self._db.execute(
            select(Reminder).where(
                Reminder.conversation_id == conversation_id,
                Reminder.reminder_no == 1,
            )
        ).scalar_one_or_none()
        if existing is not None:
            return existing

        conv = self._db.execute(
            select(Conversation).where(Conversation.id == conversation_id)
        ).scalar_one()
        shipment = self._db.execute(
            select(Shipment).where(Shipment.id == conv.shipment_id)
        ).scalar_one()

        eligible, _ = self._is_eligible(conv, shipment)
        if not eligible:
            return None

        now = now_utc or datetime.now(timezone.utc)
        rem = Reminder(
            shipment_id=shipment.id,
            conversation_id=conv.id,
            reminder_no=1,
            scheduled_for=now + timedelta(minutes=delay_minutes),
            status="scheduled",
        )
        self._db.add(rem)
        self._db.commit()
        self._db.refresh(rem)
        return rem

    def cancel_for_conversation(self, conversation_id: str, reason_status: str) -> int:
        """Cancel any pending scheduled reminder for a conversation."""
        rows = (
            self._db.execute(
                select(Reminder).where(
                    Reminder.conversation_id == conversation_id,
                    Reminder.status == "scheduled",
                )
            )
            .scalars()
            .all()
        )
        for rem in rows:
            rem.status = reason_status
        if rows:
            self._db.commit()
        return len(rows)

    def dispatch_due_reminders(self, *, now_utc: datetime | None = None) -> list[Reminder]:
        """Send due reminders once, re-verifying opt-out/takeover/eligibility before sending."""
        now = now_utc or datetime.now(timezone.utc)
        due = (
            self._db.execute(
                select(Reminder).where(
                    Reminder.status == "scheduled",
                    Reminder.scheduled_for <= now,
                )
            )
            .scalars()
            .all()
        )
        sent: list[Reminder] = []
        for rem in due:
            conv = self._db.execute(
                select(Conversation).where(Conversation.id == rem.conversation_id)
            ).scalar_one()
            shipment = self._db.execute(
                select(Shipment).where(Shipment.id == rem.shipment_id)
            ).scalar_one()

            # Check if customer already replied after conversation started
            has_inbound = (
                self._db.execute(
                    select(Message.id).where(
                        Message.conversation_id == conv.id,
                        Message.direction == "INBOUND",
                    )
                ).scalar_one_or_none()
                is not None
            )
            if has_inbound:
                rem.status = "cancelled_replied"
                continue

            eligible, cancel_reason = self._is_eligible(conv, shipment)
            if not eligible:
                rem.status = cancel_reason or "cancelled_ineligible"
                continue

            if conv.reminder_count >= 1:
                rem.status = "cancelled_resolved"
                continue

            lang: SupportedLanguage = (
                conv.detected_language if conv.detected_language in _VALID_LANGS else "en"  # type: ignore[assignment]
            )
            text = _reminder_text(lang)
            rem.status = "sent"
            rem.sent_at = now
            rem.message_text = text
            conv.reminder_count = 1

            max_seq = (
                self._db.execute(
                    select(Message.seq_no)
                    .where(Message.conversation_id == conv.id)
                    .order_by(Message.seq_no.desc())
                    .limit(1)
                ).scalar_one_or_none()
                or 0
            )
            self._db.add(
                Message(
                    conversation_id=conv.id,
                    direction="OUTBOUND",
                    sender_type="AGENT",
                    seq_no=max_seq + 1,
                    text=text,
                    detected_language=lang,
                )
            )
            self._timeline.record(
                shipment_id=shipment.id,
                awb=shipment.awb,
                event_type=TimelineEventTypes.REMINDER_SENT,
                actor="SYSTEM",
                source="reminder_service",
                dedupe_key=f"reminder_sent:{conv.id}:1",
                summary="Single automated reminder sent for non-responsive customer.",
                metadata={"conversation_id": conv.id, "reminder_id": rem.id},
                occurred_at=now,
            )
            sent.append(rem)

        if due:
            self._db.commit()
        return sent
