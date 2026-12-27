"""Add encrypted eval_sessions table for restart-safe evaluator state.

Revision ID: 0004_eval_sessions_table
Revises: 0003_day4_safety_tables
Create Date: 2026-12-27
"""

from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0004_eval_sessions_table"
down_revision: Union[str, None] = "0003_day4_safety_tables"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "eval_sessions",
        sa.Column(
            "conversation_id",
            sa.String(length=36),
            sa.ForeignKey("conversations.id"),
            primary_key=True,
        ),
        sa.Column("awb", sa.String(length=64), nullable=False),
        sa.Column("ndr_event_id", sa.String(length=36), nullable=True),
        sa.Column("tms_api_key_enc", sa.Text(), nullable=False),
        sa.Column("known_phone_enc", sa.Text(), nullable=True),
        sa.Column("known_name_enc", sa.Text(), nullable=True),
        sa.Column("known_address_enc", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index("ix_eval_sessions_awb", "eval_sessions", ["awb"])


def downgrade() -> None:
    op.drop_table("eval_sessions")
