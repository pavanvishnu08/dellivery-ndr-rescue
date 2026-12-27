"""Public customer-facing web chat endpoints (`/api/chat/*`).

Security:
- Uses backend-only `TMS_API_KEY` and `GEMINI_API_KEY`; NEVER accepts or exposes credentials.
- Reuses the exact same `ConversationService`, `_resolve_agent`, `ActionOrchestrator`,
  `ReminderService`, and `PincodeService` as the locked evaluator endpoints.
- Scoped strictly to `channel == "WEB_CHAT"` so customers cannot access Eval/Ops conversations.
- All conversations appear live in the Ops Console (`/api/ops/*`).
"""

from __future__ import annotations

import logging
from collections.abc import Generator

import httpx
from fastapi import APIRouter, Depends, Request
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.routes.eval import _resolve_agent
from app.core.config import Settings, get_settings
from app.core.exceptions import AppError
from app.database.session import get_db, get_engine
from app.integrations.tms_client import DelliveryTMSClient
from app.integrations.tms_errors import TMSError
from app.models.entities import Conversation, Message, NDREvent, Shipment
from app.schemas.chat import (
    ChatMessageDTO,
    ChatPostMessageRequest,
    ChatSessionResponse,
    ChatSessionStartRequest,
)
from app.services.action_orchestrator import ActionOrchestrator, ActionValidationError
from app.services.conversation_service import ConversationService
from app.services.ndr_service import NDRService
from app.services.pincode_service import PincodeService
from app.services.reminder_service import ReminderService
from app.services.shipment_service import ShipmentService

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/chat", tags=["customer-chat"])


def _require_db() -> Generator[Session, None, None]:
    if get_engine() is None:
        raise AppError(
            code="DATABASE_NOT_CONFIGURED",
            message="Chat service database is not configured.",
            status_code=503,
        )
    yield from get_db()


def _build_backend_tms_client(
    settings: Settings, request: Request
) -> DelliveryTMSClient | None:
    transport: httpx.AsyncBaseTransport | None = getattr(
        request.app.state, "chat_tms_transport_override", None
    )
    has_key = settings.tms_api_key is not None and bool(settings.tms_api_key.get_secret_value().strip())
    if not has_key and transport is None:
        return None
    return DelliveryTMSClient.from_settings(settings, transport=transport)


def _serialize_session(db: Session, conv: Conversation, shipment: Shipment) -> ChatSessionResponse:
    rows = (
        db.execute(
            select(Message)
            .where(Message.conversation_id == conv.id)
            .order_by(Message.seq_no.asc())
        )
        .scalars()
        .all()
    )
    return ChatSessionResponse(
        conversation_id=conv.id,
        awb=shipment.awb,
        state=conv.state,
        detected_language=conv.detected_language,
        opted_out=bool(shipment.opted_out or conv.state == "opted_out"),
        human_takeover_active=bool(conv.human_takeover_active or conv.state == "human_takeover"),
        resolution_outcome=conv.resolution_outcome,
        messages=[
            ChatMessageDTO(
                id=m.id,
                direction=m.direction,
                sender_type=m.sender_type,
                text=m.text,
                created_at=m.created_at,
            )
            for m in rows
        ],
    )


def _load_web_chat(db: Session, conversation_id: str) -> tuple[Conversation, Shipment]:
    conv = db.execute(
        select(Conversation).where(
            Conversation.id == conversation_id,
            Conversation.channel == "WEB_CHAT",
        )
    ).scalar_one_or_none()
    if conv is None:
        raise AppError(
            code="CHAT_SESSION_NOT_FOUND",
            message="Chat session not found.",
            status_code=404,
        )
    shipment = db.execute(
        select(Shipment).where(Shipment.id == conv.shipment_id)
    ).scalar_one()
    return conv, shipment


@router.post(
    "/sessions",
    response_model=ChatSessionResponse,
    summary="Start or resume a customer web chat session by AWB",
)
async def start_customer_chat(
    body: ChatSessionStartRequest,
    request: Request,
    settings: Settings = Depends(get_settings),
    db: Session = Depends(_require_db),
) -> ChatSessionResponse:
    awb = body.awb.strip()
    shipment = db.execute(select(Shipment).where(Shipment.awb == awb)).scalar_one_or_none()
    latest_ndr = (
        db.execute(
            select(NDREvent)
            .where(NDREvent.shipment_id == shipment.id)
            .order_by(NDREvent.attempt_no.desc())
            .limit(1)
        ).scalar_one_or_none()
        if shipment
        else None
    )

    if shipment is None:
        client = _build_backend_tms_client(settings, request)
        if client is None:
            raise AppError(
                code="SHIPMENT_NOT_FOUND",
                message="Shipment was not found.",
                status_code=404,
            )
        salt = settings.pii_hash_salt.get_secret_value() if settings.pii_hash_salt else None
        async with client as tms:
            try:
                ndr_page = await tms.get_ndr_by_awb(awb)
                ndr_svc = NDRService(db, tms, pii_hash_salt=salt)
                for item in ndr_page.data:
                    rec, _ = ndr_svc.persist_ndr_event(item, source="POLL", commit=False)
                    latest_ndr = rec
                db.commit()
                shipment = db.execute(select(Shipment).where(Shipment.awb == awb)).scalar_one_or_none()
                if shipment is None:
                    shipment, _, _ = await ShipmentService(db, tms).sync_shipment(awb)
            except TMSError as exc:
                raise AppError(
                    code="SHIPMENT_LOOKUP_FAILED",
                    message="Unable to load shipment details right now.",
                    status_code=404 if exc.status_code == 404 else 502,
                ) from exc

    existing_conv = (
        db.execute(
            select(Conversation)
            .where(
                Conversation.shipment_id == shipment.id,
                Conversation.channel == "WEB_CHAT",
            )
            .order_by(Conversation.started_at.desc())
            .limit(1)
        ).scalar_one_or_none()
    )
    if existing_conv is not None:
        return _serialize_session(db, existing_conv, shipment)

    agent = _resolve_agent(settings, request.app.state)
    conv_svc = ConversationService(db, agent, settings=settings)
    start_out = conv_svc.start_conversation(
        shipment=shipment,
        ndr_event=latest_ndr,
        channel="WEB_CHAT",
    )
    conv = db.execute(
        select(Conversation).where(Conversation.id == start_out.conversation_id)
    ).scalar_one()
    # Schedule at most 1 durable reminder for non-responsive customer (auto-skipped if opted out/ineligible)
    ReminderService(db).schedule_reminder(conversation_id=conv.id, delay_minutes=30)
    return _serialize_session(db, conv, shipment)


@router.get(
    "/sessions/{conversation_id}",
    response_model=ChatSessionResponse,
    summary="Fetch customer web chat transcript (receives operator replies & reminders)",
)
def get_customer_chat(
    conversation_id: str,
    db: Session = Depends(_require_db),
) -> ChatSessionResponse:
    conv, shipment = _load_web_chat(db, conversation_id)
    return _serialize_session(db, conv, shipment)


@router.post(
    "/sessions/{conversation_id}/messages",
    response_model=ChatSessionResponse,
    summary="Send a customer message in web chat (reuses agent + ActionOrchestrator)",
)
async def post_customer_chat_message(
    conversation_id: str,
    body: ChatPostMessageRequest,
    request: Request,
    settings: Settings = Depends(get_settings),
    db: Session = Depends(_require_db),
) -> ChatSessionResponse:
    conv, shipment = _load_web_chat(db, conversation_id)

    # Permanently block opted-out customers
    if shipment.opted_out or conv.state == "opted_out":
        return _serialize_session(db, conv, shipment)

    # During human takeover: persist customer reply for operator visibility, suppress AI reply
    if conv.human_takeover_active or conv.state == "human_takeover":
        max_seq = (
            db.scalar(select(func.max(Message.seq_no)).where(Message.conversation_id == conv.id))
            or 0
        )
        db.add(
            Message(
                conversation_id=conv.id,
                direction="INBOUND",
                sender_type="CUSTOMER",
                seq_no=max_seq + 1,
                text=body.text.strip(),
                detected_language=conv.detected_language,
            )
        )
        ReminderService(db).cancel_for_conversation(conv.id, "cancelled_replied")
        db.commit()
        return _serialize_session(db, conv, shipment)

    agent = _resolve_agent(settings, request.app.state)
    client = _build_backend_tms_client(settings, request)

    if client is not None:
        async with client as tms:
            pin_svc = PincodeService(tms)
            conv_svc = ConversationService(db, agent, settings=settings, pincode_service=pin_svc)
            turn_out = await conv_svc.handle_customer_message(conversation_id, body.text.strip())

            if turn_out.proposed_action is not None:
                orch = ActionOrchestrator(db, tms, pincode_service=pin_svc)
                reply_text: str | None = None
                if turn_out.proposed_action.action_type == "opt_out":
                    res = await orch.handle_opt_out(
                        awb=shipment.awb,
                        conversation_id=conversation_id,
                        trigger_phrase=body.text.strip(),
                    )
                    reply_text = res.customer_message
                elif turn_out.proposed_action.confirmed:
                    try:
                        res = await orch.execute_confirmed_action(
                            awb=shipment.awb,
                            conversation_id=conversation_id,
                            ndr_event_id=conv.ndr_event_id,
                            proposed=turn_out.proposed_action,
                        )
                        reply_text = res.customer_message
                    except ActionValidationError as exc:
                        logger.warning(
                            "Web chat action blocked by validation",
                            extra={"conversation_id": conversation_id, "error_code": exc.code},
                        )
                        reply_text = exc.message

                if reply_text:
                    # Replace last generic queued reply with TMS-evidence-backed reply for clarity
                    last_out = (
                        db.execute(
                            select(Message)
                            .where(
                                Message.conversation_id == conv.id,
                                Message.direction == "OUTBOUND",
                            )
                            .order_by(Message.seq_no.desc())
                            .limit(1)
                        ).scalar_one_or_none()
                    )
                    if last_out is not None and last_out.sender_type == "AGENT":
                        last_out.text = reply_text
                    db.commit()
    else:
        conv_svc = ConversationService(db, agent, settings=settings)
        await conv_svc.handle_customer_message(conversation_id, body.text.strip())

    db.refresh(conv)
    db.refresh(shipment)
    return _serialize_session(db, conv, shipment)
