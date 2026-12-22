"""SQLAlchemy 2.0 ORM models for Day 2 TMS integration and audit persistence.

Portable across PostgreSQL (production) and SQLite (isolated tests).
"""

from __future__ import annotations

import uuid
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import (
    JSON,
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    SmallInteger,
    String,
    Text,
    UniqueConstraint,
    event,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, TimestampMixin


def _uuid_str() -> str:
    return str(uuid.uuid4())


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


class BrandConfiguration(TimestampMixin, Base):
    """Per-brand configuration and pilot policy defaults."""

    __tablename__ = "brand_configurations"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid_str)
    brand_code: Mapped[str] = mapped_column(String(64), unique=True, nullable=False, index=True)
    display_name: Mapped[str] = mapped_column(String(128), nullable=False)
    pilot_enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    default_language: Mapped[str] = mapped_column(String(16), nullable=False, default="en")
    max_reminders: Mapped[int] = mapped_column(SmallInteger, nullable=False, default=1)
    allow_prepaid_switch: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    forbidden_promises: Mapped[list[str]] = mapped_column(
        JSON, nullable=False, default=lambda: ["discount", "refund", "free_delivery"]
    )
    ops_contact_text: Mapped[str | None] = mapped_column(String(255), nullable=True)

    shipments: Mapped[list[Shipment]] = relationship(back_populates="brand")


class Shipment(TimestampMixin, Base):
    """Canonical shipment record keyed by unique AWB."""

    __tablename__ = "shipments"
    __table_args__ = (
        CheckConstraint("cod_amount_paise >= 0", name="ck_shipments_cod_non_negative"),
        Index("ix_shipments_status_updated", "status", "updated_at"),
        Index("ix_shipments_brand_status", "brand_id", "status"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid_str)
    awb: Mapped[str] = mapped_column(String(64), unique=True, nullable=False, index=True)
    tenant_key_hash: Mapped[str | None] = mapped_column(String(64), nullable=True)
    brand_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("brand_configurations.id"), nullable=False
    )
    payment_mode: Mapped[str] = mapped_column(String(16), nullable=False, default="COD")
    cod_amount_paise: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    customer_phone_hash: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    preferred_language: Mapped[str | None] = mapped_column(String(16), nullable=True)
    address_landmark: Mapped[str | None] = mapped_column(String(255), nullable=True)
    address_city: Mapped[str] = mapped_column(String(64), nullable=False, default="")
    address_pincode: Mapped[str] = mapped_column(String(16), nullable=False, default="")
    items_summary: Mapped[list[dict[str, Any]]] = mapped_column(JSON, nullable=False, default=list)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="NDR")
    attempt_count: Mapped[int] = mapped_column(SmallInteger, nullable=False, default=1)
    next_attempt_date: Mapped[str | None] = mapped_column(String(10), nullable=True)
    next_attempt_slot: Mapped[str | None] = mapped_column(String(16), nullable=True)
    payment_link: Mapped[str | None] = mapped_column(String(512), nullable=True)
    opted_out: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    delivered_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    rto_confirmed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )

    brand: Mapped[BrandConfiguration] = relationship(back_populates="shipments")
    ndr_events: Mapped[list[NDREvent]] = relationship(back_populates="shipment")
    actions: Mapped[list[ShipmentAction]] = relationship(back_populates="shipment")
    timeline_entries: Mapped[list[ShipmentTimeline]] = relationship(back_populates="shipment")


class NDREvent(Base):
    """Immutable snapshot of an NDR event ingested via polling, webhook, or sandbox creation."""

    __tablename__ = "ndr_events"
    __table_args__ = (
        CheckConstraint("attempt_no >= 1", name="ck_ndr_events_attempt_no_pos"),
        UniqueConstraint("shipment_id", "attempt_no", name="ux_ndr_events_shipment_attempt"),
        Index("ix_ndr_events_attempted_at", "attempted_at"),
        Index("ix_ndr_events_reason_code", "reason_code"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid_str)
    shipment_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("shipments.id"), nullable=False
    )
    ndr_id: Mapped[str] = mapped_column(String(64), unique=True, nullable=False, index=True)
    source: Mapped[str] = mapped_column(String(16), nullable=False)  # POLL | WEBHOOK | SANDBOX
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="open")
    reason_code: Mapped[str] = mapped_column(String(64), nullable=False)
    courier_remark: Mapped[str | None] = mapped_column(String(255), nullable=True)
    attempt_no: Mapped[int] = mapped_column(SmallInteger, nullable=False, default=1)
    attempted_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    raw_payload: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    ingested_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utc_now
    )

    shipment: Mapped[Shipment] = relationship(back_populates="ndr_events")


class ShipmentAction(TimestampMixin, Base):
    """Persisted TMS write action and idempotency key lifecycle tracker.

    Allowed statuses: pending | processing | succeeded | failed | unknown
    """

    __tablename__ = "shipment_actions"
    __table_args__ = (
        CheckConstraint(
            "status IN ('pending', 'processing', 'succeeded', 'failed', 'unknown')",
            name="ck_shipment_actions_status",
        ),
        Index("ix_shipment_actions_status_updated", "status", "updated_at"),
        Index("ix_shipment_actions_shipment_action", "shipment_id", "action_type"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid_str)
    shipment_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("shipments.id"), nullable=False
    )
    ndr_event_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("ndr_events.id"), nullable=True
    )
    action_type: Mapped[str] = mapped_column(
        String(32), nullable=False
    )  # reattempt | address | payment_mode | rto | opt_out
    idempotency_key: Mapped[str] = mapped_column(
        String(128), unique=True, nullable=False, index=True
    )
    request_payload: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="pending")
    attempt_count: Mapped[int] = mapped_column(SmallInteger, nullable=False, default=0)
    tms_response_code: Mapped[int | None] = mapped_column(Integer, nullable=True)
    tms_response_body: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)
    last_error: Mapped[str | None] = mapped_column(Text, nullable=True)
    executed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    reconciled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    shipment: Mapped[Shipment] = relationship(back_populates="actions")


class ShipmentTimeline(Base):
    """Append-only chronological audit history for shipments and TMS events."""

    __tablename__ = "shipment_timeline"
    __table_args__ = (
        Index("ix_shipment_timeline_shipment_id", "shipment_id", "id"),
        Index("ix_shipment_timeline_event_type", "event_type", "occurred_at"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    shipment_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("shipments.id"), nullable=False
    )
    actor_type: Mapped[str] = mapped_column(
        String(16), nullable=False
    )  # SYSTEM | TMS | WEBHOOK | HUMAN_OPS | RULE_ENGINE
    event_type: Mapped[str] = mapped_column(String(64), nullable=False)
    dedupe_key: Mapped[str | None] = mapped_column(String(128), unique=True, nullable=True)
    summary: Mapped[str] = mapped_column(String(512), nullable=False)
    event_metadata: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    occurred_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utc_now
    )

    shipment: Mapped[Shipment] = relationship(back_populates="timeline_entries")


class WebhookEvent(Base):
    """Deduplicated inbox of received TMS webhook deliveries."""

    __tablename__ = "webhook_events"
    __table_args__ = (Index("ix_webhook_events_type_received", "event_type", "received_at"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid_str)
    event_type: Mapped[str] = mapped_column(String(64), nullable=False)
    dedupe_key: Mapped[str] = mapped_column(String(128), unique=True, nullable=False, index=True)
    ndr_id: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    awb: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    payload: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    processing_status: Mapped[str] = mapped_column(String(24), nullable=False, default="processed")
    received_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utc_now
    )


@event.listens_for(ShipmentTimeline, "before_update")
def _prevent_timeline_update(_mapper: Any, _connection: Any, _target: Any) -> None:
    raise ValueError("shipment_timeline is append-only; UPDATE is prohibited.")


@event.listens_for(ShipmentTimeline, "before_delete")
def _prevent_timeline_delete(_mapper: Any, _connection: Any, _target: Any) -> None:
    raise ValueError("shipment_timeline is append-only; DELETE is prohibited.")
