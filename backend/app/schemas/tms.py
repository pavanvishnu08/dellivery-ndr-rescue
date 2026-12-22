"""Pydantic schemas aligned with observed Dellivery TMS sandbox responses and docs.

Every field mirrors what was documented at https://d2fx6o52qv8n2b.cloudfront.net/
and observed directly from sandbox responses on 2026-12-22.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator


class TMSAddress(BaseModel):
    model_config = ConfigDict(extra="allow")

    line1: str
    city: str
    pincode: str
    landmark: str | None = None


class TMSCustomer(BaseModel):
    model_config = ConfigDict(extra="allow")

    name: str
    phone: str | None = None
    preferred_language: str | None = None


class TMSItem(BaseModel):
    model_config = ConfigDict(extra="allow")

    sku: str
    name: str
    qty: int = Field(ge=1)


class TMSNDREvent(BaseModel):
    model_config = ConfigDict(extra="allow")

    ndr_id: str
    awb: str
    brand: str
    reason_code: str
    courier_remark: str | None = None
    attempt_no: int = Field(ge=1)
    attempted_at: datetime
    payment_mode: str
    cod_amount: int = Field(ge=0)
    customer: TMSCustomer
    address: TMSAddress
    items: list[TMSItem] = Field(default_factory=list)
    status: str | None = None  # Observed on GET /v1/ndr?awb=...


class TMSNDRPage(BaseModel):
    model_config = ConfigDict(extra="allow")

    data: list[TMSNDREvent] = Field(default_factory=list)
    page: int = Field(ge=1)
    per_page: int = Field(ge=1)
    total: int = Field(ge=0)
    next_page: int | None = None


class TMSNextAttempt(BaseModel):
    model_config = ConfigDict(extra="allow")

    date: str
    slot: Literal["morning", "afternoon", "evening"] | str


class TMSTimelineEntry(BaseModel):
    model_config = ConfigDict(extra="allow")

    at: str
    event: str
    detail: str = ""


class TMSShipment(BaseModel):
    model_config = ConfigDict(extra="allow")

    awb: str
    brand: str
    status: str
    payment_mode: str
    cod_amount: int = Field(ge=0)
    address: TMSAddress
    next_attempt: TMSNextAttempt | None = None
    opted_out: bool = False
    timeline: list[TMSTimelineEntry] = Field(default_factory=list)


class TMSWriteResponse(BaseModel):
    """Observed response shape across reattempt, address, payment-mode, rto, and opt-out."""

    model_config = ConfigDict(extra="allow")

    awb: str
    status: str
    next_attempt: TMSNextAttempt | None = None
    address: TMSAddress
    payment_mode: str
    payment_link: str | None = None
    opted_out: bool = False


class TMSPincodeResponse(BaseModel):
    model_config = ConfigDict(extra="allow")

    pincode: str
    valid: bool
    serviceable: bool


class TMSWebhookRegistrationRequest(BaseModel):
    url: str


class TMSWebhookRegistrationResponse(BaseModel):
    model_config = ConfigDict(extra="allow")

    url: str


class TMSSandboxTenantRequest(BaseModel):
    name: str = Field(min_length=1, max_length=128)


class TMSSandboxTenantResponse(BaseModel):
    model_config = ConfigDict(extra="allow")

    tenant_id: str
    api_key: str
    ndr_events: int


class TMSSandboxNDRRequest(BaseModel):
    reason_code: str = Field(min_length=1)
    language: str = Field(min_length=2, max_length=16)
    customer_name: str = Field(min_length=1, max_length=128)


class TMSReattemptRequest(BaseModel):
    date: str = Field(pattern=r"^\d{4}-\d{2}-\d{2}$")
    slot: Literal["morning", "afternoon", "evening"]
    note: str = ""


class TMSAddressUpdateRequest(BaseModel):
    line1: str = Field(min_length=1, max_length=255)
    landmark: str = Field(min_length=1, max_length=255)
    city: str = Field(min_length=1, max_length=64)
    pincode: str

    @field_validator("pincode")
    @classmethod
    def _validate_pincode_digits(cls, value: str) -> str:
        cleaned = value.strip()
        if not (len(cleaned) == 6 and cleaned.isdigit()):
            raise ValueError("pincode must be a 6-digit number")
        return cleaned


class TMSPaymentModeRequest(BaseModel):
    mode: Literal["prepaid"] = "prepaid"


class TMSRTORequest(BaseModel):
    reason: str = Field(min_length=1, max_length=255)


class TMSOptOutRequest(BaseModel):
    """Empty body per documented POST /v1/shipments/{awb}/opt-out {} contract."""


class WebhookNDRCreatedRequest(BaseModel):
    """Minimal validated envelope for incoming ndr.created webhook deliveries.

    NOTE: The TMS sandbox docs state POST /v1/webhooks receives `ndr.created` events
    but do not publish an explicit wrapper schema or signature header. We accept
    `event` + `data` (containing the documented NDR event fields) and preserve extra fields.
    """

    model_config = ConfigDict(extra="allow")

    event: Literal["ndr.created"]
    data: TMSNDREvent


class WebhookReceiptResponse(BaseModel):
    accepted: bool
    duplicate: bool = False
    event: str
    ndr_id: str | None = None
    awb: str | None = None
    message: str
    extra: dict[str, Any] | None = None
