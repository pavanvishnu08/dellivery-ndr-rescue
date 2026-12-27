"""Health check response schema."""

from datetime import datetime
from typing import Literal

from pydantic import BaseModel


class HealthResponse(BaseModel):
    status: Literal["ok", "degraded"]
    service: str
    version: str
    environment: str
    database: Literal["not_configured", "connected", "unreachable"]
    ai_mode: Literal["gemini", "deterministic_fallback", "gemini_misconfigured"]
    ai_provider: Literal["gemini", "local_deterministic"]
    ai_model: str
    gemini_configured: bool
    tms_configured: bool
    webhook_url_configured: bool
    eval_endpoints_enabled: bool
    fallback_reason: str | None = None
    timestamp: datetime
