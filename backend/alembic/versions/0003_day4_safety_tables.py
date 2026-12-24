"""Day 4 safety tables: human_takeovers, reminders, timeline awb/source, takeover flag.

Revision ID: 0003_day4_safety_tables
Revises: 0002_day3_conversation_agent
Create Date: 2026-12-24
"""

from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0003_day4_safety_tables"
down_revision: Union[str, None] = "0002_day3_conversation_agent"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("shipment_timeline", sa.Column("awb", sa.String(length=64), nullable=True))
    op.add_column("shipment_timeline", sa.Column("source", sa.String(length=32), nullable=True))
    op.create_index("ix_shipment_timeline_awb", "shipment_timeline", ["awb"])

    op.add_column(
        "conversations",
        sa.Column(
            "human_takeover_active",
            sa.Boolean(),
            nullable=False,
            server_default=sa.false(),
        ),
    )

    op.create_table(
        "human_takeovers",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column(
            "conversation_id",
            sa.String(length=36),
            sa.ForeignKey("conversations.id"),
            nullable=False,
        ),
        sa.Column("assigned_operator", sa.String(length=128), nullable=False),
        sa.Column("reason", sa.String(length=128), nullable=False),
        sa.Column("previous_state", sa.String(length=32), nullable=True),
        sa.Column("status", sa.String(length=24), nullable=False, server_default="active"),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("taken_over_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("released_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("released_by", sa.String(length=128), nullable=True),
        sa.Column("release_notes", sa.Text(), nullable=True),
        sa.CheckConstraint("status IN ('active', 'released')", name="ck_human_takeovers_status"),
    )
    op.create_index(
        "ix_human_takeovers_conv_status", "human_takeovers", ["conversation_id", "status"]
    )

    op.create_table(
        "reminders",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("shipment_id", sa.String(length=36), sa.ForeignKey("shipments.id"), nullable=False),
        sa.Column(
            "conversation_id",
            sa.String(length=36),
            sa.ForeignKey("conversations.id"),
            nullable=False,
        ),
        sa.Column("reminder_no", sa.SmallInteger(), nullable=False, server_default="1"),
        sa.Column("scheduled_for", sa.DateTime(timezone=True), nullable=False),
        sa.Column("sent_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("status", sa.String(length=32), nullable=False, server_default="scheduled"),
        sa.Column("message_text", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("reminder_no = 1", name="ck_reminders_max_one"),
        sa.CheckConstraint(
            "status IN ('scheduled','sent','cancelled_replied','cancelled_optout',"
            "'cancelled_takeover','cancelled_resolved','cancelled_ineligible')",
            name="ck_reminders_status",
        ),
        sa.UniqueConstraint("conversation_id", "reminder_no", name="ux_reminders_conv_no"),
    )
    op.create_index("ix_reminders_status_scheduled", "reminders", ["status", "scheduled_for"])


def downgrade() -> None:
    op.drop_table("reminders")
    op.drop_table("human_takeovers")
    op.drop_column("conversations", "human_takeover_active")
    op.drop_index("ix_shipment_timeline_awb", table_name="shipment_timeline")
    op.drop_column("shipment_timeline", "source")
    op.drop_column("shipment_timeline", "awb")
