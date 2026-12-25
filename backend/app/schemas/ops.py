"""Pydantic schemas for the Day 5 Operations Console backend APIs."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field


class MetricDefinition(BaseModel):
    key: str
    label: str
    formula: str
    note: str


class OpsOverviewMetrics(BaseModel):
    contact_rate_pct: float | None = None
    resolution_rate_pct: float | None = None
    reattempt_scheduling_rate_pct: float | None = None
    actual_reattempt_success_rate_pct: float | None = None
    confirmed_rto_rate_pct: float | None = None
    median_resolution_time_minutes: float | None = None
    ai_cost_per_conversation_inr: float | None = None
    ai_cost_per_resolved_conversation_inr: float | None = None
    cost_per_rescued_shipment_inr: float | None = None
    priced_ai_requests: int = 0
    total_ai_requests: int = 0
    definitions: list[MetricDefinition]


class OpsOverviewResponse(BaseModel):
    date_from: str | None = None
    date_to: str | None = None
    # Operational counts (separate from verified delivery outcomes)
    total_open_ndrs: int
    contacted_customers: int
    awaiting_customer_response: int
    resolved_conversations: int
    reattempts_scheduled: int
    address_updates: int
    confirmed_rtos: int
    opt_outs: int
    human_takeovers_active: int
    # Verified delivery outcomes ONLY
    verified_delivered_shipments: int
    metrics: OpsOverviewMetrics
    data_notice: str


class ShipmentListItem(BaseModel):
    awb: str
    brand: str
    customer_masked: str
    ndr_reason: str | None = None
    language: str | None = None
    shipment_status: str
    conversation_id: str | None = None
    conversation_status: str | None = None
    last_activity: datetime
    assigned_operator: str | None = None
    human_takeover_active: bool = False
    opted_out: bool = False
    attempt_count: int = 1
    cod_amount_inr: float = 0.0
    recommended_next_action: str


class PaginatedShipmentsResponse(BaseModel):
    items: list[ShipmentListItem]
    page: int
    per_page: int
    total: int
    total_pages: int


class MessageItem(BaseModel):
    id: str
    seq_no: int
    direction: str
    sender_type: str
    text: str
    detected_intent: str | None = None
    detected_language: str | None = None
    confidence: float | None = None
    created_at: datetime


class TimelineItem(BaseModel):
    event_id: int
    awb: str
    event_type: str
    timestamp: str
    actor: str
    source: str | None = None
    summary: str
    metadata: dict[str, Any] = Field(default_factory=dict)


class ActionItem(BaseModel):
    id: str
    action_type: str
    status: str
    idempotency_key: str
    attempt_count: int
    tms_response_code: int | None = None
    last_error: str | None = None
    executed_at: datetime | None = None
    reconciled_at: datetime | None = None
    created_at: datetime
    updated_at: datetime
    can_reconcile: bool = False
    can_retry: bool = False


class TakeoverRecordItem(BaseModel):
    id: str
    assigned_operator: str
    reason: str
    previous_state: str | None = None
    status: str
    notes: str | None = None
    taken_over_at: datetime
    released_at: datetime | None = None
    released_by: str | None = None
    release_notes: str | None = None


class ReminderItem(BaseModel):
    id: str
    reminder_no: int
    scheduled_for: datetime
    sent_at: datetime | None = None
    status: str


class NDREventSummary(BaseModel):
    ndr_id: str
    source: str
    status: str
    reason_code: str
    courier_remark: str | None = None
    attempt_no: int
    attempted_at: datetime


class ConversationSummary(BaseModel):
    id: str
    state: str
    channel: str
    detected_language: str | None = None
    last_intent: str | None = None
    last_confidence: float | None = None
    resolution_outcome: str | None = None
    human_takeover_active: bool = False
    reminder_count: int = 0
    pending_action_type: str | None = None
    extracted_fields: dict[str, Any] = Field(default_factory=dict)
    confirmation_status: Literal["not_requested", "awaiting_confirmation", "confirmed", "not_applicable"]
    started_at: datetime
    first_outbound_at: datetime | None = None
    resolved_at: datetime | None = None


class ShipmentDetailResponse(BaseModel):
    awb: str
    brand: str
    customer_masked: str
    shipment_status: str
    payment_mode: str
    cod_amount_inr: float
    address_city: str
    address_pincode: str
    address_landmark: str | None = None
    next_attempt_date: str | None = None
    next_attempt_slot: str | None = None
    opted_out: bool
    delivered_at: datetime | None = None
    rto_confirmed_at: datetime | None = None
    attempt_count: int
    recommended_next_action: str
    ndr_events: list[NDREventSummary] = Field(default_factory=list)
    conversation: ConversationSummary | None = None
    messages: list[MessageItem] = Field(default_factory=list)
    timeline: list[TimelineItem] = Field(default_factory=list)
    actions: list[ActionItem] = Field(default_factory=list)
    takeover_history: list[TakeoverRecordItem] = Field(default_factory=list)
    reminders: list[ReminderItem] = Field(default_factory=list)


class TakeoverRequest(BaseModel):
    assigned_operator: str = Field(min_length=1, max_length=128)
    reason: str = Field(min_length=1, max_length=128)
    notes: str | None = Field(default=None, max_length=1000)


class ResumeAutomationRequest(BaseModel):
    released_by: str = Field(min_length=1, max_length=128)
    notes: str | None = Field(default=None, max_length=1000)


class OperatorMessageRequest(BaseModel):
    operator: str = Field(min_length=1, max_length=128)
    text: str = Field(min_length=1, max_length=2000)


class ActionRetryRequest(BaseModel):
    payload: dict[str, Any] = Field(default_factory=dict)


class ActionMutationResponse(BaseModel):
    action: ActionItem
    message: str


class OperatorMessageResponse(BaseModel):
    message: MessageItem
    conversation_state: str
