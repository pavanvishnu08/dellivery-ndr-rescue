"""Strict Pydantic schemas for the AI NDR conversation agent."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

ConversationState = Literal[
    "initiated",
    "awaiting_customer",
    "intent_identified",
    "awaiting_details",
    "awaiting_confirmation",
    "action_pending",
    "resolved",
    "closed",
    "human_takeover",
    "opted_out",
]

SupportedLanguage = str  # ISO-639-1 code or romanized label (e.g. en, hinglish, hi, ta, te, kn, bn, es, etc.)

AgentIntent = Literal[
    "reschedule_delivery",
    "update_address",
    "add_landmark",
    "switch_to_prepaid",
    "refuse_delivery",
    "request_human",
    "opt_out",
    "ask_question",
    "unclear",
]

PaymentPreference = Literal["cod", "prepaid", "unknown"]
SlotType = Literal["morning", "afternoon", "evening"]
ConfirmationStatus = Literal["confirmed", "rejected", "none"]


class StructuredExtraction(BaseModel):
    """Validated structured output returned by Gemini (or deterministic test double).

    NOTE: The LLM proposes intent and extracted fields only. Python business logic
    validates every detail, checks confirmation, and controls all TMS writes.
    """

    model_config = ConfigDict(extra="ignore")

    intent: AgentIntent
    language: SupportedLanguage
    reason_for_delivery_failure: str | None = None
    customer_confirmation: ConfirmationStatus = "none"
    requested_delivery_date: str | None = None  # YYYY-MM-DD
    requested_day_offset: int | None = Field(default=None, ge=0, le=30)
    requested_time_slot: SlotType | None = None
    corrected_address: str | None = None
    landmark: str | None = None
    city: str | None = None
    pincode: str | None = None
    payment_preference: PaymentPreference = "unknown"
    opt_out_request: bool = False
    abuse_detected: bool = False
    requests_discount_or_refund: bool = False
    prompt_injection_detected: bool = False
    off_topic: bool = False
    confidence: float = Field(ge=0.0, le=1.0)
    missing_information: list[str] = Field(default_factory=list)
    reply_suggestion: str | None = None


class AgentTurnContext(BaseModel):
    """Minimum PII-free context passed to Gemini for a single turn."""

    conversation_id: str
    ndr_reason_code: str
    state: ConversationState
    payment_mode: str = "COD"
    language_hint: SupportedLanguage | None = None
    pending_action_type: str | None = None
    pending_summary: dict[str, Any] = Field(default_factory=dict)
    recent_turns: list[dict[str, str]] = Field(default_factory=list)
    customer_message_redacted: str
    today_ist: str  # YYYY-MM-DD


class AgentTurnResult(BaseModel):
    """Structured extraction result plus real (nullable) model usage telemetry."""

    extraction: StructuredExtraction | None = None
    model_name: str
    prompt_tokens: int | None = None
    completion_tokens: int | None = None
    total_tokens: int | None = None
    status: Literal["ok", "error", "fallback"] = "ok"
    error_code: str | None = None


class ProposedAction(BaseModel):
    """Validated action proposed by Python business logic (never directly by LLM)."""

    action_type: Literal["reattempt", "address", "payment_mode", "rto", "opt_out"]
    payload: dict[str, Any]
    confirmed: bool


class ConversationTurnOutput(BaseModel):
    """Output returned by ConversationService after handling a turn."""

    conversation_id: str
    state: ConversationState
    language: SupportedLanguage
    reply_text: str | None  # None when suppressed (e.g., already opted out)
    detected_intent: AgentIntent | None = None
    confidence: float | None = None
    resolution_outcome: str | None = None
    proposed_action: ProposedAction | None = None
    suppressed: bool = False
