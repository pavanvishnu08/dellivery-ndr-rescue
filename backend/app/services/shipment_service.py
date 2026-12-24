"""Shipment lookup and append-only timeline synchronization service."""

from __future__ import annotations

import hashlib
import re
from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.integrations.tms_client import DelliveryTMSClient
from app.models.entities import BrandConfiguration, Shipment, ShipmentTimeline
from app.schemas.tms import TMSShipment
from app.services.pii_utils import redact_payload


def normalize_brand_code(display_name: str) -> str:
    cleaned = re.sub(r"[^a-z0-9]+", "_", display_name.strip().lower()).strip("_")
    return cleaned or "unknown_brand"


def get_or_create_brand(db: Session, display_name: str) -> BrandConfiguration:
    code = normalize_brand_code(display_name)
    brand = db.execute(
        select(BrandConfiguration).where(BrandConfiguration.brand_code == code)
    ).scalar_one_or_none()
    if brand is not None:
        return brand
    brand = BrandConfiguration(brand_code=code, display_name=display_name.strip() or code)
    db.add(brand)
    db.flush()
    return brand


def append_timeline_once(
    db: Session,
    *,
    shipment_id: str,
    actor_type: str,
    event_type: str,
    summary: str,
    dedupe_key: str,
    awb: str | None = None,
    source: str | None = None,
    event_metadata: dict[str, object] | None = None,
    occurred_at: datetime | None = None,
) -> bool:
    """Insert an append-only timeline entry if `dedupe_key` has not been recorded."""
    existing = db.execute(
        select(ShipmentTimeline.id).where(ShipmentTimeline.dedupe_key == dedupe_key)
    ).scalar_one_or_none()
    if existing is not None:
        return False

    resolved_awb = awb
    if resolved_awb is None:
        resolved_awb = db.execute(
            select(Shipment.awb).where(Shipment.id == shipment_id)
        ).scalar_one_or_none()

    safe_meta = redact_payload(event_metadata or {})
    resolved_source = source
    if resolved_source is None and isinstance(safe_meta, dict) and safe_meta.get("source"):
        resolved_source = str(safe_meta["source"])[:32]

    entry = ShipmentTimeline(
        shipment_id=shipment_id,
        awb=resolved_awb,
        actor_type=actor_type,
        source=resolved_source,
        event_type=event_type,
        dedupe_key=dedupe_key,
        summary=summary[:512],
        event_metadata=safe_meta,
        occurred_at=occurred_at or datetime.now(timezone.utc),
    )
    db.add(entry)
    db.flush()
    return True


def _parse_iso_datetime(value: str) -> datetime:
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
        if parsed.tzinfo is None:
            return parsed.replace(tzinfo=timezone.utc)
        return parsed
    except ValueError:
        return datetime.now(timezone.utc)


def _timeline_dedupe_key(awb: str, at: str, event: str, detail: str) -> str:
    digest = hashlib.sha256(f"{awb}|{at}|{event}|{detail}".encode("utf-8")).hexdigest()[:16]
    return f"tms:{awb}:{digest}"


class ShipmentService:
    """Fetches and persists shipment state and TMS timeline history idempotently."""

    def __init__(self, db: Session, tms_client: DelliveryTMSClient) -> None:
        self._db = db
        self._tms = tms_client

    async def sync_shipment(self, awb: str) -> tuple[Shipment, TMSShipment, int]:
        """Fetch GET /v1/shipments/{awb}, upsert shipment, append new timeline entries."""
        remote = await self._tms.get_shipment(awb)
        shipment, new_events = self.upsert_from_tms_shipment(remote)
        self._db.commit()
        self._db.refresh(shipment)
        return shipment, remote, new_events

    def upsert_from_tms_shipment(self, remote: TMSShipment) -> tuple[Shipment, int]:
        brand = get_or_create_brand(self._db, remote.brand)
        shipment = self._db.execute(
            select(Shipment).where(Shipment.awb == remote.awb)
        ).scalar_one_or_none()

        if shipment is None:
            shipment = Shipment(awb=remote.awb, brand_id=brand.id)
            self._db.add(shipment)

        shipment.brand_id = brand.id
        shipment.status = remote.status
        shipment.payment_mode = remote.payment_mode
        shipment.cod_amount_paise = remote.cod_amount * 100
        shipment.address_city = remote.address.city
        shipment.address_pincode = remote.address.pincode
        if remote.address.landmark:
            shipment.address_landmark = remote.address.landmark
        shipment.opted_out = remote.opted_out
        if remote.next_attempt is not None:
            shipment.next_attempt_date = remote.next_attempt.date
            shipment.next_attempt_slot = remote.next_attempt.slot
        else:
            shipment.next_attempt_date = None
            shipment.next_attempt_slot = None
        if remote.status.upper() == "DELIVERED" and shipment.delivered_at is None:
            shipment.delivered_at = datetime.now(timezone.utc)
        if remote.status.upper() in ("RTO", "RTO_CONFIRMED") and shipment.rto_confirmed_at is None:
            shipment.rto_confirmed_at = datetime.now(timezone.utc)

        self._db.flush()

        new_entries = 0
        for item in remote.timeline:
            key = _timeline_dedupe_key(remote.awb, item.at, item.event, item.detail)
            inserted = append_timeline_once(
                self._db,
                shipment_id=shipment.id,
                actor_type="TMS",
                event_type=item.event,
                summary=item.detail or item.event,
                dedupe_key=key,
                event_metadata={"external_at": item.at, "source": "tms_shipment_sync"},
                occurred_at=_parse_iso_datetime(item.at),
            )
            if inserted:
                new_entries += 1

        return shipment, new_entries
