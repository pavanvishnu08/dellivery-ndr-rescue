"""NDR feed polling, single AWB lookup, and webhook ingestion service."""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from typing import Literal

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.integrations.tms_client import DelliveryTMSClient
from app.models.entities import NDREvent, Shipment, WebhookEvent
from app.schemas.tms import TMSNDREvent, WebhookNDRCreatedRequest
from app.services.pii_utils import hash_phone, redact_payload
from app.services.shipment_service import append_timeline_once, get_or_create_brand


@dataclass(frozen=True)
class NDRSyncSummary:
    pages_fetched: int
    events_fetched: int
    events_inserted: int
    duplicates_skipped: int


class NDRService:
    """Persists NDR events idempotently across polling, AWB lookup, and webhooks."""

    def __init__(
        self,
        db: Session,
        tms_client: DelliveryTMSClient | None = None,
        *,
        pii_hash_salt: str | None = None,
    ) -> None:
        self._db = db
        self._tms = tms_client
        self._pii_hash_salt = pii_hash_salt

    def _upsert_shipment_from_ndr(self, event: TMSNDREvent) -> Shipment:
        brand = get_or_create_brand(self._db, event.brand)
        shipment = self._db.execute(
            select(Shipment).where(Shipment.awb == event.awb)
        ).scalar_one_or_none()

        if shipment is None:
            shipment = Shipment(
                awb=event.awb,
                brand_id=brand.id,
                payment_mode=event.payment_mode,
                cod_amount_paise=event.cod_amount * 100,
                customer_phone_hash=hash_phone(event.customer.phone, self._pii_hash_salt),
                preferred_language=event.customer.preferred_language,
                address_landmark=event.address.landmark,
                address_city=event.address.city,
                address_pincode=event.address.pincode,
                items_summary=[it.model_dump() for it in event.items],
                status="NDR",
                attempt_count=event.attempt_no,
                tenant_key_hash=self._tms.key_hash_prefix if self._tms else None,
            )
            self._db.add(shipment)
            self._db.flush()
            return shipment

        shipment.brand_id = brand.id
        shipment.payment_mode = event.payment_mode
        shipment.cod_amount_paise = event.cod_amount * 100
        if event.customer.preferred_language and not shipment.preferred_language:
            shipment.preferred_language = event.customer.preferred_language
        if event.customer.phone and not shipment.customer_phone_hash:
            shipment.customer_phone_hash = hash_phone(event.customer.phone, self._pii_hash_salt)
        if event.address.landmark:
            shipment.address_landmark = event.address.landmark
        shipment.address_city = event.address.city
        shipment.address_pincode = event.address.pincode
        shipment.attempt_count = max(shipment.attempt_count, event.attempt_no)
        self._db.flush()
        return shipment

    def persist_ndr_event(
        self,
        event: TMSNDREvent,
        *,
        source: Literal["POLL", "WEBHOOK", "SANDBOX"],
        default_status: str = "open",
        commit: bool = True,
    ) -> tuple[NDREvent, bool]:
        """Persist an NDR event idempotently. Returns `(record, created)`."""
        shipment = self._upsert_shipment_from_ndr(event)

        existing = self._db.execute(
            select(NDREvent).where(NDREvent.ndr_id == event.ndr_id)
        ).scalar_one_or_none()
        if existing is not None:
            if commit:
                self._db.commit()
            return existing, False

        existing_attempt = self._db.execute(
            select(NDREvent).where(
                NDREvent.shipment_id == shipment.id,
                NDREvent.attempt_no == event.attempt_no,
            )
        ).scalar_one_or_none()
        if existing_attempt is not None:
            if commit:
                self._db.commit()
            return existing_attempt, False

        redacted = redact_payload(event.model_dump(mode="json"))
        record = NDREvent(
            shipment_id=shipment.id,
            ndr_id=event.ndr_id,
            source=source,
            status=event.status or default_status,
            reason_code=event.reason_code,
            courier_remark=event.courier_remark,
            attempt_no=event.attempt_no,
            attempted_at=event.attempted_at,
            raw_payload=redacted,
        )
        self._db.add(record)
        self._db.flush()

        append_timeline_once(
            self._db,
            shipment_id=shipment.id,
            actor_type="WEBHOOK" if source == "WEBHOOK" else "TMS",
            event_type="NDR_INGESTED",
            dedupe_key=f"ndr_ingested:{event.ndr_id}",
            summary=f"NDR {event.ndr_id} ingested ({event.reason_code}, attempt {event.attempt_no})",
            event_metadata={
                "ndr_id": event.ndr_id,
                "reason_code": event.reason_code,
                "attempt_no": event.attempt_no,
                "source": source,
            },
            occurred_at=event.attempted_at,
        )

        if commit:
            self._db.commit()
            self._db.refresh(record)
        return record, True

    async def sync_ndr_feed(
        self,
        *,
        status: Literal["open", "closed"] = "open",
        per_page: int = 50,
        max_pages: int | None = None,
    ) -> NDRSyncSummary:
        """Paginate GET /v1/ndr until `next_page` is null and persist uniquely."""
        if self._tms is None:
            raise RuntimeError("DelliveryTMSClient is required for NDR feed sync.")

        pages_fetched = 0
        events_fetched = 0
        events_inserted = 0
        duplicates_skipped = 0

        async for page in self._tms.iter_ndr_pages(
            status=status, per_page=per_page, max_pages=max_pages
        ):
            pages_fetched += 1
            if not page.data:
                continue
            for item in page.data:
                events_fetched += 1
                _, created = self.persist_ndr_event(
                    item, source="POLL", default_status=status, commit=False
                )
                if created:
                    events_inserted += 1
                else:
                    duplicates_skipped += 1
            self._db.commit()

        return NDRSyncSummary(
            pages_fetched=pages_fetched,
            events_fetched=events_fetched,
            events_inserted=events_inserted,
            duplicates_skipped=duplicates_skipped,
        )

    async def sync_ndr_by_awb(self, awb: str) -> list[NDREvent]:
        """Fetch GET /v1/ndr?awb={awb} and persist uniquely."""
        if self._tms is None:
            raise RuntimeError("DelliveryTMSClient is required for AWB lookup.")

        page = await self._tms.get_ndr_by_awb(awb)
        records: list[NDREvent] = []
        for item in page.data:
            rec, _ = self.persist_ndr_event(item, source="POLL", commit=False)
            records.append(rec)
        self._db.commit()
        return records

    def ingest_webhook_ndr_created(
        self, payload: WebhookNDRCreatedRequest
    ) -> tuple[WebhookEvent, bool]:
        """Persist incoming `ndr.created` webhook event without duplicate processing.

        Returns `(webhook_event, is_duplicate)`.
        """
        event_data = payload.data
        dedupe_basis = json.dumps(
            {
                "event": payload.event,
                "ndr_id": event_data.ndr_id,
                "awb": event_data.awb,
                "attempt_no": event_data.attempt_no,
            },
            sort_keys=True,
        )
        dedupe_key = hashlib.sha256(dedupe_basis.encode("utf-8")).hexdigest()

        existing_hook = self._db.execute(
            select(WebhookEvent).where(WebhookEvent.dedupe_key == dedupe_key)
        ).scalar_one_or_none()
        if existing_hook is not None:
            return existing_hook, True

        _, created = self.persist_ndr_event(
            event_data, source="WEBHOOK", default_status="open", commit=False
        )
        hook = WebhookEvent(
            event_type=payload.event,
            dedupe_key=dedupe_key,
            ndr_id=event_data.ndr_id,
            awb=event_data.awb,
            payload=redact_payload(payload.model_dump(mode="json")),
            processing_status="processed" if created else "duplicate_ndr",
        )
        self._db.add(hook)
        self._db.commit()
        self._db.refresh(hook)
        return hook, not created
