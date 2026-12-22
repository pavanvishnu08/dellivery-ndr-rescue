"""Day 2 TMS integration tables and append-only shipment_timeline trigger.

Revision ID: 0001_day2_tms_integration
Revises:
Create Date: 2026-12-22
"""

from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0001_day2_tms_integration"
down_revision: Union[str, None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "brand_configurations",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("brand_code", sa.String(length=64), nullable=False),
        sa.Column("display_name", sa.String(length=128), nullable=False),
        sa.Column("pilot_enabled", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("default_language", sa.String(length=16), nullable=False, server_default="en"),
        sa.Column("max_reminders", sa.SmallInteger(), nullable=False, server_default="1"),
        sa.Column("allow_prepaid_switch", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("forbidden_promises", sa.JSON(), nullable=False),
        sa.Column("ops_contact_text", sa.String(length=255), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("brand_code", name="uq_brand_configurations_brand_code"),
    )
    op.create_index("ix_brand_configurations_brand_code", "brand_configurations", ["brand_code"])

    op.create_table(
        "shipments",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("awb", sa.String(length=64), nullable=False),
        sa.Column("tenant_key_hash", sa.String(length=64), nullable=True),
        sa.Column("brand_id", sa.String(length=36), sa.ForeignKey("brand_configurations.id"), nullable=False),
        sa.Column("payment_mode", sa.String(length=16), nullable=False, server_default="COD"),
        sa.Column("cod_amount_paise", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("customer_phone_hash", sa.String(length=64), nullable=True),
        sa.Column("preferred_language", sa.String(length=16), nullable=True),
        sa.Column("address_landmark", sa.String(length=255), nullable=True),
        sa.Column("address_city", sa.String(length=64), nullable=False, server_default=""),
        sa.Column("address_pincode", sa.String(length=16), nullable=False, server_default=""),
        sa.Column("items_summary", sa.JSON(), nullable=False),
        sa.Column("status", sa.String(length=32), nullable=False, server_default="NDR"),
        sa.Column("attempt_count", sa.SmallInteger(), nullable=False, server_default="1"),
        sa.Column("next_attempt_date", sa.String(length=10), nullable=True),
        sa.Column("next_attempt_slot", sa.String(length=16), nullable=True),
        sa.Column("payment_link", sa.String(length=512), nullable=True),
        sa.Column("opted_out", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("delivered_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("rto_confirmed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("cod_amount_paise >= 0", name="ck_shipments_cod_non_negative"),
        sa.UniqueConstraint("awb", name="uq_shipments_awb"),
    )
    op.create_index("ix_shipments_awb", "shipments", ["awb"])
    op.create_index("ix_shipments_customer_phone_hash", "shipments", ["customer_phone_hash"])
    op.create_index("ix_shipments_status_updated", "shipments", ["status", "updated_at"])
    op.create_index("ix_shipments_brand_status", "shipments", ["brand_id", "status"])

    op.create_table(
        "ndr_events",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("shipment_id", sa.String(length=36), sa.ForeignKey("shipments.id"), nullable=False),
        sa.Column("ndr_id", sa.String(length=64), nullable=False),
        sa.Column("source", sa.String(length=16), nullable=False),
        sa.Column("status", sa.String(length=16), nullable=False, server_default="open"),
        sa.Column("reason_code", sa.String(length=64), nullable=False),
        sa.Column("courier_remark", sa.String(length=255), nullable=True),
        sa.Column("attempt_no", sa.SmallInteger(), nullable=False, server_default="1"),
        sa.Column("attempted_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("raw_payload", sa.JSON(), nullable=False),
        sa.Column("ingested_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("attempt_no >= 1", name="ck_ndr_events_attempt_no_pos"),
        sa.UniqueConstraint("ndr_id", name="uq_ndr_events_ndr_id"),
        sa.UniqueConstraint("shipment_id", "attempt_no", name="ux_ndr_events_shipment_attempt"),
    )
    op.create_index("ix_ndr_events_ndr_id", "ndr_events", ["ndr_id"])
    op.create_index("ix_ndr_events_attempted_at", "ndr_events", ["attempted_at"])
    op.create_index("ix_ndr_events_reason_code", "ndr_events", ["reason_code"])

    op.create_table(
        "shipment_actions",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("shipment_id", sa.String(length=36), sa.ForeignKey("shipments.id"), nullable=False),
        sa.Column("ndr_event_id", sa.String(length=36), sa.ForeignKey("ndr_events.id"), nullable=True),
        sa.Column("action_type", sa.String(length=32), nullable=False),
        sa.Column("idempotency_key", sa.String(length=128), nullable=False),
        sa.Column("request_payload", sa.JSON(), nullable=False),
        sa.Column("status", sa.String(length=24), nullable=False, server_default="pending"),
        sa.Column("attempt_count", sa.SmallInteger(), nullable=False, server_default="0"),
        sa.Column("tms_response_code", sa.Integer(), nullable=True),
        sa.Column("tms_response_body", sa.JSON(), nullable=True),
        sa.Column("last_error", sa.Text(), nullable=True),
        sa.Column("executed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("reconciled_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "status IN ('pending', 'processing', 'succeeded', 'failed', 'unknown')",
            name="ck_shipment_actions_status",
        ),
        sa.UniqueConstraint("idempotency_key", name="uq_shipment_actions_idempotency_key"),
    )
    op.create_index("ix_shipment_actions_idempotency_key", "shipment_actions", ["idempotency_key"])
    op.create_index("ix_shipment_actions_status_updated", "shipment_actions", ["status", "updated_at"])
    op.create_index(
        "ix_shipment_actions_shipment_action", "shipment_actions", ["shipment_id", "action_type"]
    )

    op.create_table(
        "shipment_timeline",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("shipment_id", sa.String(length=36), sa.ForeignKey("shipments.id"), nullable=False),
        sa.Column("actor_type", sa.String(length=16), nullable=False),
        sa.Column("event_type", sa.String(length=64), nullable=False),
        sa.Column("dedupe_key", sa.String(length=128), nullable=True),
        sa.Column("summary", sa.String(length=512), nullable=False),
        sa.Column("event_metadata", sa.JSON(), nullable=False),
        sa.Column("occurred_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("dedupe_key", name="uq_shipment_timeline_dedupe_key"),
    )
    op.create_index("ix_shipment_timeline_shipment_id", "shipment_timeline", ["shipment_id", "id"])
    op.create_index(
        "ix_shipment_timeline_event_type", "shipment_timeline", ["event_type", "occurred_at"]
    )

    op.create_table(
        "webhook_events",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("event_type", sa.String(length=64), nullable=False),
        sa.Column("dedupe_key", sa.String(length=128), nullable=False),
        sa.Column("ndr_id", sa.String(length=64), nullable=True),
        sa.Column("awb", sa.String(length=64), nullable=True),
        sa.Column("payload", sa.JSON(), nullable=False),
        sa.Column("processing_status", sa.String(length=24), nullable=False, server_default="processed"),
        sa.Column("received_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("dedupe_key", name="uq_webhook_events_dedupe_key"),
    )
    op.create_index("ix_webhook_events_dedupe_key", "webhook_events", ["dedupe_key"])
    op.create_index("ix_webhook_events_ndr_id", "webhook_events", ["ndr_id"])
    op.create_index("ix_webhook_events_awb", "webhook_events", ["awb"])
    op.create_index(
        "ix_webhook_events_type_received", "webhook_events", ["event_type", "received_at"]
    )

    # Enforce append-only shipment_timeline at DB level in PostgreSQL
    if op.get_bind().dialect.name == "postgresql":
        op.execute(
            """
            CREATE OR REPLACE FUNCTION prevent_shipment_timeline_mutation()
            RETURNS TRIGGER AS $$
            BEGIN
                RAISE EXCEPTION 'shipment_timeline is append-only; % is prohibited', TG_OP;
            END;
            $$ LANGUAGE plpgsql;
            """
        )
        op.execute(
            """
            CREATE TRIGGER trg_shipment_timeline_append_only
            BEFORE UPDATE OR DELETE ON shipment_timeline
            FOR EACH ROW EXECUTE FUNCTION prevent_shipment_timeline_mutation();
            """
        )


def downgrade() -> None:
    if op.get_bind().dialect.name == "postgresql":
        op.execute("DROP TRIGGER IF EXISTS trg_shipment_timeline_append_only ON shipment_timeline;")
        op.execute("DROP FUNCTION IF EXISTS prevent_shipment_timeline_mutation();")

    op.drop_table("webhook_events")
    op.drop_table("shipment_timeline")
    op.drop_table("shipment_actions")
    op.drop_table("ndr_events")
    op.drop_table("shipments")
    op.drop_table("brand_configurations")
