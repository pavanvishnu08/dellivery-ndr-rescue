"""TMS webhook receiver endpoint for `ndr.created` events.

SECURITY NOTE: The supplied Dellivery TMS sandbox documentation does not specify
any webhook signing header, HMAC secret, or authentication scheme for incoming
deliveries. Do NOT treat this endpoint as cryptographically authenticated until
the TMS team documents a verification mechanism. Treat webhooks as low-latency
hints and reconcile via paginated polling (`GET /v1/ndr`).
"""

from __future__ import annotations

import logging

from fastapi import APIRouter, Depends, Response, status

from app.core.config import Settings, get_settings
from app.core.exceptions import AppError
from app.database.session import get_db, get_engine
from app.schemas.tms import WebhookNDRCreatedRequest, WebhookReceiptResponse
from app.services.ndr_service import NDRService

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/webhooks", tags=["webhooks"])


@router.post(
    "/tms",
    response_model=WebhookReceiptResponse,
    status_code=status.HTTP_202_ACCEPTED,
    summary="Receive TMS ndr.created webhook events",
)
def receive_tms_webhook(
    payload: WebhookNDRCreatedRequest,
    response: Response,
    settings: Settings = Depends(get_settings),
) -> WebhookReceiptResponse:
    """Validate, persist, and deduplicate incoming `ndr.created` webhook events."""
    if get_engine() is None:
        raise AppError(
            code="DATABASE_NOT_CONFIGURED",
            message="Database is not configured to persist webhook events.",
            status_code=503,
        )

    db_gen = get_db()
    db = next(db_gen)
    try:
        salt = settings.pii_hash_salt.get_secret_value() if settings.pii_hash_salt else None
        service = NDRService(db, pii_hash_salt=salt)
        hook, is_duplicate = service.ingest_webhook_ndr_created(payload)

        if is_duplicate:
            response.status_code = status.HTTP_200_OK
            logger.info(
                "Duplicate TMS webhook ignored",
                extra={"event_type": hook.event_type, "ndr_id": hook.ndr_id, "awb": hook.awb},
            )
            return WebhookReceiptResponse(
                accepted=True,
                duplicate=True,
                event=hook.event_type,
                ndr_id=hook.ndr_id,
                awb=hook.awb,
                message="Duplicate webhook event ignored.",
            )

        logger.info(
            "TMS webhook ingested",
            extra={"event_type": hook.event_type, "ndr_id": hook.ndr_id, "awb": hook.awb},
        )
        return WebhookReceiptResponse(
            accepted=True,
            duplicate=False,
            event=hook.event_type,
            ndr_id=hook.ndr_id,
            awb=hook.awb,
            message="Webhook event accepted and persisted.",
        )
    except AppError:
        raise
    except Exception as exc:
        logger.warning(
            "Failed to persist TMS webhook event",
            extra={"error_type": type(exc).__name__, "event_type": payload.event},
        )
        raise AppError(
            code="WEBHOOK_PROCESSING_FAILED",
            message="Unable to persist webhook event.",
            status_code=500,
        ) from exc
    finally:
        db_gen.close()
