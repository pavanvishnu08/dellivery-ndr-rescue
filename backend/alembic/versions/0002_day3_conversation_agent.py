"""Day 3 conversation agent, messages, opt-outs, and AI usage log tables.

Revision ID: 0002_day3_conversation_agent
Revises: 0001_day2_tms_integration
Create Date: 2026-12-23
"""

from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0002_day3_conversation_agent"
down_revision: Union[str, None] = "0001_day2_tms_integration"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "conversations",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("external_ref", sa.String(length=64), nullable=True),
        sa.Column("shipment_id", sa.String(length=36), sa.ForeignKey("shipments.id"), nullable=False),
        sa.Column("ndr_event_id", sa.String(length=36), sa.ForeignKey("ndr_events.id"), nullable=True),
        sa.Column("channel", sa.String(length=32), nullable=False, server_default="EVAL"),
        sa.Column("detected_language", sa.String(length=16), nullable=True),
        sa.Column("state", sa.String(length=32), nullable=False, server_default="initiated"),
        sa.Column("pending_action_type", sa.String(length=32), nullable=True),
        sa.Column("pending_action_payload", sa.JSON(), nullable=True),
        sa.Column("resolution_outcome", sa.String(length=32), nullable=True),
        sa.Column("last_intent", sa.String(length=64), nullable=True),
        sa.Column("last_confidence", sa.Float(), nullable=True),
        sa.Column("reminder_count", sa.SmallInteger(), nullable=False, server_default="0"),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("first_outbound_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("resolved_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "state IN ('initiated','awaiting_customer','intent_identified','awaiting_details',"
            "'awaiting_confirmation','action_pending','resolved','closed','human_takeover','opted_out')",
            name="ck_conversations_state",
        ),
        sa.UniqueConstraint("external_ref", name="uq_conversations_external_ref"),
    )
    op.create_index("ix_conversations_state_updated", "conversations", ["state", "updated_at"])
    op.create_index("ix_conversations_shipment_id", "conversations", ["shipment_id"])

    op.create_table(
        "messages",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column(
            "conversation_id", sa.String(length=36), sa.ForeignKey("conversations.id"), nullable=False
        ),
        sa.Column("direction", sa.String(length=16), nullable=False),
        sa.Column("sender_type", sa.String(length=16), nullable=False),
        sa.Column("seq_no", sa.Integer(), nullable=False),
        sa.Column("text", sa.Text(), nullable=False),
        sa.Column("redacted_text", sa.Text(), nullable=True),
        sa.Column("detected_intent", sa.String(length=64), nullable=True),
        sa.Column("detected_language", sa.String(length=16), nullable=True),
        sa.Column("confidence", sa.Float(), nullable=True),
        sa.Column("model_name", sa.String(length=64), nullable=True),
        sa.Column("prompt_tokens", sa.Integer(), nullable=True),
        sa.Column("completion_tokens", sa.Integer(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("conversation_id", "seq_no", name="ux_messages_conv_seq"),
    )
    op.create_index("ix_messages_conv_created", "messages", ["conversation_id", "created_at"])

    op.create_table(
        "customer_opt_outs",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("phone_hash", sa.String(length=64), nullable=False),
        sa.Column(
            "source_conversation_id",
            sa.String(length=36),
            sa.ForeignKey("conversations.id"),
            nullable=True,
        ),
        sa.Column("trigger_phrase", sa.String(length=255), nullable=True),
        sa.Column("tms_synced", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("opted_out_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("phone_hash", name="uq_customer_opt_outs_phone_hash"),
    )
    op.create_index("ix_customer_opt_outs_phone_hash", "customer_opt_outs", ["phone_hash"])

    op.create_table(
        "ai_usage_logs",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column(
            "conversation_id", sa.String(length=36), sa.ForeignKey("conversations.id"), nullable=False
        ),
        sa.Column("model_name", sa.String(length=64), nullable=False),
        sa.Column("request_count", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("prompt_tokens", sa.Integer(), nullable=True),
        sa.Column("completion_tokens", sa.Integer(), nullable=True),
        sa.Column("total_tokens", sa.Integer(), nullable=True),
        sa.Column("estimated_cost_inr", sa.Float(), nullable=True),
        sa.Column("status", sa.String(length=24), nullable=False, server_default="ok"),
        sa.Column("error_code", sa.String(length=64), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index(
        "ix_ai_usage_logs_conv_created", "ai_usage_logs", ["conversation_id", "created_at"]
    )
    op.create_index("ix_ai_usage_logs_model_created", "ai_usage_logs", ["model_name", "created_at"])


def downgrade() -> None:
    op.drop_table("ai_usage_logs")
    op.drop_table("customer_opt_outs")
    op.drop_table("messages")
    op.drop_table("conversations")
