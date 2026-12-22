"""Idempotent TMS write action service with unknown-outcome reconciliation.

Lifecycle enforced for every TMS write:
1. Generate deterministic Idempotency-Key for the logical action.
2. Persist action row (`pending`) and key BEFORE executing the request.
3. Transition to `processing` and execute with that exact Idempotency-Key.
4. Record outcome: `succeeded`, `failed` (definite 4xx), or `unknown` (timeout / network / 5xx / 429).
5. Reconcile `unknown` writes against GET /v1/shipments/{awb} timeline.
6. Retry only with the exact SAME persisted Idempotency-Key.
"""

from __future__ import annotations

import hashlib
import json
from datetime import date, datetime, timedelta, timezone
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.logging import mask_pii_text
from app.integrations.tms_client import DelliveryTMSClient
from app.integrations.tms_errors import (
    TMSError,
    TMSNetworkError,
    TMSRateLimitError,
    TMSServerError,
    TMSTimeoutError,
)
from app.models.entities import Shipment, ShipmentAction
from app.schemas.tms import (
    TMSAddressUpdateRequest,
    TMSOptOutRequest,
    TMSPaymentModeRequest,
    TMSReattemptRequest,
    TMSRTORequest,
    TMSShipment,
    TMSWriteResponse,
)
from app.services.pii_utils import redact_payload
from app.services.shipment_service import ShipmentService, append_timeline_once

IST = timezone(timedelta(hours=5, minutes=30))
_UNCERTAIN_ERRORS = (TMSTimeoutError, TMSNetworkError, TMSServerError, TMSRateLimitError)


def build_idempotency_key(logical_ref: str, action_type: str, payload: dict[str, Any]) -> str:
    """Create a deterministic Idempotency-Key for a logical action + payload."""
    canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"))
    digest = hashlib.sha256(canonical.encode("utf-8")).hexdigest()[:12]
    return f"ndr:{logical_ref}:act:{action_type}:v:{digest}"


def validate_reattempt_date(date_str: str, *, now_utc: datetime | None = None) -> date:
    """Enforce TMS rule: today to 3 days ahead (IST), excluding Sunday."""
    target = date.fromisoformat(date_str)
    ref_now = (now_utc or datetime.now(timezone.utc)).astimezone(IST).date()
    if target < ref_now:
        raise ValueError(f"Re-attempt date {date_str} cannot be in the past (IST today: {ref_now}).")
    if target > ref_now + timedelta(days=3):
        raise ValueError(
            f"Re-attempt date {date_str} must be within 3 days of IST today ({ref_now})."
        )
    if target.weekday() == 6:
        raise ValueError(f"Re-attempt date {date_str} falls on Sunday, which is not allowed.")
    return target


class TMSActionService:
    """Coordinates safe, idempotent, persisted writes to the Dellivery TMS API."""

    def __init__(self, db: Session, tms_client: DelliveryTMSClient) -> None:
        self._db = db
        self._tms = tms_client
        self._shipment_svc = ShipmentService(db, tms_client)

    def _get_shipment(self, awb: str) -> Shipment:
        shipment = self._db.execute(
            select(Shipment).where(Shipment.awb == awb)
        ).scalar_one_or_none()
        if shipment is None:
            raise ValueError(f"Shipment {awb} must be persisted locally before executing writes.")
        return shipment

    def _get_or_create_action(
        self,
        *,
        shipment: Shipment,
        ndr_event_id: str | None,
        action_type: str,
        logical_ref: str,
        payload: dict[str, Any],
    ) -> tuple[ShipmentAction, bool]:
        key = build_idempotency_key(logical_ref, action_type, payload)
        existing = self._db.execute(
            select(ShipmentAction).where(ShipmentAction.idempotency_key == key)
        ).scalar_one_or_none()
        if existing is not None:
            return existing, False

        action = ShipmentAction(
            shipment_id=shipment.id,
            ndr_event_id=ndr_event_id,
            action_type=action_type,
            idempotency_key=key,
            request_payload=redact_payload(payload),
            status="pending",
            attempt_count=0,
        )
        self._db.add(action)
        self._db.commit()
        self._db.refresh(action)
        return action, True

    def _apply_write_response_to_shipment(
        self, shipment: Shipment, response: TMSWriteResponse
    ) -> None:
        shipment.status = response.status
        shipment.payment_mode = response.payment_mode
        shipment.opted_out = response.opted_out
        shipment.address_city = response.address.city
        shipment.address_pincode = response.address.pincode
        if response.address.landmark:
            shipment.address_landmark = response.address.landmark
        if response.next_attempt is not None:
            shipment.next_attempt_date = response.next_attempt.date
            shipment.next_attempt_slot = response.next_attempt.slot
        if response.payment_link:
            shipment.payment_link = response.payment_link
        if response.status.upper() in ("RTO", "RTO_CONFIRMED") and shipment.rto_confirmed_at is None:
            shipment.rto_confirmed_at = datetime.now(timezone.utc)

    async def _dispatch_tms_call(
        self, awb: str, action: ShipmentAction, raw_payload: dict[str, Any]
    ) -> tuple[int, TMSWriteResponse]:
        key = action.idempotency_key
        if action.action_type == "reattempt":
            return await self._tms.schedule_reattempt(
                awb, TMSReattemptRequest.model_validate(raw_payload), idempotency_key=key
            )
        if action.action_type == "address":
            return await self._tms.update_address(
                awb, TMSAddressUpdateRequest.model_validate(raw_payload), idempotency_key=key
            )
        if action.action_type == "payment_mode":
            return await self._tms.switch_payment_mode(
                awb, TMSPaymentModeRequest.model_validate(raw_payload), idempotency_key=key
            )
        if action.action_type == "rto":
            return await self._tms.mark_rto(
                awb, TMSRTORequest.model_validate(raw_payload), idempotency_key=key
            )
        if action.action_type == "opt_out":
            return await self._tms.opt_out(
                awb, idempotency_key=key, payload=TMSOptOutRequest()
            )
        raise ValueError(f"Unsupported action_type: {action.action_type}")

    async def _execute_action(
        self, shipment: Shipment, action: ShipmentAction, raw_payload: dict[str, Any]
    ) -> ShipmentAction:
        if action.status == "succeeded":
            return action

        action.status = "processing"
        action.attempt_count += 1
        self._db.commit()

        try:
            status_code, response = await self._dispatch_tms_call(
                shipment.awb, action, raw_payload
            )
            action.status = "succeeded"
            action.tms_response_code = status_code
            action.tms_response_body = redact_payload(response.model_dump(mode="json"))
            action.last_error = None
            action.executed_at = datetime.now(timezone.utc)
            self._apply_write_response_to_shipment(shipment, response)
            append_timeline_once(
                self._db,
                shipment_id=shipment.id,
                actor_type="SYSTEM",
                event_type=f"TMS_ACTION_{action.action_type.upper()}_SUCCEEDED",
                dedupe_key=f"action_succeeded:{action.id}",
                summary=f"TMS action '{action.action_type}' succeeded (status={response.status}).",
                event_metadata={
                    "action_id": action.id,
                    "idempotency_key": action.idempotency_key,
                    "http_status": status_code,
                },
            )
            self._db.commit()
            self._db.refresh(action)
            return action

        except _UNCERTAIN_ERRORS as exc:
            action.status = "unknown"
            action.tms_response_code = exc.status_code
            action.last_error = mask_pii_text(exc.message)
            append_timeline_once(
                self._db,
                shipment_id=shipment.id,
                actor_type="SYSTEM",
                event_type=f"TMS_ACTION_{action.action_type.upper()}_UNKNOWN",
                dedupe_key=f"action_unknown:{action.id}:{action.attempt_count}",
                summary=f"TMS action '{action.action_type}' outcome unknown ({exc.error_code}); reconciliation required.",
                event_metadata={
                    "action_id": action.id,
                    "idempotency_key": action.idempotency_key,
                    "error_code": exc.error_code,
                    "attempt": action.attempt_count,
                },
            )
            self._db.commit()
            self._db.refresh(action)
            return action

        except TMSError as exc:
            action.status = "failed"
            action.tms_response_code = exc.status_code
            action.last_error = mask_pii_text(exc.message)
            append_timeline_once(
                self._db,
                shipment_id=shipment.id,
                actor_type="SYSTEM",
                event_type=f"TMS_ACTION_{action.action_type.upper()}_FAILED",
                dedupe_key=f"action_failed:{action.id}:{action.attempt_count}",
                summary=f"TMS action '{action.action_type}' failed ({exc.error_code}).",
                event_metadata={
                    "action_id": action.id,
                    "idempotency_key": action.idempotency_key,
                    "error_code": exc.error_code,
                    "http_status": exc.status_code,
                },
            )
            self._db.commit()
            self._db.refresh(action)
            return action

    async def execute_action(
        self,
        *,
        awb: str,
        action_type: str,
        payload: dict[str, Any],
        ndr_event_id: str | None = None,
        logical_ref: str | None = None,
        now_utc: datetime | None = None,
    ) -> ShipmentAction:
        """Persist and execute a logical write action idempotently."""
        if action_type == "reattempt":
            validated = TMSReattemptRequest.model_validate(payload)
            validate_reattempt_date(validated.date, now_utc=now_utc)
            normalized_payload = validated.model_dump()
        elif action_type == "address":
            normalized_payload = TMSAddressUpdateRequest.model_validate(payload).model_dump()
        elif action_type == "payment_mode":
            normalized_payload = TMSPaymentModeRequest.model_validate(payload).model_dump()
        elif action_type == "rto":
            normalized_payload = TMSRTORequest.model_validate(payload).model_dump()
        elif action_type == "opt_out":
            normalized_payload = TMSOptOutRequest.model_validate(payload).model_dump()
        else:
            raise ValueError(f"Unsupported action_type: {action_type}")

        shipment = self._get_shipment(awb)
        ref = logical_ref or ndr_event_id or awb
        action, created = self._get_or_create_action(
            shipment=shipment,
            ndr_event_id=ndr_event_id,
            action_type=action_type,
            logical_ref=ref,
            payload=normalized_payload,
        )
        if not created and action.status in ("succeeded", "processing"):
            return action
        if not created and action.status == "unknown":
            # Do not blindly re-send before reconciling; caller can reconcile or explicitly retry.
            return action
        return await self._execute_action(shipment, action, normalized_payload)

    async def retry_action(self, action_id: str, raw_payload: dict[str, Any]) -> ShipmentAction:
        """Retry an `unknown` or `pending` action strictly reusing its stored Idempotency-Key."""
        action = self._db.execute(
            select(ShipmentAction).where(ShipmentAction.id == action_id)
        ).scalar_one_or_none()
        if action is None:
            raise ValueError(f"Action {action_id} not found.")
        if action.status == "succeeded":
            return action
        if action.status == "failed":
            raise ValueError(
                f"Action {action_id} is in terminal 'failed' state and cannot be retried."
            )
        shipment = self._db.execute(
            select(Shipment).where(Shipment.id == action.shipment_id)
        ).scalar_one()
        return await self._execute_action(shipment, action, raw_payload)

    def _matches_remote_state(self, action: ShipmentAction, remote: TMSShipment) -> bool:
        events = {entry.event.upper() for entry in remote.timeline}
        if action.action_type == "reattempt":
            expected_date = action.request_payload.get("date")
            expected_slot = action.request_payload.get("slot")
            if remote.next_attempt is not None:
                return (
                    remote.next_attempt.date == expected_date
                    and remote.next_attempt.slot == expected_slot
                )
            return "REATTEMPT_SCHEDULED" in events
        if action.action_type == "address":
            expected_pin = action.request_payload.get("pincode")
            expected_landmark = action.request_payload.get("landmark")
            return (
                remote.address.pincode == expected_pin
                and (expected_landmark is None or remote.address.landmark == expected_landmark)
            )
        if action.action_type == "payment_mode":
            return remote.payment_mode.upper() == "PREPAID" or "PAYMENT_MODE_CHANGED" in events
        if action.action_type == "rto":
            return "RTO" in remote.status.upper() or any("RTO" in e for e in events)
        if action.action_type == "opt_out":
            return bool(remote.opted_out)
        return False

    async def reconcile_action(self, action_id: str) -> ShipmentAction:
        """Reconcile an `unknown` write against GET /v1/shipments/{awb} and timeline."""
        action = self._db.execute(
            select(ShipmentAction).where(ShipmentAction.id == action_id)
        ).scalar_one_or_none()
        if action is None:
            raise ValueError(f"Action {action_id} not found.")
        if action.status != "unknown":
            return action

        shipment = self._db.execute(
            select(Shipment).where(Shipment.id == action.shipment_id)
        ).scalar_one()
        shipment, remote, _ = await self._shipment_svc.sync_shipment(shipment.awb)

        now = datetime.now(timezone.utc)
        action.reconciled_at = now
        if self._matches_remote_state(action, remote):
            action.status = "succeeded"
            action.executed_at = action.executed_at or now
            action.last_error = None
            append_timeline_once(
                self._db,
                shipment_id=shipment.id,
                actor_type="SYSTEM",
                event_type=f"TMS_ACTION_{action.action_type.upper()}_RECONCILED",
                dedupe_key=f"action_reconciled:{action.id}",
                summary=f"Unknown action '{action.action_type}' confirmed applied in TMS timeline.",
                event_metadata={
                    "action_id": action.id,
                    "idempotency_key": action.idempotency_key,
                    "remote_status": remote.status,
                },
            )
        self._db.commit()
        self._db.refresh(action)
        return action
