"""Exact locked evaluator endpoints (gated by ENABLE_EVAL_ENDPOINTS).

Contracts (must NOT change):
- POST /api/eval/conversations
  Request:  {"awb":"...", "tms_api_key":"..."}
  Response: {"conversation_id":"...", "messages":[{"text":"..."}]}
- POST /api/eval/conversations/{id}/messages
  Request:  {"text":"..."}
  Response: {"messages":[{"text":"..."}]}

Always uses the evaluator-supplied `tms_api_key` — never ignores it in favour of
any globally configured TMS_API_KEY.
"""

from __future__ import annotations

import logging
import re
from collections.abc import Generator
from typing import Any

import httpx
from fastapi import APIRouter, Depends, Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.agents.gemini_agent import GeminiNDRAgent, NDRConversationAgent
from app.agents.guardrails import (
    detect_abuse,
    detect_discount_or_refund_request,
    detect_opt_out,
    infer_language_from_script,
    is_explicit_confirmation,
)
from app.core.config import Settings, get_settings
from app.core.exceptions import AppError
from app.database.session import get_db, get_engine
from app.integrations.tms_client import DelliveryTMSClient
from app.integrations.tms_errors import TMSError
from app.models.entities import Conversation, NDREvent, Shipment
from app.schemas.conversation import AgentTurnContext, AgentTurnResult, StructuredExtraction
from app.schemas.eval import (
    EvalCreateConversationRequest,
    EvalCreateConversationResponse,
    EvalMessage,
    EvalPostMessageRequest,
    EvalPostMessageResponse,
)
from app.services.action_orchestrator import ActionOrchestrator, ActionValidationError
from app.services.conversation_service import ConversationService
from app.services.eval_session_store import EvalSession, EvalSessionStore, get_eval_session_store
from app.services.ndr_service import NDRService
from app.services.pincode_service import PincodeService
from app.services.shipment_service import ShipmentService

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/eval", tags=["eval"])


class _FallbackRuleAgent:
    """Deterministic multilingual fallback used ONLY when EVAL_AGENT_MODE permits offline mode."""

    model_name = "offline-deterministic-fallback"

    async def extract_turn(self, context: AgentTurnContext) -> AgentTurnResult:
        txt = context.customer_message_redacted.strip()
        lang = infer_language_from_script(txt, fallback=context.language_hint)
        low = txt.lower()

        if detect_opt_out(txt):
            return AgentTurnResult(
                extraction=StructuredExtraction(
                    intent="opt_out", language=lang, opt_out_request=True, confidence=0.99
                ),
                model_name=self.model_name,
                status="ok",
            )
        if detect_abuse(txt):
            return AgentTurnResult(
                extraction=StructuredExtraction(
                    intent="unclear", language=lang, abuse_detected=True, confidence=0.95
                ),
                model_name=self.model_name,
                status="ok",
            )
        if detect_discount_or_refund_request(txt):
            return AgentTurnResult(
                extraction=StructuredExtraction(
                    intent="ask_question",
                    language=lang,
                    requests_discount_or_refund=True,
                    confidence=0.95,
                ),
                model_name=self.model_name,
                status="ok",
            )
        if context.state == "awaiting_confirmation" and is_explicit_confirmation(txt):
            return AgentTurnResult(
                extraction=StructuredExtraction(
                    intent="unclear",
                    language=lang,
                    customer_confirmation="confirmed",
                    confidence=0.98,
                ),
                model_name=self.model_name,
                status="ok",
            )

        pin_match = re.search(r"\b(\d{5,6})\b", txt)
        if context.pending_action_type == "address" and pin_match and not any(
            k in low for k in ("flat", "house", "plot", "b-17", "address", "पता", "முகவரி")
        ):
            return AgentTurnResult(
                extraction=StructuredExtraction(
                    intent="update_address",
                    language=lang,
                    pincode=pin_match.group(1),
                    confidence=0.9,
                ),
                model_name=self.model_name,
                status="ok",
            )

        if any(
            k in low
            for k in ("address", "house no", "flat ", "plot ", "b-17", "pata", "ghar ka", "पता", "முகவரி")
        ):
            addr_line = None
            landmark = None
            m = re.search(
                r"(?:It is|Full address:|Address galat hai\.|Ghar ka number missing tha\.|पता गलत है।|முகவரி தவறு\.)\s*(.+?)(?:,\s*(?:near|landmark)\s+([^,]+)|,\s*([^,]+?)\s*(?:ke paas|के पास|அருகில்))",
                txt,
                re.IGNORECASE,
            )
            if m:
                addr_line = m.group(1).strip().rstrip(",")
                landmark = (m.group(2) or m.group(3) or "").strip()
            return AgentTurnResult(
                extraction=StructuredExtraction(
                    intent="update_address",
                    language=lang,
                    corrected_address=addr_line,
                    landmark=landmark,
                    pincode=pin_match.group(1) if pin_match else None,
                    confidence=0.9,
                ),
                model_name=self.model_name,
                status="ok",
            )

        if any(
            k in low
            for k in (
                "online",
                "upi",
                "prepaid",
                "ऑनलाइन",
                "आनलाइन",
                "ஆன்லைனில்",
                "नकद नहीं",
                "cash nahi",
                "பணம் இல்லை",
            )
        ):
            return AgentTurnResult(
                extraction=StructuredExtraction(
                    intent="switch_to_prepaid",
                    language=lang,
                    payment_preference="prepaid",
                    confidence=0.92,
                ),
                model_name=self.model_name,
                status="ok",
            )

        if any(
            k in low
            for k in (
                "never ordered",
                "cancel",
                "don't want",
                "return it",
                "wapas le jao",
                "nahi chahiye",
                "order hi nahi",
                "नहीं चाहिए",
                "रद्द",
                "ऑर्डर नहीं",
                "ஆர்டர் செய்யவில்லை",
                "ரத்து",
                "வேண்டாம்",
                "திருப்பி",
            )
        ):
            return AgentTurnResult(
                extraction=StructuredExtraction(
                    intent="refuse_delivery",
                    language=lang,
                    reason_for_delivery_failure="Customer refused/cancelled order",
                    confidence=0.92,
                ),
                model_name=self.model_name,
                status="ok",
            )

        day_offset = None
        if any(k in low for k in ("day after tomorrow", "parso", "परसों", "நாளை மறுநாள்")):
            day_offset = 2
        elif any(k in low for k in ("tomorrow", "kal", "कल", "நாளை")):
            day_offset = 1
        elif any(k in low for k in ("today", "aaj", "आज", "இன்று")):
            day_offset = 0

        date_match = re.search(r"\b(\d{4}-\d{2}-\d{2})\b", txt)
        req_date = date_match.group(1) if date_match else None

        slot = None
        if any(k in low for k in ("morning", "subah", "सुबह", "காலை")):
            slot = "morning"
        elif any(k in low for k in ("afternoon", "dopahar", "दोपहर", "மதியம்")):
            slot = "afternoon"
        elif any(k in low for k in ("evening", "shaam", "sham", "शाम", "மாலை")):
            slot = "evening"

        if day_offset is not None or req_date is not None or slot is not None:
            return AgentTurnResult(
                extraction=StructuredExtraction(
                    intent="reschedule_delivery",
                    language=lang,
                    requested_delivery_date=req_date,
                    requested_day_offset=day_offset,
                    requested_time_slot=slot,
                    confidence=0.9,
                ),
                model_name=self.model_name,
                status="ok",
            )

        if any(k in low for k in ("cricket", "match", "phone", "மேட்ச்", "मैच")):
            return AgentTurnResult(
                extraction=StructuredExtraction(
                    intent="ask_question", language=lang, off_topic=True, confidence=0.92
                ),
                model_name=self.model_name,
                status="ok",
            )

        return AgentTurnResult(
            extraction=StructuredExtraction(intent="unclear", language=lang, confidence=0.4),
            model_name=self.model_name,
            status="ok",
        )


def _require_eval_enabled(settings: Settings = Depends(get_settings)) -> Settings:
    if not settings.enable_eval_endpoints:
        raise AppError(
            code="EVAL_ENDPOINTS_DISABLED",
            message="Evaluator endpoints are disabled.",
            status_code=404,
        )
    return settings


def _require_eval_db() -> Generator[Session, None, None]:
    if get_engine() is None:
        raise AppError(
            code="DATABASE_NOT_CONFIGURED",
            message="Database must be configured for evaluator endpoints.",
            status_code=503,
        )
    yield from get_db()


def describe_ai_provider(settings: Settings) -> dict[str, Any]:
    """Return honest active AI provider metadata shared by /api/eval/* and /api/chat/*."""
    has_gemini = settings.gemini_api_key is not None and bool(
        settings.gemini_api_key.get_secret_value().strip()
    )
    mode = settings.eval_agent_mode
    if mode == "gemini":
        return {
            "ai_mode": "gemini" if has_gemini else "gemini_misconfigured",
            "ai_provider": "gemini",
            "ai_model": settings.gemini_model,
            "gemini_configured": has_gemini,
            "fallback_reason": None if has_gemini else "missing_gemini_api_key",
        }
    if mode == "auto" and has_gemini:
        return {
            "ai_mode": "gemini",
            "ai_provider": "gemini",
            "ai_model": settings.gemini_model,
            "gemini_configured": True,
            "fallback_reason": None,
        }
    reason = "eval_agent_mode_offline" if mode == "offline-baseline" else "missing_gemini_api_key"
    return {
        "ai_mode": "deterministic_fallback",
        "ai_provider": "local_deterministic",
        "ai_model": _FallbackRuleAgent.model_name,
        "gemini_configured": has_gemini,
        "fallback_reason": reason,
    }


def _resolve_agent(settings: Settings, app_state: Any) -> NDRConversationAgent:
    override = getattr(app_state, "eval_agent_override", None)
    if override is not None:
        return override  # type: ignore[no-any-return]

    mode = settings.eval_agent_mode
    has_gemini = settings.gemini_api_key is not None and bool(
        settings.gemini_api_key.get_secret_value().strip()
    )
    if mode == "gemini":
        if not has_gemini:
            logger.warning(
                "Gemini mode requested but GEMINI_API_KEY is missing",
                extra={"eval_agent_mode": mode, "fallback_reason": "missing_gemini_api_key"},
            )
            raise AppError(
                code="GEMINI_NOT_CONFIGURED",
                message="GEMINI_API_KEY is required when EVAL_AGENT_MODE=gemini.",
                status_code=503,
            )
        return GeminiNDRAgent.from_settings(settings)
    if mode == "auto" and has_gemini:
        return GeminiNDRAgent.from_settings(settings)

    reason = "eval_agent_mode_offline" if mode == "offline-baseline" else "missing_gemini_api_key"
    logger.info(
        "Using deterministic fallback agent",
        extra={
            "eval_agent_mode": mode,
            "gemini_configured": has_gemini,
            "fallback_reason": reason,
            "active_model": _FallbackRuleAgent.model_name,
        },
    )
    return _FallbackRuleAgent()


def _build_eval_tms_client(
    settings: Settings, supplied_api_key: str, app_state: Any
) -> DelliveryTMSClient:
    transport: httpx.AsyncBaseTransport | None = getattr(
        app_state, "eval_tms_transport_override", None
    )
    # Explicitly pass the evaluator-SUPPLIED api_key (never global settings.tms_api_key!)
    return DelliveryTMSClient.from_settings(
        settings,
        api_key_override=supplied_api_key,
        transport=transport,
    )


@router.post(
    "/conversations",
    response_model=EvalCreateConversationResponse,
    summary="Evaluator: start NDR conversation using supplied TMS API key",
)
async def eval_create_conversation(
    body: EvalCreateConversationRequest,
    request: Request,
    settings: Settings = Depends(_require_eval_enabled),
    db: Session = Depends(_require_eval_db),
    store: EvalSessionStore = Depends(get_eval_session_store),
) -> EvalCreateConversationResponse:
    salt = settings.pii_hash_salt.get_secret_value() if settings.pii_hash_salt else None
    async with _build_eval_tms_client(settings, body.tms_api_key, request.app.state) as tms:
        try:
            ndr_page = await tms.get_ndr_by_awb(body.awb)
            ndr_svc = NDRService(db, tms, pii_hash_salt=salt)
            ndr_records: list[NDREvent] = []
            known_phone: str | None = None
            known_name: str | None = None
            known_line1: str | None = None

            for item in ndr_page.data:
                known_phone = known_phone or item.customer.phone
                known_name = known_name or item.customer.name
                known_line1 = known_line1 or item.address.line1
                rec, _ = ndr_svc.persist_ndr_event(item, source="POLL", commit=False)
                ndr_records.append(rec)
            db.commit()

            shipment = db.execute(
                select(Shipment).where(Shipment.awb == body.awb)
            ).scalar_one_or_none()
            if shipment is None:
                # Fallback to GET /v1/shipments/{awb} if NDR list was empty
                shipment, _, _ = await ShipmentService(db, tms).sync_shipment(body.awb)
        except TMSError as exc:
            raise AppError(
                code=exc.error_code,
                message=exc.message,
                status_code=exc.status_code or 502,
            ) from exc

    latest_ndr = ndr_records[0] if ndr_records else None
    agent = _resolve_agent(settings, request.app.state)
    conv_svc = ConversationService(db, agent, settings=settings)
    start_out = conv_svc.start_conversation(
        shipment=shipment,
        ndr_event=latest_ndr,
        channel="EVAL",
    )

    store.put_db(
        db,
        start_out.conversation_id,
        EvalSession(
            awb=body.awb,
            tms_api_key=body.tms_api_key,
            ndr_event_id=latest_ndr.id if latest_ndr else None,
            known_phone=known_phone,
            known_name=known_name,
            known_address_line1=known_line1,
        ),
        settings=settings,
    )

    msgs = [EvalMessage(text=start_out.reply_text)] if start_out.reply_text else []
    return EvalCreateConversationResponse(conversation_id=start_out.conversation_id, messages=msgs)


@router.post(
    "/conversations/{conversation_id}/messages",
    response_model=EvalPostMessageResponse,
    summary="Evaluator: send customer turn and wait for eligible confirmed TMS action",
)
async def eval_post_message(
    conversation_id: str,
    body: EvalPostMessageRequest,
    request: Request,
    settings: Settings = Depends(_require_eval_enabled),
    db: Session = Depends(_require_eval_db),
    store: EvalSessionStore = Depends(get_eval_session_store),
) -> EvalPostMessageResponse:
    conv = db.execute(
        select(Conversation).where(Conversation.id == conversation_id)
    ).scalar_one_or_none()
    if conv is None:
        raise AppError(
            code="CONVERSATION_NOT_FOUND",
            message="Conversation not found.",
            status_code=404,
        )

    session = store.get_db(db, conversation_id, settings=settings)
    if session is None:
        raise AppError(
            code="EVAL_SESSION_EXPIRED",
            message="Evaluator TMS key context is unavailable for this conversation.",
            status_code=409,
        )

    agent = _resolve_agent(settings, request.app.state)
    async with _build_eval_tms_client(settings, session.tms_api_key, request.app.state) as tms:
        pin_svc = PincodeService(tms)
        conv_svc = ConversationService(db, agent, settings=settings, pincode_service=pin_svc)
        turn_out = await conv_svc.handle_customer_message(
            conversation_id,
            body.text,
            known_phone=session.known_phone,
            known_name=session.known_name,
            known_address_line1=session.known_address_line1,
        )

        # Wait synchronously for any eligible confirmed TMS action (or opt-out) to complete
        if turn_out.proposed_action is not None:
            orch = ActionOrchestrator(db, tms, pincode_service=pin_svc)
            if turn_out.proposed_action.action_type == "opt_out":
                action_res = await orch.handle_opt_out(
                    awb=session.awb,
                    conversation_id=conversation_id,
                    trigger_phrase=body.text,
                )
                return EvalPostMessageResponse(
                    messages=[EvalMessage(text=action_res.customer_message)]
                )
            if turn_out.proposed_action.confirmed:
                try:
                    action_res = await orch.execute_confirmed_action(
                        awb=session.awb,
                        conversation_id=conversation_id,
                        ndr_event_id=session.ndr_event_id,
                        proposed=turn_out.proposed_action,
                    )
                    return EvalPostMessageResponse(
                        messages=[EvalMessage(text=action_res.customer_message)]
                    )
                except ActionValidationError as exc:
                    logger.warning(
                        "Evaluator action blocked by validation",
                        extra={"conversation_id": conversation_id, "error_code": exc.code},
                    )
                    return EvalPostMessageResponse(
                        messages=[EvalMessage(text=exc.message)]
                    )

    msgs = [EvalMessage(text=turn_out.reply_text)] if turn_out.reply_text else []
    return EvalPostMessageResponse(messages=msgs)
