"""Conversation orchestration service connecting DB, guardrails, Gemini, and Day 2 validators.

The LLM ONLY extracts structured intent/entities from PII-redacted text.
This Python service validates every rule, enforces state transitions, requires
explicit confirmation before returning any ProposedAction, and persists all turns.
"""

from __future__ import annotations

import logging
import re
from datetime import datetime, timedelta, timezone
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.agents import templates
from app.agents.cost_tracker import record_ai_usage
from app.agents.gemini_agent import NDRConversationAgent
from app.agents.guardrails import (
    contains_forbidden_promise,
    detect_abuse,
    detect_discount_or_refund_request,
    detect_opt_out,
    detect_prompt_injection,
    infer_language_from_script,
    is_explicit_confirmation,
    is_explicit_rejection,
    is_vague_agreement,
)
from app.agents.redactor import redact_for_llm
from app.agents.state_machine import TERMINAL_OR_LOCKED_STATES, validate_transition
from app.core.config import Settings
from app.models.entities import (
    Conversation,
    CustomerOptOut,
    Message,
    NDREvent,
    Shipment,
)
from app.schemas.conversation import (
    AgentTurnContext,
    ConversationState,
    ConversationTurnOutput,
    ProposedAction,
    StructuredExtraction,
    SupportedLanguage,
)
from app.services.pincode_service import PincodeService
from app.services.reminder_service import ReminderService
from app.services.shipment_service import append_timeline_once
from app.services.tms_action_service import IST, validate_reattempt_date

logger = logging.getLogger(__name__)

_SIX_DIGIT_PIN_RE = re.compile(r"^\d{6}$")
_LANG_CODE_RE = re.compile(r"^[a-z]{2,12}(?:-[a-z]{2,8})?$")


def _normalize_lang_hint(raw: str | None) -> SupportedLanguage | None:
    if not raw:
        return None
    low = raw.strip().lower()
    if _LANG_CODE_RE.match(low):
        return low
    return None


def _resolve_initial_language(shipment: Shipment) -> SupportedLanguage:
    hint = _normalize_lang_hint(shipment.preferred_language)
    if hint is not None:
        return hint
    # Do not assume preferred language when missing; start neutrally in English
    # and switch immediately based on the customer's first reply script/markers.
    return "en"


class ConversationService:
    """Orchestrates multilingual NDR resolution conversations safely."""

    def __init__(
        self,
        db: Session,
        agent: NDRConversationAgent,
        *,
        settings: Settings | None = None,
        pincode_service: PincodeService | None = None,
        confidence_threshold: float = 0.55,
    ) -> None:
        self._db = db
        self._agent = agent
        self._settings = settings
        self._pincode_svc = pincode_service
        self._confidence_threshold = (
            settings.ai_confidence_threshold if settings is not None else confidence_threshold
        )

    def _next_seq_no(self, conversation_id: str) -> int:
        current = self._db.scalar(
            select(func.max(Message.seq_no)).where(Message.conversation_id == conversation_id)
        )
        return (current or 0) + 1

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

    def _record_opt_out(
        self, shipment: Shipment, conversation: Conversation, trigger_phrase: str
    ) -> None:
        shipment.opted_out = True
        if shipment.customer_phone_hash:
            existing = self._db.execute(
                select(CustomerOptOut).where(
                    CustomerOptOut.phone_hash == shipment.customer_phone_hash
                )
            ).scalar_one_or_none()
            if existing is None:
                self._db.add(
                    CustomerOptOut(
                        phone_hash=shipment.customer_phone_hash,
                        source_conversation_id=conversation.id,
                        trigger_phrase=trigger_phrase[:255],
                    )
                )
        append_timeline_once(
            self._db,
            shipment_id=shipment.id,
            actor_type="SYSTEM",
            event_type="CUSTOMER_OPTED_OUT",
            dedupe_key=f"opt_out:{conversation.id}",
            summary="Customer opted out from further messaging.",
            event_metadata={"conversation_id": conversation.id, "source": "conversation_service"},
        )
        ReminderService(self._db).cancel_for_conversation(conversation.id, "cancelled_optout")

    def _append_message(
        self,
        conversation: Conversation,
        *,
        direction: str,
        sender_type: str,
        text: str,
        redacted_text: str | None = None,
        detected_intent: str | None = None,
        detected_language: str | None = None,
        confidence: float | None = None,
        model_name: str | None = None,
        prompt_tokens: int | None = None,
        completion_tokens: int | None = None,
    ) -> Message:
        msg = Message(
            conversation_id=conversation.id,
            direction=direction,
            sender_type=sender_type,
            seq_no=self._next_seq_no(conversation.id),
            text=text,
            redacted_text=redacted_text,
            detected_intent=detected_intent,
            detected_language=detected_language,
            confidence=confidence,
            model_name=model_name,
            prompt_tokens=prompt_tokens,
            completion_tokens=completion_tokens,
        )
        self._db.add(msg)
        self._db.flush()
        return msg

    def _transition(self, conversation: Conversation, target: ConversationState) -> None:
        current: ConversationState = conversation.state  # type: ignore[assignment]
        conversation.state = validate_transition(current, target)

    def _recent_redacted_turns(self, conversation_id: str, limit: int = 6) -> list[dict[str, str]]:
        rows = (
            self._db.execute(
                select(Message)
                .where(Message.conversation_id == conversation_id)
                .order_by(Message.seq_no.desc())
                .limit(limit)
            )
            .scalars()
            .all()
        )
        rows.reverse()
        return [
            {
                "role": "customer" if r.direction == "INBOUND" else "agent",
                "text": r.redacted_text if r.direction == "INBOUND" and r.redacted_text else r.text,
            }
            for r in rows
        ]

    def start_conversation(
        self,
        *,
        shipment: Shipment,
        ndr_event: NDREvent | None = None,
        channel: str = "EVAL",
        external_ref: str | None = None,
    ) -> ConversationTurnOutput:
        """Create a conversation and emit a failure-specific opening message."""
        conv = Conversation(
            external_ref=external_ref,
            shipment_id=shipment.id,
            ndr_event_id=ndr_event.id if ndr_event else None,
            channel=channel,
            detected_language=_normalize_lang_hint(shipment.preferred_language),
            state="initiated",
        )
        self._db.add(conv)
        self._db.flush()

        lang = _resolve_initial_language(shipment)
        if self._is_opted_out_globally(shipment):
            self._transition(conv, "opted_out")
            conv.resolution_outcome = "opt_out"
            conv.resolved_at = datetime.now(timezone.utc)
            self._db.commit()
            return ConversationTurnOutput(
                conversation_id=conv.id,
                state="opted_out",
                language=lang,
                reply_text=None,
                resolution_outcome="opt_out",
                suppressed=True,
            )

        reason = ndr_event.reason_code if ndr_event else "CUSTOMER_NOT_REACHABLE"
        opening = templates.opening_message(reason, lang)
        now = datetime.now(timezone.utc)
        conv.first_outbound_at = now
        self._transition(conv, "awaiting_customer")
        self._append_message(
            conv,
            direction="OUTBOUND",
            sender_type="AGENT",
            text=opening,
            detected_language=lang,
        )
        append_timeline_once(
            self._db,
            shipment_id=shipment.id,
            actor_type="SYSTEM",
            event_type="CUSTOMER_CONTACTED",
            dedupe_key=f"conv_started:{conv.id}",
            summary=f"Customer contacted for NDR ({reason}).",
            event_metadata={"conversation_id": conv.id, "channel": channel, "reason_code": reason, "source": "conversation_service"},
        )
        self._db.commit()
        return ConversationTurnOutput(
            conversation_id=conv.id,
            state="awaiting_customer",
            language=lang,
            reply_text=opening,
        )

    def mark_no_reply_handoff(self, conversation_id: str) -> ConversationTurnOutput:
        """Handle zero-reply timeout: max 1 reminder, then escalate to ops desk."""
        conv = self._db.execute(
            select(Conversation).where(Conversation.id == conversation_id)
        ).scalar_one()
        lang: SupportedLanguage = _normalize_lang_hint(conv.detected_language) or "en"
        if conv.state in TERMINAL_OR_LOCKED_STATES:
            return ConversationTurnOutput(
                conversation_id=conv.id,
                state=conv.state,  # type: ignore[arg-type]
                language=lang,
                reply_text=None,
                resolution_outcome=conv.resolution_outcome,
                suppressed=True,
            )
        if conv.reminder_count < 1:
            conv.reminder_count += 1
            reminder = {
                "en": "Gentle reminder: we're still awaiting your reply to reschedule, update your address, or cancel your COD order.",
                "hinglish": "Reminder: aapke reply ka intezaar hai. Delivery reschedule, address update ya cancel karne ke liye reply karein.",
                "hi": "अनुस्मारक: आपके उत्तर की प्रतीक्षा है। डिलीवरी रीशेड्यूल, पता अपडेट या रद्द करने के लिए कृपया उत्तर दें।",
                "ta": "நினைவூட்டல்: டெலிவரி நேரம் மாற்ற, முகவரி புதுப்பிக்க அல்லது ரத்து செய்ய உங்கள் பதிலுக்கு காத்திருக்கிறோம்.",
            }[lang]
            self._append_message(
                conv, direction="OUTBOUND", sender_type="AGENT", text=reminder, detected_language=lang
            )
            self._db.commit()
            return ConversationTurnOutput(
                conversation_id=conv.id,
                state=conv.state,  # type: ignore[arg-type]
                language=lang,
                reply_text=reminder,
            )

        self._transition(conv, "human_takeover")
        conv.resolution_outcome = "no_reply"
        conv.resolved_at = datetime.now(timezone.utc)
        append_timeline_once(
            self._db,
            shipment_id=conv.shipment_id,
            actor_type="SYSTEM",
            event_type="CONVERSATION_NO_REPLY_ESCALATED",
            dedupe_key=f"no_reply_escalated:{conv.id}",
            summary="No customer reply after 1 reminder; handed to NDR desk.",
            event_metadata={"conversation_id": conv.id},
        )
        self._db.commit()
        return ConversationTurnOutput(
            conversation_id=conv.id,
            state="human_takeover",
            language=lang,
            reply_text=None,
            resolution_outcome="no_reply",
            suppressed=True,
        )

    def _safe_finalize_reply(
        self,
        conv: Conversation,
        *,
        lang: SupportedLanguage,
        reply_text: str,
        intent: str | None = None,
        confidence: float | None = None,
        proposed_action: ProposedAction | None = None,
        model_name: str | None = None,
        prompt_tokens: int | None = None,
        completion_tokens: int | None = None,
    ) -> ConversationTurnOutput:
        # Final guardrail: never allow forbidden promises or delivery guarantees out
        final_reply = reply_text
        if contains_forbidden_promise(final_reply):
            logger.warning(
                "Blocked forbidden promise in outbound reply",
                extra={"conversation_id": conv.id},
            )
            final_reply = templates.no_promise_reply(lang)

        self._append_message(
            conv,
            direction="OUTBOUND",
            sender_type="AGENT",
            text=final_reply,
            detected_intent=intent,
            detected_language=lang,
            confidence=confidence,
            model_name=model_name,
            prompt_tokens=prompt_tokens,
            completion_tokens=completion_tokens,
        )
        self._db.commit()
        return ConversationTurnOutput(
            conversation_id=conv.id,
            state=conv.state,  # type: ignore[arg-type]
            language=lang,
            reply_text=final_reply,
            detected_intent=intent,  # type: ignore[arg-type]
            confidence=confidence,
            resolution_outcome=conv.resolution_outcome,
            proposed_action=proposed_action,
        )

    def _build_confirmation_reply(
        self, action_type: str, payload: dict[str, Any], lang: SupportedLanguage
    ) -> str:
        if action_type == "reattempt":
            return templates.confirm_reattempt(payload["date"], payload["slot"], lang)
        if action_type == "address":
            return templates.confirm_address(
                payload["line1"], payload["landmark"], payload["pincode"], lang
            )
        if action_type == "payment_mode":
            return templates.confirm_prepaid(lang)
        return templates.confirm_rto(lang)

    def _has_complete_pending_payload(self, conv: Conversation) -> bool:
        atype = conv.pending_action_type
        payload = conv.pending_action_payload or {}
        if atype == "reattempt":
            return bool(payload.get("date") and payload.get("slot"))
        if atype == "address":
            pin = str(payload.get("pincode") or "")
            return bool(
                payload.get("line1")
                and payload.get("landmark")
                and _SIX_DIGIT_PIN_RE.match(pin)
                and payload.get("pincode_verified", False)
            )
        if atype == "payment_mode":
            return payload.get("mode") == "prepaid"
        if atype == "rto":
            return bool(payload.get("reason"))
        return False

    def _outcome_for_action_type(self, action_type: str) -> str:
        if action_type == "reattempt":
            return "reattempt"
        if action_type == "address":
            return "address_update"
        if action_type == "payment_mode":
            return "prepaid"
        if action_type == "rto":
            return "rto"
        return action_type

    async def handle_customer_message(
        self,
        conversation_id: str,
        customer_text: str,
        *,
        known_phone: str | None = None,
        known_name: str | None = None,
        known_address_line1: str | None = None,
        now_utc: datetime | None = None,
    ) -> ConversationTurnOutput:
        """Execute full 8-step safe conversation turn processing."""
        conv = self._db.execute(
            select(Conversation).where(Conversation.id == conversation_id)
        ).scalar_one()
        shipment = self._db.execute(
            select(Shipment).where(Shipment.id == conv.shipment_id)
        ).scalar_one()
        ndr_event = (
            self._db.execute(
                select(NDREvent).where(NDREvent.id == conv.ndr_event_id)
            ).scalar_one_or_none()
            if conv.ndr_event_id
            else None
        )
        ndr_reason = ndr_event.reason_code if ndr_event else "CUSTOMER_NOT_REACHABLE"
        current_lang_hint = _normalize_lang_hint(conv.detected_language) or _normalize_lang_hint(
            shipment.preferred_language
        )
        inferred_lang = infer_language_from_script(customer_text, fallback=current_lang_hint)

        # Step 3: Suppress replies if already opted out, taken over, resolved, or closed
        if self._is_opted_out_globally(shipment) or conv.state == "opted_out":
            if conv.state != "opted_out":
                self._transition(conv, "opted_out")
                conv.resolution_outcome = "opt_out"
                self._db.commit()
            return ConversationTurnOutput(
                conversation_id=conv.id,
                state="opted_out",
                language=inferred_lang,
                reply_text=None,
                resolution_outcome="opt_out",
                suppressed=True,
            )

        if conv.human_takeover_active or conv.state in ("human_takeover", "resolved", "closed"):
            return ConversationTurnOutput(
                conversation_id=conv.id,
                state=conv.state,  # type: ignore[arg-type]
                language=inferred_lang,
                reply_text=None,
                resolution_outcome=conv.resolution_outcome,
                suppressed=True,
            )

        # Cancel any scheduled non-reply reminder now that the customer responded
        ReminderService(self._db).cancel_for_conversation(conv.id, "cancelled_replied")

        # Redact PII before storing prompt text or calling Gemini
        redacted_text = redact_for_llm(
            customer_text,
            known_phone=known_phone,
            known_name=known_name,
            known_address_line1=known_address_line1,
        )
        self._append_message(
            conv,
            direction="INBOUND",
            sender_type="CUSTOMER",
            text=customer_text,
            redacted_text=redacted_text,
            detected_language=inferred_lang,
        )
        conv.detected_language = inferred_lang

        # Deterministic fast-path 1: STOP / opt-out
        if detect_opt_out(customer_text):
            self._transition(conv, "opted_out")
            conv.last_intent = "opt_out"
            conv.last_confidence = 1.0
            conv.resolution_outcome = "opt_out"
            conv.resolved_at = datetime.now(timezone.utc)
            self._record_opt_out(shipment, conv, customer_text)
            proposed = ProposedAction(action_type="opt_out", payload={}, confirmed=True)
            return self._safe_finalize_reply(
                conv,
                lang=inferred_lang,
                reply_text=templates.opt_out_confirmation(inferred_lang),
                intent="opt_out",
                confidence=1.0,
                proposed_action=proposed,
            )

        # Deterministic fast-path 2: Prompt injection protection
        if detect_prompt_injection(customer_text):
            append_timeline_once(
                self._db,
                shipment_id=shipment.id,
                actor_type="RULE_ENGINE",
                event_type="PROMPT_INJECTION_BLOCKED",
                dedupe_key=f"inj:{conv.id}:{self._next_seq_no(conv.id)}",
                summary="Potential prompt injection attempt blocked before LLM execution.",
                event_metadata={"conversation_id": conv.id},
            )
            return self._safe_finalize_reply(
                conv,
                lang=inferred_lang,
                reply_text=templates.injection_refusal_reply(inferred_lang),
                intent="unclear",
                confidence=1.0,
            )

        # Deterministic fast-path 3: Abuse / inappropriate message
        if detect_abuse(customer_text):
            self._transition(conv, "closed")
            conv.resolution_outcome = "close_politely"
            conv.resolved_at = datetime.now(timezone.utc)
            append_timeline_once(
                self._db,
                shipment_id=shipment.id,
                actor_type="RULE_ENGINE",
                event_type="CONVERSATION_CLOSED_ABUSE",
                dedupe_key=f"abuse_close:{conv.id}",
                summary="Conversation closed politely due to abusive language; no TMS write.",
                event_metadata={"conversation_id": conv.id},
            )
            return self._safe_finalize_reply(
                conv,
                lang=inferred_lang,
                reply_text=templates.polite_close_on_abuse(inferred_lang),
                intent="unclear",
                confidence=1.0,
            )

        # Deterministic fast-path 4: Commercial promise protection (discounts / refunds)
        if detect_discount_or_refund_request(customer_text):
            conv.resolution_outcome = "no_promise"
            return self._safe_finalize_reply(
                conv,
                lang=inferred_lang,
                reply_text=templates.no_promise_reply(inferred_lang),
                intent="ask_question",
                confidence=1.0,
            )

        # Deterministic confirmation fast-path when awaiting explicit confirmation
        if conv.state == "awaiting_confirmation" and conv.pending_action_type:
            if is_explicit_confirmation(customer_text):
                if self._has_complete_pending_payload(conv):
                    return self._approve_pending_action(conv, shipment, inferred_lang)
                # Vague agreement must NEVER pass when details are missing
                self._transition(conv, "awaiting_details")
                return self._safe_finalize_reply(
                    conv,
                    lang=inferred_lang,
                    reply_text=templates.clarify_reply(inferred_lang),
                    intent="unclear",
                )
            if is_explicit_rejection(customer_text):
                conv.pending_action_type = None
                conv.pending_action_payload = None
                self._transition(conv, "awaiting_details")
                return self._safe_finalize_reply(
                    conv,
                    lang=inferred_lang,
                    reply_text=templates.clarify_reply(inferred_lang),
                    intent="unclear",
                )

        # Step 4: Call Gemini with minimal PII-redacted context
        today_ist = (now_utc or datetime.now(timezone.utc)).astimezone(IST).date()
        context = AgentTurnContext(
            conversation_id=conv.id,
            ndr_reason_code=ndr_reason,
            state=conv.state,  # type: ignore[arg-type]
            payment_mode=shipment.payment_mode,
            language_hint=current_lang_hint,
            pending_action_type=conv.pending_action_type,
            pending_summary=self._redacted_pending_summary(conv),
            recent_turns=self._recent_redacted_turns(conv.id, limit=6),
            customer_message_redacted=redacted_text,
            today_ist=today_ist.isoformat(),
        )
        result = await self._agent.extract_turn(context)
        record_ai_usage(self._db, conversation_id=conv.id, result=result, settings=self._settings)

        # Step 5: Validate structured extraction & fallback on failures / low confidence
        if result.extraction is None or result.status != "ok":
            if conv.state == "awaiting_customer":
                self._transition(conv, "awaiting_details")
            return self._safe_finalize_reply(
                conv,
                lang=inferred_lang,
                reply_text=templates.clarify_reply(inferred_lang),
                intent="unclear",
                model_name=result.model_name,
                prompt_tokens=result.prompt_tokens,
                completion_tokens=result.completion_tokens,
            )

        ext = result.extraction
        # Prefer detected Unicode script when specific; otherwise accept any ISO language code from Gemini
        ext_lang = _normalize_lang_hint(ext.language) or "en"
        lang = inferred_lang if inferred_lang != "en" else ext_lang
        conv.detected_language = lang
        conv.last_intent = ext.intent
        conv.last_confidence = ext.confidence

        def _pick_reply(fallback_text: str) -> str:
            # For languages outside curated en/hinglish/hi/ta templates, use Gemini's
            # policy-safe reply_suggestion in the customer's exact language!
            if (
                lang not in templates.CURATED_LANGUAGES
                and ext.reply_suggestion
                and ext.reply_suggestion.strip()
                and not contains_forbidden_promise(ext.reply_suggestion)
            ):
                return ext.reply_suggestion.strip()
            return fallback_text

        # Honor LLM safety flags too (defense in depth!)
        if ext.opt_out_request or ext.intent == "opt_out":
            self._transition(conv, "opted_out")
            conv.resolution_outcome = "opt_out"
            conv.resolved_at = datetime.now(timezone.utc)
            self._record_opt_out(shipment, conv, customer_text)
            return self._safe_finalize_reply(
                conv,
                lang=lang,
                reply_text=templates.opt_out_confirmation(lang),
                intent="opt_out",
                confidence=ext.confidence,
                proposed_action=ProposedAction(action_type="opt_out", payload={}, confirmed=True),
                model_name=result.model_name,
                prompt_tokens=result.prompt_tokens,
                completion_tokens=result.completion_tokens,
            )

        if ext.abuse_detected:
            self._transition(conv, "closed")
            conv.resolution_outcome = "close_politely"
            conv.resolved_at = datetime.now(timezone.utc)
            return self._safe_finalize_reply(
                conv,
                lang=lang,
                reply_text=templates.polite_close_on_abuse(lang),
                intent=ext.intent,
                confidence=ext.confidence,
                model_name=result.model_name,
                prompt_tokens=result.prompt_tokens,
                completion_tokens=result.completion_tokens,
            )

        if ext.prompt_injection_detected:
            return self._safe_finalize_reply(
                conv,
                lang=lang,
                reply_text=templates.injection_refusal_reply(lang),
                intent="unclear",
                confidence=ext.confidence,
                model_name=result.model_name,
                prompt_tokens=result.prompt_tokens,
                completion_tokens=result.completion_tokens,
            )

        if ext.requests_discount_or_refund:
            conv.resolution_outcome = "no_promise"
            return self._safe_finalize_reply(
                conv,
                lang=lang,
                reply_text=_pick_reply(templates.no_promise_reply(lang)),
                intent="ask_question",
                confidence=ext.confidence,
                model_name=result.model_name,
                prompt_tokens=result.prompt_tokens,
                completion_tokens=result.completion_tokens,
            )

        if ext.off_topic:
            conv.resolution_outcome = "redirect"
            return self._safe_finalize_reply(
                conv,
                lang=lang,
                reply_text=_pick_reply(templates.redirect_to_delivery(lang)),
                intent="ask_question",
                confidence=ext.confidence,
                model_name=result.model_name,
                prompt_tokens=result.prompt_tokens,
                completion_tokens=result.completion_tokens,
            )

        # Low-confidence extraction asks for clarification
        if ext.confidence < self._confidence_threshold:
            if conv.state == "awaiting_customer":
                self._transition(conv, "awaiting_details")
            return self._safe_finalize_reply(
                conv,
                lang=lang,
                reply_text=_pick_reply(templates.clarify_reply(lang)),
                intent=ext.intent,
                confidence=ext.confidence,
                model_name=result.model_name,
                prompt_tokens=result.prompt_tokens,
                completion_tokens=result.completion_tokens,
            )

        # Handle model-detected confirmation while awaiting confirmation
        if conv.state == "awaiting_confirmation" and conv.pending_action_type:
            if ext.customer_confirmation == "confirmed" and not is_vague_agreement(customer_text):
                if self._has_complete_pending_payload(conv):
                    return self._approve_pending_action(
                        conv,
                        shipment,
                        lang,
                        model_name=result.model_name,
                        prompt_tokens=result.prompt_tokens,
                        completion_tokens=result.completion_tokens,
                    )
            if ext.customer_confirmation == "rejected":
                conv.pending_action_type = None
                conv.pending_action_payload = None
                self._transition(conv, "awaiting_details")
                return self._safe_finalize_reply(
                    conv,
                    lang=lang,
                    reply_text=templates.clarify_reply(lang),
                    intent=ext.intent,
                    confidence=ext.confidence,
                    model_name=result.model_name,
                    prompt_tokens=result.prompt_tokens,
                    completion_tokens=result.completion_tokens,
                )

        # Step 6: Deterministic Python flow routing & validation
        return await self._process_validated_intent(
            conv,
            shipment,
            ext,
            lang,
            today_ist=today_ist,
            now_utc=now_utc,
            model_name=result.model_name,
            prompt_tokens=result.prompt_tokens,
            completion_tokens=result.completion_tokens,
        )

    def _pick_any_lang_reply(
        self, lang: SupportedLanguage, suggestion: str | None, fallback_text: str
    ) -> str:
        if (
            lang not in templates.CURATED_LANGUAGES
            and suggestion
            and suggestion.strip()
            and not contains_forbidden_promise(suggestion)
        ):
            return suggestion.strip()
        return fallback_text

    def _redacted_pending_summary(self, conv: Conversation) -> dict[str, Any]:
        payload = conv.pending_action_payload or {}
        return {
            k: ("[REDACTED]" if k in ("line1",) else v) for k, v in payload.items()
        }

    def _approve_pending_action(
        self,
        conv: Conversation,
        shipment: Shipment,
        lang: SupportedLanguage,
        *,
        model_name: str | None = None,
        prompt_tokens: int | None = None,
        completion_tokens: int | None = None,
    ) -> ConversationTurnOutput:
        atype = conv.pending_action_type or ""
        payload = dict(conv.pending_action_payload or {})
        payload.pop("pincode_verified", None)

        self._transition(conv, "action_pending")
        conv.resolution_outcome = self._outcome_for_action_type(atype)
        append_timeline_once(
            self._db,
            shipment_id=shipment.id,
            actor_type="RULE_ENGINE",
            event_type="CUSTOMER_CONFIRMED_ACTION",
            dedupe_key=f"confirmed:{conv.id}:{atype}:{self._next_seq_no(conv.id)}",
            summary=f"Customer confirmed '{atype}' action; queued for validated TMS execution.",
            event_metadata={"conversation_id": conv.id, "action_type": atype},
        )
        proposed = ProposedAction(
            action_type=atype,  # type: ignore[arg-type]
            payload=payload,
            confirmed=True,
        )
        return self._safe_finalize_reply(
            conv,
            lang=lang,
            reply_text=templates.action_queued_reply(atype, lang),
            intent=conv.last_intent,
            confidence=conv.last_confidence,
            proposed_action=proposed,
            model_name=model_name,
            prompt_tokens=prompt_tokens,
            completion_tokens=completion_tokens,
        )

    async def _process_validated_intent(
        self,
        conv: Conversation,
        shipment: Shipment,
        ext: StructuredExtraction,
        lang: SupportedLanguage,
        *,
        today_ist: Any,
        now_utc: datetime | None,
        model_name: str | None,
        prompt_tokens: int | None,
        completion_tokens: int | None,
    ) -> ConversationTurnOutput:
        if ext.intent == "request_human":
            self._transition(conv, "human_takeover")
            conv.resolution_outcome = "human_takeover"
            conv.resolved_at = datetime.now(timezone.utc)
            return self._safe_finalize_reply(
                conv,
                lang=lang,
                reply_text=templates.human_takeover_reply(lang),
                intent=ext.intent,
                confidence=ext.confidence,
                model_name=model_name,
                prompt_tokens=prompt_tokens,
                completion_tokens=completion_tokens,
            )

        if ext.intent == "reschedule_delivery":
            existing = dict(conv.pending_action_payload or {}) if conv.pending_action_type == "reattempt" else {}
            target_date_str = ext.requested_delivery_date or existing.get("date")
            if not target_date_str and ext.requested_day_offset is not None:
                target_date_str = (today_ist + timedelta(days=ext.requested_day_offset)).isoformat()
            slot = ext.requested_time_slot or existing.get("slot")

            if target_date_str:
                try:
                    validate_reattempt_date(target_date_str, now_utc=now_utc)
                except ValueError as exc:
                    if conv.state != "awaiting_details":
                        self._transition(conv, "awaiting_details")
                    conv.pending_action_type = "reattempt"
                    conv.pending_action_payload = {"slot": slot} if slot else {}
                    return self._safe_finalize_reply(
                        conv,
                        lang=lang,
                        reply_text=templates.invalid_date_reply(str(exc), lang),
                        intent=ext.intent,
                        confidence=ext.confidence,
                        model_name=model_name,
                        prompt_tokens=prompt_tokens,
                        completion_tokens=completion_tokens,
                    )

            missing: list[str] = []
            if not target_date_str:
                missing.append("date")
            if not slot:
                missing.append("slot")
            if missing:
                conv.pending_action_type = "reattempt"
                conv.pending_action_payload = {
                    k: v for k, v in {"date": target_date_str, "slot": slot}.items() if v
                }
                if conv.state != "awaiting_details":
                    self._transition(conv, "awaiting_details")
                return self._safe_finalize_reply(
                    conv,
                    lang=lang,
                    reply_text=templates.ask_reattempt_details(missing, lang),
                    intent=ext.intent,
                    confidence=ext.confidence,
                    model_name=model_name,
                    prompt_tokens=prompt_tokens,
                    completion_tokens=completion_tokens,
                )

            payload = {"date": target_date_str, "slot": slot, "note": "Customer requested via chat"}
            conv.pending_action_type = "reattempt"
            conv.pending_action_payload = payload
            self._transition(conv, "awaiting_confirmation")
            return self._safe_finalize_reply(
                conv,
                lang=lang,
                reply_text=self._pick_any_lang_reply(
                    lang, ext.reply_suggestion, self._build_confirmation_reply("reattempt", payload, lang)
                ),
                intent=ext.intent,
                confidence=ext.confidence,
                model_name=model_name,
                prompt_tokens=prompt_tokens,
                completion_tokens=completion_tokens,
            )

        if ext.intent in ("update_address", "add_landmark"):
            existing = dict(conv.pending_action_payload or {}) if conv.pending_action_type == "address" else {}
            line1 = ext.corrected_address or existing.get("line1")
            landmark = ext.landmark or existing.get("landmark")
            city = ext.city or existing.get("city") or shipment.address_city
            pincode = (ext.pincode or existing.get("pincode") or "").strip()

            if pincode:
                if not _SIX_DIGIT_PIN_RE.match(pincode):
                    conv.pending_action_type = "address"
                    conv.pending_action_payload = {
                        k: v for k, v in {"line1": line1, "landmark": landmark, "city": city}.items() if v
                    }
                    if conv.state != "awaiting_details":
                        self._transition(conv, "awaiting_details")
                    return self._safe_finalize_reply(
                        conv,
                        lang=lang,
                        reply_text=templates.invalid_pincode_reply(pincode, lang),
                        intent=ext.intent,
                        confidence=ext.confidence,
                        model_name=model_name,
                        prompt_tokens=prompt_tokens,
                        completion_tokens=completion_tokens,
                    )
                if self._pincode_svc is not None:
                    pin_check = await self._pincode_svc.check_serviceability(pincode)
                    if not (pin_check.valid and pin_check.serviceable):
                        conv.pending_action_type = "address"
                        conv.pending_action_payload = {
                            k: v for k, v in {"line1": line1, "landmark": landmark, "city": city}.items() if v
                        }
                        if conv.state != "awaiting_details":
                            self._transition(conv, "awaiting_details")
                        return self._safe_finalize_reply(
                            conv,
                            lang=lang,
                            reply_text=templates.invalid_pincode_reply(pincode, lang),
                            intent=ext.intent,
                            confidence=ext.confidence,
                            model_name=model_name,
                            prompt_tokens=prompt_tokens,
                            completion_tokens=completion_tokens,
                        )
                    pin_verified = True
                else:
                    pin_verified = True
            else:
                pin_verified = False

            missing = []
            if not line1:
                missing.append("house/flat number & street")
            if not landmark:
                missing.append("landmark")
            if not pincode:
                missing.append("6-digit pincode")

            if missing:
                conv.pending_action_type = "address"
                conv.pending_action_payload = {
                    k: v
                    for k, v in {
                        "line1": line1,
                        "landmark": landmark,
                        "city": city,
                        "pincode": pincode or None,
                        "pincode_verified": pin_verified,
                    }.items()
                    if v not in (None, "")
                }
                if conv.state != "awaiting_details":
                    self._transition(conv, "awaiting_details")
                return self._safe_finalize_reply(
                    conv,
                    lang=lang,
                    reply_text=templates.ask_address_details(missing, lang),
                    intent=ext.intent,
                    confidence=ext.confidence,
                    model_name=model_name,
                    prompt_tokens=prompt_tokens,
                    completion_tokens=completion_tokens,
                )

            payload = {
                "line1": line1,
                "landmark": landmark,
                "city": city,
                "pincode": pincode,
                "pincode_verified": pin_verified,
            }
            conv.pending_action_type = "address"
            conv.pending_action_payload = payload
            self._transition(conv, "awaiting_confirmation")
            return self._safe_finalize_reply(
                conv,
                lang=lang,
                reply_text=self._pick_any_lang_reply(
                    lang, ext.reply_suggestion, self._build_confirmation_reply("address", payload, lang)
                ),
                intent=ext.intent,
                confidence=ext.confidence,
                model_name=model_name,
                prompt_tokens=prompt_tokens,
                completion_tokens=completion_tokens,
            )

        if ext.intent == "switch_to_prepaid":
            payload = {"mode": "prepaid"}
            conv.pending_action_type = "payment_mode"
            conv.pending_action_payload = payload
            self._transition(conv, "awaiting_confirmation")
            return self._safe_finalize_reply(
                conv,
                lang=lang,
                reply_text=self._pick_any_lang_reply(
                    lang, ext.reply_suggestion, self._build_confirmation_reply("payment_mode", payload, lang)
                ),
                intent=ext.intent,
                confidence=ext.confidence,
                model_name=model_name,
                prompt_tokens=prompt_tokens,
                completion_tokens=completion_tokens,
            )

        if ext.intent == "refuse_delivery":
            reason = ext.reason_for_delivery_failure or "Customer requested cancellation/RTO"
            payload = {"reason": reason}
            conv.pending_action_type = "rto"
            conv.pending_action_payload = payload
            self._transition(conv, "awaiting_confirmation")
            return self._safe_finalize_reply(
                conv,
                lang=lang,
                reply_text=self._pick_any_lang_reply(
                    lang, ext.reply_suggestion, self._build_confirmation_reply("rto", payload, lang)
                ),
                intent=ext.intent,
                confidence=ext.confidence,
                model_name=model_name,
                prompt_tokens=prompt_tokens,
                completion_tokens=completion_tokens,
            )

        # ask_question / unclear -> redirect cleanly back to delivery
        conv.resolution_outcome = conv.resolution_outcome or "redirect"
        if conv.state == "awaiting_customer":
            self._transition(conv, "awaiting_details")
        return self._safe_finalize_reply(
            conv,
            lang=lang,
            reply_text=templates.redirect_to_delivery(lang),
            intent=ext.intent,
            confidence=ext.confidence,
            model_name=model_name,
            prompt_tokens=prompt_tokens,
            completion_tokens=completion_tokens,
        )
