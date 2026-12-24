"""Day 4 action orchestration service turning confirmed decisions into safe TMS writes.

Enforces:
- Full business validation BEFORE persisting or calling TMS.
- Pincode serviceability check via GET /v1/pincodes/{pincode} (never invents serviceability).
- No unconfirmed writes; no writes during human takeover without operator approval.
- Never overrides opt-out; cancels reminders on opt-out / resolution.
- Idempotency key persistence, unknown-outcome reconciliation against shipment timeline,
  and strictly evidence-backed customer replies (never claims delivered on reattempt).
"""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.agents.state_machine import validate_transition
from app.integrations.tms_client import DelliveryTMSClient
from app.integrations.tms_errors import TMSError
from app.models.entities import (
    Conversation,
    CustomerOptOut,
    NDREvent,
    Shipment,
    ShipmentAction,
)
from app.schemas.conversation import ProposedAction, SupportedLanguage
from app.services.pincode_service import PincodeService
from app.services.reminder_service import ReminderService
from app.services.timeline_service import TimelineEventTypes, TimelineService
from app.services.tms_action_service import (
    TMSActionService,
    build_idempotency_key,
    validate_reattempt_date,
)

logger = logging.getLogger(__name__)

_ALLOWED_SLOTS = frozenset({"morning", "afternoon", "evening"})
_SIX_DIGIT_PIN_RE = re.compile(r"^\d{6}$")
_INELIGIBLE_SHIPMENT_STATUSES = frozenset(
    {"DELIVERED", "RTO", "RTO_CONFIRMED", "CANCELLED"}
)
_VALID_LANGS = frozenset({"en", "hinglish", "hi", "ta"})


class ActionValidationError(ValueError):
    """Raised when a proposed TMS action fails business or safety validation."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


class DuplicateActionError(ActionValidationError):
    """Raised when a conflicting active action of the same type already exists."""


@dataclass(frozen=True)
class OrchestrationResult:
    """Outcome of executing a confirmed action via the safe write-back workflow."""

    action: ShipmentAction
    status: str  # succeeded | failed | unknown
    customer_message: str
    reconciled: bool = False
    duplicate_reused: bool = False


def _evidence_backed_reply(
    *,
    action_type: str,
    status: str,
    lang: SupportedLanguage,
    tms_response: dict[str, Any] | None,
) -> str:
    """Compose strictly evidence-backed replies — never claims success/delivery without TMS proof."""
    if status == "succeeded":
        if action_type == "reattempt":
            nxt = (tms_response or {}).get("next_attempt") or {}
            d = nxt.get("date") or "the confirmed date"
            slot = nxt.get("slot") or "the confirmed slot"
            return {
                "en": f"Confirmed by our courier system: your re-attempt is scheduled for {d} ({slot}). Note: the order is not delivered yet.",
                "hinglish": f"Courier system ne confirm kar diya: aapka re-attempt {d} ({slot}) ke liye schedule hai. Order abhi deliver nahi hua hai.",
                "hi": f"कूरियर सिस्टम से पुष्टि हो गई: आपका री-अटेम्प्ट {d} ({slot}) के लिए तय है। ऑर्डर अभी डिलीवर नहीं हुआ है।",
                "ta": f"கூரியர் சிஸ்டம் உறுதிப்படுத்தியது: உங்கள் மீண்டும் டெலிவரி {d} ({slot}) அன்று அமைக்கப்பட்டுள்ளது. ஆர்டர் இன்னும் டெலிவரி ஆகவில்லை.",
            }[lang]
        if action_type == "address":
            return {
                "en": "Confirmed by our courier system: your updated delivery address has been saved for the next attempt.",
                "hinglish": "Courier system ne confirm kar diya: aapka naya address save ho gaya hai.",
                "hi": "कूरियर सिस्टम से पुष्टि हो गई: आपका नया पता अगली कोशिश के लिए सहेज लिया गया है।",
                "ta": "கூரியர் சிஸ்டம் உறுதிப்படுத்தியது: உங்கள் புதிய முகவரி அடுத்த முயற்சிக்காக சேமிக்கப்பட்டுள்ளது.",
            }[lang]
        if action_type == "payment_mode":
            link = (tms_response or {}).get("payment_link")
            if link:
                return {
                    "en": f"Confirmed by our courier system: your order is switched to prepaid. Payment link: {link}",
                    "hinglish": f"Courier system ne confirm kar diya: order prepaid mode par switch ho gaya hai. Payment link: {link}",
                    "hi": f"कूरियर सिस्टम से पुष्टि हो गई: आपका ऑर्डर प्रीपेड हो गया है। भुगतान लिंक: {link}",
                    "ta": f"கூரியர் சிஸ்டம் உறுதிப்படுத்தியது: உங்கள் ஆர்டர் ப்ரீபெய்டிற்கு மாற்றப்பட்டது. பேமெண்ட் லிங்க்: {link}",
                }[lang]
            return {
                "en": "Confirmed by our courier system: your order payment mode was switched to prepaid. No payment link was returned yet.",
                "hinglish": "Courier system ne confirm kar diya: order prepaid mode par switch ho gaya hai. Payment link abhi nahi mila hai.",
                "hi": "कूरियर सिस्टम से पुष्टि हो गई: ऑर्डर प्रीपेड मोड में बदल गया है। अभी भुगतान लिंक प्राप्त नहीं हुआ है।",
                "ta": "கூரியர் சிஸ்டம் உறுதிப்படுத்தியது: ஆர்டர் ப்ரீபெய்ட் முறைக்கு மாற்றப்பட்டது. இன்னும் பேமெண்ட் லிங்க் கிடைக்கவில்லை.",
            }[lang]
        if action_type == "rto":
            return {
                "en": "Confirmed by our courier system: cancellation/return (RTO) has been initiated for this order.",
                "hinglish": "Courier system ne confirm kar diya: is order ke liye cancel/return (RTO) shuru ho gaya hai.",
                "hi": "कूरियर सिस्टम से पुष्टि हो गई: इस ऑर्डर का रद्दीकरण/वापसी (RTO) शुरू हो गया है।",
                "ta": "கூரியர் சிஸ்டம் உறுதிப்படுத்தியது: இந்த ஆர்டருக்கான ரத்து/திரும்ப அனுப்புதல் (RTO) தொடங்கப்பட்டுள்ளது.",
            }[lang]
        return {
            "en": "You have been opted out and will receive no further messages from us.",
            "hinglish": "Aapko opt-out kar diya gaya hai. Ab koi message nahi bheja jayega.",
            "hi": "आपको ऑप्ट-आउट कर दिया गया है। अब कोई संदेश नहीं भेजा जाएगा।",
            "ta": "நீங்கள் விலக்கப்பட்டுள்ளீர்கள். இனி எந்தச் செய்தியும் அனுப்பப்படாது.",
        }[lang]

    if status == "unknown":
        return {
            "en": "We submitted your request, but haven't received final confirmation from the courier system yet. We'll verify it shortly without creating a duplicate.",
            "hinglish": "Humne request bhej di hai, par courier system se abhi final confirmation nahi mili hai. Hum duplicate banaye bina jaldi check karenge.",
            "hi": "हमने अनुरोध भेज दिया है, पर कूरियर सिस्टम से अंतिम पुष्टि अभी नहीं मिली है। हम डुप्लिकेट बनाए बिना इसकी जांच करेंगे।",
            "ta": "உங்கள் கோரிக்கை அனுப்பப்பட்டுள்ளது, ஆனால் கூரியர் சிஸ்டத்திடமிருந்து இன்னும் இறுதி உறுதிப்படுத்தல் கிடைக்கவில்லை. நகல் உருவாக்காமல் விரைவில் சரிபார்ப்போம்.",
        }[lang]

    return {
        "en": "We couldn't apply this update with the courier system right now. Please review your details or contact our operations team.",
        "hinglish": "Yeh update abhi courier system mein apply nahi ho paya. Kripya details check karein ya ops team se sampark karein.",
        "hi": "यह अपडेट अभी कूरियर सिस्टम में लागू नहीं हो सका। कृपया विवरण जांचें या ऑपरेशंस टीम से संपर्क करें।",
        "ta": "இந்த மாற்றத்தை இப்போது கூரியர் சிஸ்டத்தில் செய்ய முடியவில்லை. விவரங்களை சரிபார்க்கவும் அல்லது செயல்பாட்டுக் குழுவைத் தொடர்பு கொள்ளவும்.",
    }[lang]


class ActionOrchestrator:
    """Safe, validated orchestrator for executing confirmed NDR actions against TMS."""

    def __init__(
        self,
        db: Session,
        tms_client: DelliveryTMSClient,
        *,
        pincode_service: PincodeService | None = None,
    ) -> None:
        self._db = db
        self._tms = tms_client
        self._tms_actions = TMSActionService(db, tms_client)
        self._pincode_svc = pincode_service or PincodeService(tms_client)
        self._reminders = ReminderService(db)
        self._timeline = TimelineService(db)

    def _is_opted_out_globally(self, shipment: Shipment) -> bool:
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

    def _resolve_lang(self, conv: Conversation) -> SupportedLanguage:
        if conv.detected_language in _VALID_LANGS:
            return conv.detected_language  # type: ignore[return-value]
        return "en"

    async def _validate_address_payload(self, payload: dict[str, Any]) -> dict[str, Any]:
        line1 = str(payload.get("line1") or "").strip()
        landmark = str(payload.get("landmark") or "").strip()
        city = str(payload.get("city") or "").strip()
        pincode = str(payload.get("pincode") or "").strip()

        if not line1 or not landmark or not city or not pincode:
            raise ActionValidationError(
                "MISSING_ADDRESS_FIELDS",
                "Address update requires line1, landmark, city, and pincode.",
            )
        if not _SIX_DIGIT_PIN_RE.match(pincode):
            raise ActionValidationError(
                "INVALID_PINCODE_FORMAT",
                f"Pincode '{pincode}' must be exactly 6 digits.",
            )

        try:
            check = await self._pincode_svc.check_serviceability(pincode)
        except TMSError as exc:
            # Never invent serviceability when TMS lookup fails
            raise ActionValidationError(
                "PINCODE_LOOKUP_FAILED",
                f"Unable to verify serviceability for pincode '{pincode}' right now.",
            ) from exc

        if not (check.valid and check.serviceable):
            raise ActionValidationError(
                "PINCODE_UNSERVICEABLE",
                f"Pincode '{pincode}' is not valid or serviceable for delivery.",
            )
        return {"line1": line1, "landmark": landmark, "city": city, "pincode": pincode}

    async def _validate_business_rules(
        self,
        *,
        shipment: Shipment,
        ndr_event: NDREvent | None,
        conversation: Conversation,
        proposed: ProposedAction,
        operator_approved: bool,
        now_utc: datetime | None,
    ) -> dict[str, Any]:
        atype = proposed.action_type

        if atype != "opt_out":
            # Block if shipment ineligible or NDR closed
            if shipment.status.upper() in _INELIGIBLE_SHIPMENT_STATUSES:
                raise ActionValidationError(
                    "SHIPMENT_INELIGIBLE",
                    f"Shipment {shipment.awb} in status '{shipment.status}' is ineligible for '{atype}'.",
                )
            if ndr_event is not None and ndr_event.status.lower() == "closed":
                raise ActionValidationError(
                    "NDR_CLOSED",
                    f"NDR {ndr_event.ndr_id} is closed and ineligible for '{atype}'.",
                )
            # Never allow automated actions after opt-out
            if self._is_opted_out_globally(shipment) or conversation.state == "opted_out":
                raise ActionValidationError(
                    "CUSTOMER_OPTED_OUT",
                    "Customer has opted out; further automated actions are prohibited.",
                )
            # Pause pending AI actions during human takeover unless operator approves
            if (
                conversation.human_takeover_active or conversation.state == "human_takeover"
            ) and not operator_approved:
                raise ActionValidationError(
                    "HUMAN_TAKEOVER_ACTIVE",
                    "Human takeover is active; operator approval is required to execute actions.",
                )
            # Never write unconfirmed customer actions
            if not proposed.confirmed:
                raise ActionValidationError(
                    "CONFIRMATION_REQUIRED",
                    f"Action '{atype}' requires explicit customer confirmation before TMS write.",
                )

        if atype == "reattempt":
            date_str = str(proposed.payload.get("date") or "").strip()
            slot = str(proposed.payload.get("slot") or "").strip().lower()
            if not date_str or not slot:
                raise ActionValidationError(
                    "MISSING_REATTEMPT_FIELDS", "Reattempt requires both date and slot."
                )
            if slot not in _ALLOWED_SLOTS:
                raise ActionValidationError(
                    "INVALID_SLOT", f"Slot '{slot}' must be morning, afternoon, or evening."
                )
            try:
                validate_reattempt_date(date_str, now_utc=now_utc)
            except ValueError as exc:
                raise ActionValidationError("INVALID_REATTEMPT_DATE", str(exc)) from exc
            return {
                "date": date_str,
                "slot": slot,
                "note": str(proposed.payload.get("note") or ""),
            }

        if atype == "address":
            return await self._validate_address_payload(proposed.payload)

        if atype == "payment_mode":
            mode = str(proposed.payload.get("mode") or "prepaid").strip().lower()
            if mode != "prepaid":
                raise ActionValidationError(
                    "INVALID_PAYMENT_MODE", "Only 'prepaid' payment-mode switch is supported."
                )
            return {"mode": "prepaid"}

        if atype == "rto":
            reason = str(proposed.payload.get("reason") or "").strip()
            if not reason:
                raise ActionValidationError("MISSING_RTO_REASON", "RTO requires a reason.")
            return {"reason": reason}

        if atype == "opt_out":
            return {}

        raise ActionValidationError("UNSUPPORTED_ACTION", f"Unsupported action type: {atype}")

    async def execute_confirmed_action(
        self,
        *,
        awb: str,
        conversation_id: str,
        proposed: ProposedAction,
        ndr_event_id: str | None = None,
        operator_approved: bool = False,
        actor: str = "SYSTEM",
        now_utc: datetime | None = None,
    ) -> OrchestrationResult:
        """Validate, execute, reconcile uncertain writes, update state, and record timeline."""
        shipment = self._db.execute(
            select(Shipment).where(Shipment.awb == awb)
        ).scalar_one_or_none()
        if shipment is None:
            raise ActionValidationError("SHIPMENT_NOT_FOUND", f"Shipment '{awb}' does not exist.")

        conv = self._db.execute(
            select(Conversation).where(Conversation.id == conversation_id)
        ).scalar_one_or_none()
        if conv is None:
            raise ActionValidationError(
                "CONVERSATION_NOT_FOUND", f"Conversation '{conversation_id}' does not exist."
            )

        ndr_event = (
            self._db.execute(select(NDREvent).where(NDREvent.id == ndr_event_id)).scalar_one_or_none()
            if ndr_event_id
            else (
                self._db.execute(
                    select(NDREvent).where(NDREvent.id == conv.ndr_event_id)
                ).scalar_one_or_none()
                if conv.ndr_event_id
                else None
            )
        )
        lang = self._resolve_lang(conv)

        # 1–2. Validate all business & safety rules before persisting or calling TMS
        normalized = await self._validate_business_rules(
            shipment=shipment,
            ndr_event=ndr_event,
            conversation=conv,
            proposed=proposed,
            operator_approved=operator_approved,
            now_utc=now_utc,
        )

        logical_ref = (ndr_event.id if ndr_event else None) or awb
        expected_key = build_idempotency_key(logical_ref, proposed.action_type, normalized)

        # Check duplicate active action with a DIFFERENT payload on same NDR + action_type
        same_key_existing = self._db.execute(
            select(ShipmentAction).where(ShipmentAction.idempotency_key == expected_key)
        ).scalar_one_or_none()

        if same_key_existing is not None:
            # Exact same logical action: never blindly create a new write/key
            if same_key_existing.status == "succeeded":
                reply = _evidence_backed_reply(
                    action_type=proposed.action_type,
                    status="succeeded",
                    lang=lang,
                    tms_response=same_key_existing.tms_response_body,
                )
                return OrchestrationResult(
                    action=same_key_existing,
                    status="succeeded",
                    customer_message=reply,
                    duplicate_reused=True,
                )
            if same_key_existing.status == "unknown":
                reconciled = await self._tms_actions.reconcile_action(same_key_existing.id)
                did_resolve = reconciled.status == "succeeded"
                reply = _evidence_backed_reply(
                    action_type=proposed.action_type,
                    status=reconciled.status,
                    lang=lang,
                    tms_response=reconciled.tms_response_body,
                )
                if did_resolve:
                    self._mark_conversation_resolved(conv, shipment, proposed.action_type)
                return OrchestrationResult(
                    action=reconciled,
                    status=reconciled.status,
                    customer_message=reply,
                    reconciled=did_resolve,
                    duplicate_reused=True,
                )
        elif ndr_event is not None and proposed.action_type != "opt_out":
            conflicting = self._db.execute(
                select(ShipmentAction).where(
                    ShipmentAction.ndr_event_id == ndr_event.id,
                    ShipmentAction.action_type == proposed.action_type,
                    ShipmentAction.status.in_(("pending", "processing", "succeeded", "unknown")),
                )
            ).scalar_one_or_none()
            if conflicting is not None:
                raise DuplicateActionError(
                    "DUPLICATE_ACTION",
                    f"An active '{proposed.action_type}' action already exists for NDR {ndr_event.ndr_id}.",
                )

        # Record ACTION_REQUESTED + TMS_ACTION_STARTED
        self._timeline.record(
            shipment_id=shipment.id,
            awb=shipment.awb,
            event_type=TimelineEventTypes.ACTION_REQUESTED,
            actor=actor,
            source="action_orchestrator",
            dedupe_key=f"action_req:{expected_key}",
            summary=f"Validated action '{proposed.action_type}' requested with idempotency key.",
            metadata={
                "conversation_id": conv.id,
                "action_type": proposed.action_type,
                "idempotency_key": expected_key,
            },
        )
        self._timeline.record(
            shipment_id=shipment.id,
            awb=shipment.awb,
            event_type=TimelineEventTypes.TMS_ACTION_STARTED,
            actor="SYSTEM",
            source="action_orchestrator",
            dedupe_key=f"tms_start:{expected_key}",
            summary=f"TMS write started for '{proposed.action_type}'.",
            metadata={"action_type": proposed.action_type, "idempotency_key": expected_key},
        )
        self._db.commit()

        # 3–6. Persist with idempotency key, mark processing, submit via TMSActionService
        action = await self._tms_actions.execute_action(
            awb=awb,
            action_type=proposed.action_type,
            payload=normalized,
            ndr_event_id=ndr_event.id if ndr_event else None,
            logical_ref=logical_ref,
            now_utc=now_utc,
        )

        # 7. Automatically reconcile unknown/ambiguous outcomes (e.g., lost TMS response)
        reconciled_flag = False
        if action.status == "unknown":
            action = await self._tms_actions.reconcile_action(action.id)
            reconciled_flag = action.status == "succeeded"

        # 8–9. Record terminal/unknown timeline event and update conversation state
        if action.status == "succeeded":
            self._timeline.record(
                shipment_id=shipment.id,
                awb=shipment.awb,
                event_type=TimelineEventTypes.TMS_ACTION_COMPLETED,
                actor="TMS",
                source="action_orchestrator",
                dedupe_key=f"tms_done:{action.id}",
                summary=f"TMS confirmed '{proposed.action_type}' completed.",
                metadata={
                    "action_id": action.id,
                    "action_type": proposed.action_type,
                    "http_status": action.tms_response_code,
                    "reconciled": reconciled_flag,
                },
            )
            self._mark_conversation_resolved(conv, shipment, proposed.action_type)
            self._reminders.cancel_for_conversation(conv.id, "cancelled_resolved")
        elif action.status == "failed":
            self._timeline.record(
                shipment_id=shipment.id,
                awb=shipment.awb,
                event_type=TimelineEventTypes.TMS_ACTION_FAILED,
                actor="TMS",
                source="action_orchestrator",
                dedupe_key=f"tms_fail:{action.id}:{action.attempt_count}",
                summary=f"TMS rejected '{proposed.action_type}' ({action.tms_response_code}).",
                metadata={
                    "action_id": action.id,
                    "action_type": proposed.action_type,
                    "http_status": action.tms_response_code,
                },
            )
            if conv.state == "action_pending":
                # Keep safe non-resolved state on failure
                conv.state = "human_takeover"
                conv.human_takeover_active = True
            self._db.commit()
        else:
            self._timeline.record(
                shipment_id=shipment.id,
                awb=shipment.awb,
                event_type=TimelineEventTypes.TMS_ACTION_UNKNOWN,
                actor="SYSTEM",
                source="action_orchestrator",
                dedupe_key=f"tms_unknown:{action.id}:{action.attempt_count}",
                summary=f"TMS outcome for '{proposed.action_type}' remains unknown; awaiting reconciliation.",
                metadata={
                    "action_id": action.id,
                    "action_type": proposed.action_type,
                    "idempotency_key": action.idempotency_key,
                },
            )
            self._db.commit()

        # 10. Reply strictly backed by TMS evidence
        customer_msg = _evidence_backed_reply(
            action_type=proposed.action_type,
            status=action.status,
            lang=lang,
            tms_response=action.tms_response_body,
        )
        return OrchestrationResult(
            action=action,
            status=action.status,
            customer_message=customer_msg,
            reconciled=reconciled_flag,
        )

    def _mark_conversation_resolved(
        self, conv: Conversation, shipment: Shipment, action_type: str
    ) -> None:
        if conv.state in ("initiated", "awaiting_customer", "intent_identified", "awaiting_details", "awaiting_confirmation"):
            conv.state = validate_transition(conv.state, "action_pending")  # type: ignore[arg-type]
        if conv.state == "action_pending":
            conv.state = validate_transition(conv.state, "resolved")
        conv.resolved_at = conv.resolved_at or datetime.now(timezone.utc)
        outcome_map = {
            "reattempt": "reattempt",
            "address": "address_update",
            "payment_mode": "prepaid",
            "rto": "rto",
            "opt_out": "opt_out",
        }
        conv.resolution_outcome = outcome_map.get(action_type, action_type)
        self._timeline.record(
            shipment_id=shipment.id,
            awb=shipment.awb,
            event_type=TimelineEventTypes.FINAL_OUTCOME,
            actor="SYSTEM",
            source="action_orchestrator",
            dedupe_key=f"final_outcome:{conv.id}:{action_type}",
            summary=f"Conversation resolved with outcome '{conv.resolution_outcome}'.",
            metadata={
                "conversation_id": conv.id,
                "outcome": conv.resolution_outcome,
            },
        )
        self._db.commit()

    async def handle_opt_out(
        self,
        *,
        awb: str,
        conversation_id: str,
        trigger_phrase: str,
    ) -> OrchestrationResult:
        """Immediately suppress future messaging/reminders and sync opt-out to TMS."""
        shipment = self._db.execute(
            select(Shipment).where(Shipment.awb == awb)
        ).scalar_one()
        conv = self._db.execute(
            select(Conversation).where(Conversation.id == conversation_id)
        ).scalar_one()

        # Persist local compliance block FIRST — never reversed even if TMS fails
        shipment.opted_out = True
        opt_row: CustomerOptOut | None = None
        if shipment.customer_phone_hash:
            opt_row = self._db.execute(
                select(CustomerOptOut).where(
                    CustomerOptOut.phone_hash == shipment.customer_phone_hash
                )
            ).scalar_one_or_none()
            if opt_row is None:
                opt_row = CustomerOptOut(
                    phone_hash=shipment.customer_phone_hash,
                    source_conversation_id=conv.id,
                    trigger_phrase=trigger_phrase[:255],
                    tms_synced=False,
                )
                self._db.add(opt_row)

        if conv.state != "opted_out":
            conv.state = validate_transition(conv.state, "opted_out")  # type: ignore[arg-type]
        conv.resolution_outcome = "opt_out"
        conv.resolved_at = conv.resolved_at or datetime.now(timezone.utc)
        self._reminders.cancel_for_conversation(conv.id, "cancelled_optout")
        self._timeline.record(
            shipment_id=shipment.id,
            awb=shipment.awb,
            event_type=TimelineEventTypes.CUSTOMER_OPTED_OUT,
            actor="CUSTOMER",
            source="action_orchestrator",
            dedupe_key=f"customer_opt_out:{conv.id}",
            summary="Customer opted out; automated messaging and reminders halted permanently.",
            metadata={"conversation_id": conv.id},
        )
        self._db.commit()

        result = await self.execute_confirmed_action(
            awb=awb,
            conversation_id=conv.id,
            proposed=ProposedAction(action_type="opt_out", payload={}, confirmed=True),
            actor="SYSTEM",
        )
        if result.status == "succeeded" and opt_row is not None:
            opt_row.tms_synced = True
            self._db.commit()
        return result
