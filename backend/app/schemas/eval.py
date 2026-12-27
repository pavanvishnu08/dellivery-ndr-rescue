"""Exact evaluator endpoint Pydantic contracts (LOCKED — do not modify shapes)."""

from __future__ import annotations

from pydantic import BaseModel, Field


class EvalMessage(BaseModel):
    text: str


class EvalCreateConversationRequest(BaseModel):
    awb: str = Field(min_length=1, max_length=64)
    tms_api_key: str = Field(min_length=1)


class EvalCreateConversationResponse(BaseModel):
    conversation_id: str
    messages: list[EvalMessage]


class EvalPostMessageRequest(BaseModel):
    text: str = Field(min_length=1, max_length=4000)


class EvalPostMessageResponse(BaseModel):
    messages: list[EvalMessage]
