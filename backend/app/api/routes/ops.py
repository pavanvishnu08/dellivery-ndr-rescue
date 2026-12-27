"""Operations Console REST API routes (`/api/ops/*`).

All metrics and lists are backed strictly by persisted database records.
No raw API keys or unnecessary customer PII are exposed.
"""

from __future__ import annotations

from collections.abc import Generator
from typing import Literal

from fastapi import APIRouter, Depends, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.auth import require_ops_auth
from app.core.config import Settings, get_settings
from app.core.exceptions import AppError
from app.database.session import get_db, get_engine
from app.integrations.tms_client import DelliveryTMSClient
from app.models.entities import ShipmentAction
from app.schemas.ops import (
    ActionItem,
    ActionMutationResponse,
    ActionRetryRequest,
    OpsOverviewResponse,
    OperatorMessageRequest,
    OperatorMessageResponse,
    PaginatedShipmentsResponse,
    ResumeAutomationRequest,
    ShipmentDetailResponse,
    TakeoverRequest,
)
from app.services.ops_service import OpsService, _to_action_item
from app.services.takeover_service import TakeoverError, TakeoverService
from app.services.tms_action_service import TMSActionService

router = APIRouter(
    prefix="/api/ops",
    tags=["ops"],
    dependencies=[Depends(require_ops_auth)],
)


def require_db() -> Generator[Session, None, None]:
    if get_engine() is None:
        raise AppError(
            code="DATABASE_NOT_CONFIGURED",
            message="Database is not configured. Set DATABASE_URL to enable operations console data.",
            status_code=503,
        )
    yield from get_db()


@router.get("/overview", response_model=OpsOverviewResponse, summary="Live operational overview & metrics")
def get_overview(
    from_date: str | None = Query(default=None, description="Inclusive start date (YYYY-MM-DD)"),
    to_date: str | None = Query(default=None, description="Inclusive end date (YYYY-MM-DD)"),
    db: Session = Depends(require_db),
) -> OpsOverviewResponse:
    return OpsService(db).get_overview(from_date=from_date, to_date=to_date)


@router.get("/shipments", response_model=PaginatedShipmentsResponse, summary="Paginated NDR shipment list")
def list_shipments(
    search: str | None = Query(default=None, max_length=128),
    reason_code: str | None = Query(default=None, max_length=64),
    shipment_status: str | None = Query(default=None, max_length=32),
    conversation_status: str | None = Query(default=None, max_length=32),
    language: str | None = Query(default=None, max_length=16),
    date_from: str | None = Query(default=None),
    date_to: str | None = Query(default=None),
    human_takeover: bool | None = Query(default=None),
    opted_out: bool | None = Query(default=None),
    sort_by: Literal["awb", "last_activity", "status", "reason_code"] = Query(default="last_activity"),
    sort_dir: Literal["asc", "desc"] = Query(default="desc"),
    page: int = Query(default=1, ge=1),
    per_page: int = Query(default=20, ge=1, le=100),
    db: Session = Depends(require_db),
) -> PaginatedShipmentsResponse:
    return OpsService(db).list_shipments(
        search=search,
        reason_code=reason_code,
        shipment_status=shipment_status,
        conversation_status=conversation_status,
        language=language,
        date_from=date_from,
        date_to=date_to,
        human_takeover=human_takeover,
        opted_out=opted_out,
        sort_by=sort_by,
        sort_dir=sort_dir,
        page=page,
        per_page=per_page,
    )


@router.get("/shipments/{awb}", response_model=ShipmentDetailResponse, summary="Shipment details, conversation, timeline & actions")
def get_shipment_detail(
    awb: str,
    db: Session = Depends(require_db),
) -> ShipmentDetailResponse:
    return OpsService(db).get_shipment_detail(awb)


@router.post("/conversations/{conversation_id}/takeover", summary="Take over a conversation manually")
def start_human_takeover(
    conversation_id: str,
    body: TakeoverRequest,
    db: Session = Depends(require_db),
) -> dict[str, object]:
    try:
        record = TakeoverService(db).start_takeover(
            conversation_id=conversation_id,
            assigned_operator=body.assigned_operator,
            reason=body.reason,
            notes=body.notes,
        )
    except TakeoverError as exc:
        raise AppError(code="TAKEOVER_CONFLICT", message=str(exc), status_code=409) from exc
    except Exception as exc:
        raise AppError(
            code="CONVERSATION_NOT_FOUND",
            message=f"Conversation '{conversation_id}' was not found.",
            status_code=404,
        ) from exc
    return {
        "takeover_id": record.id,
        "conversation_id": conversation_id,
        "assigned_operator": record.assigned_operator,
        "status": record.status,
        "taken_over_at": record.taken_over_at.isoformat(),
    }


@router.post("/conversations/{conversation_id}/resume", summary="Resume automation after human takeover")
def resume_conversation_automation(
    conversation_id: str,
    body: ResumeAutomationRequest,
    db: Session = Depends(require_db),
) -> dict[str, object]:
    try:
        conv = TakeoverService(db).resume_automation(
            conversation_id=conversation_id,
            released_by=body.released_by,
            notes=body.notes,
        )
    except TakeoverError as exc:
        raise AppError(code="RESUME_CONFLICT", message=str(exc), status_code=409) from exc
    except Exception as exc:
        raise AppError(
            code="CONVERSATION_NOT_FOUND",
            message=f"Conversation '{conversation_id}' was not found.",
            status_code=404,
        ) from exc
    return {
        "conversation_id": conv.id,
        "state": conv.state,
        "human_takeover_active": conv.human_takeover_active,
    }


@router.post(
    "/conversations/{conversation_id}/messages",
    response_model=OperatorMessageResponse,
    summary="Send an operator reply during active human takeover",
)
def send_operator_message(
    conversation_id: str,
    body: OperatorMessageRequest,
    db: Session = Depends(require_db),
) -> OperatorMessageResponse:
    msg, state = OpsService(db).send_operator_message(
        conversation_id=conversation_id,
        operator=body.operator,
        text=body.text,
    )
    return OperatorMessageResponse(message=msg, conversation_state=state)


@router.post(
    "/actions/{action_id}/reconcile",
    response_model=ActionMutationResponse,
    summary="Reconcile an unknown TMS action against shipment timeline",
)
async def reconcile_action(
    action_id: str,
    db: Session = Depends(require_db),
    settings: Settings = Depends(get_settings),
) -> ActionMutationResponse:
    row = db.execute(
        select(ShipmentAction).where(ShipmentAction.id == action_id)
    ).scalar_one_or_none()
    if row is None:
        raise AppError(code="ACTION_NOT_FOUND", message="Action not found.", status_code=404)
    if row.status != "unknown":
        raise AppError(
            code="ACTION_NOT_RECONCILABLE",
            message=f"Only 'unknown' actions can be reconciled (current: '{row.status}').",
            status_code=409,
        )
    if settings.tms_api_key is None or not settings.tms_api_key.get_secret_value().strip():
        raise AppError(
            code="TMS_NOT_CONFIGURED",
            message="TMS_API_KEY is not configured on the backend.",
            status_code=503,
        )
    async with DelliveryTMSClient.from_settings(settings) as client:
        updated = await TMSActionService(db, client).reconcile_action(action_id)
    item: ActionItem = _to_action_item(updated)
    return ActionMutationResponse(
        action=item,
        message=f"Reconciliation completed; action status is now '{updated.status}'.",
    )


@router.post(
    "/actions/{action_id}/retry",
    response_model=ActionMutationResponse,
    summary="Retry an eligible unknown/pending TMS action with the same Idempotency-Key",
)
async def retry_action(
    action_id: str,
    body: ActionRetryRequest,
    db: Session = Depends(require_db),
    settings: Settings = Depends(get_settings),
) -> ActionMutationResponse:
    row = db.execute(
        select(ShipmentAction).where(ShipmentAction.id == action_id)
    ).scalar_one_or_none()
    if row is None:
        raise AppError(code="ACTION_NOT_FOUND", message="Action not found.", status_code=404)
    if row.status not in ("unknown", "pending"):
        raise AppError(
            code="ACTION_NOT_RETRYABLE",
            message=f"Action in status '{row.status}' cannot be retried.",
            status_code=409,
        )
    if settings.tms_api_key is None or not settings.tms_api_key.get_secret_value().strip():
        raise AppError(
            code="TMS_NOT_CONFIGURED",
            message="TMS_API_KEY is not configured on the backend.",
            status_code=503,
        )
    payload = body.payload or dict(row.request_payload or {})
    async with DelliveryTMSClient.from_settings(settings) as client:
        updated = await TMSActionService(db, client).retry_action(action_id, payload)
    item: ActionItem = _to_action_item(updated)
    return ActionMutationResponse(
        action=item,
        message=f"Retry submitted with original idempotency key; status is '{updated.status}'.",
    )
