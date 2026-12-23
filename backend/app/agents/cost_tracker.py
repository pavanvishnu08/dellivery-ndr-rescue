"""Honest AI usage and optional cost tracking (never invents tokens or pricing)."""

from __future__ import annotations

import logging

from sqlalchemy.orm import Session

from app.core.config import Settings
from app.models.entities import AIUsageLog
from app.schemas.conversation import AgentTurnResult

logger = logging.getLogger(__name__)


def compute_estimated_cost_inr(
    *,
    prompt_tokens: int | None,
    completion_tokens: int | None,
    input_cost_per_1m_inr: float | None,
    output_cost_per_1m_inr: float | None,
) -> float | None:
    """Compute INR cost ONLY when both token usage and pricing are explicitly configured."""
    if input_cost_per_1m_inr is None or output_cost_per_1m_inr is None:
        return None
    if prompt_tokens is None or completion_tokens is None:
        return None
    cost = (prompt_tokens / 1_000_000.0) * input_cost_per_1m_inr + (
        completion_tokens / 1_000_000.0
    ) * output_cost_per_1m_inr
    return round(cost, 6)


def record_ai_usage(
    db: Session,
    *,
    conversation_id: str,
    result: AgentTurnResult,
    settings: Settings | None = None,
) -> AIUsageLog:
    """Persist AI usage metadata without logging customer PII or fabricating missing values."""
    input_rate = settings.gemini_input_cost_per_1m_inr if settings else None
    output_rate = settings.gemini_output_cost_per_1m_inr if settings else None
    estimated = compute_estimated_cost_inr(
        prompt_tokens=result.prompt_tokens,
        completion_tokens=result.completion_tokens,
        input_cost_per_1m_inr=input_rate,
        output_cost_per_1m_inr=output_rate,
    )
    row = AIUsageLog(
        conversation_id=conversation_id,
        model_name=result.model_name,
        request_count=1,
        prompt_tokens=result.prompt_tokens,
        completion_tokens=result.completion_tokens,
        total_tokens=result.total_tokens,
        estimated_cost_inr=estimated,
        status=result.status,
        error_code=result.error_code,
    )
    db.add(row)
    db.flush()

    logger.info(
        "AI usage recorded",
        extra={
            "conversation_id": conversation_id,
            "model_name": result.model_name,
            "status": result.status,
            "prompt_tokens": result.prompt_tokens,
            "completion_tokens": result.completion_tokens,
            "estimated_cost_inr": estimated,
        },
    )
    return row
