"""Public customer-facing web chat DTOs (zero API keys, zero raw phone/address PII)."""

from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, Field


class ChatMessageDTO(BaseModel):
    id: str
    direction: str  # INBOUND | OUTBOUND
    sender_type: str  # CUSTOMER | AGENT | HUMAN_OPS
    text: str
    created_at: datetime


class ChatSessionStartRequest(BaseModel):
    awb: str = Field(min_length=1, max_length=64)


class ChatPostMessageRequest(BaseModel):
    text: str = Field(min_length=1, max_length=2000)


class ChatSessionResponse(BaseModel):
    conversation_id: str
    awb: str
    state: str
    detected_language: str | None = None
    opted_out: bool = False
    human_takeover_active: bool = False
    resolution_outcome: str | None = None
    messages: list[ChatMessageDTO] = Field(default_factory=list)
