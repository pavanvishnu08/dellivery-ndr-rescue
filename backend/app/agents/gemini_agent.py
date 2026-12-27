"""Gemini-backed structured intent extractor (no direct TMS access)."""

from __future__ import annotations

import logging
from typing import Any, Protocol

from pydantic import ValidationError

from app.agents.prompts import SYSTEM_INSTRUCTION, build_turn_prompt
from app.core.config import Settings
from app.core.logging import mask_pii_text
from app.schemas.conversation import AgentTurnContext, AgentTurnResult, StructuredExtraction

logger = logging.getLogger(__name__)


class NDRConversationAgent(Protocol):
    """Interface enabling deterministic mocked testing and live Gemini execution."""

    model_name: str

    async def extract_turn(self, context: AgentTurnContext) -> AgentTurnResult: ...


class GeminiNDRAgent:
    """Calls Google Gemini via `google-genai` SDK with strict JSON response schema."""

    def __init__(
        self,
        *,
        api_key: str,
        model_name: str = "gemini-3.5-flash-lite",
        client: Any | None = None,
    ) -> None:
        self.model_name = model_name
        self._api_key = api_key
        self._client = client

    @classmethod
    def from_settings(cls, settings: Settings) -> GeminiNDRAgent:
        if settings.gemini_api_key is None or not settings.gemini_api_key.get_secret_value().strip():
            raise RuntimeError("GEMINI_API_KEY is required to initialize GeminiNDRAgent.")
        return cls(
            api_key=settings.gemini_api_key.get_secret_value(),
            model_name=settings.gemini_model,
        )

    def _get_client(self) -> Any:
        if self._client is None:
            from google import genai

            self._client = genai.Client(api_key=self._api_key)
        return self._client

    def _extract_usage(self, response: Any) -> tuple[int | None, int | None, int | None]:
        usage = getattr(response, "usage_metadata", None)
        if usage is None:
            return None, None, None
        prompt_t = getattr(usage, "prompt_token_count", None)
        cand_t = getattr(usage, "candidates_token_count", None)
        total_t = getattr(usage, "total_token_count", None)
        return (
            int(prompt_t) if isinstance(prompt_t, int) else None,
            int(cand_t) if isinstance(cand_t, int) else None,
            int(total_t) if isinstance(total_t, int) else None,
        )

    async def extract_turn(self, context: AgentTurnContext) -> AgentTurnResult:
        """Send PII-redacted turn context to Gemini and validate structured JSON output."""
        prompt = build_turn_prompt(context)
        try:
            from google.genai import types

            client = self._get_client()
            config = types.GenerateContentConfig(
                system_instruction=SYSTEM_INSTRUCTION,
                response_mime_type="application/json",
                response_json_schema=StructuredExtraction.model_json_schema(),
                temperature=0.1,
            )
            response = await client.aio.models.generate_content(
                model=self.model_name,
                contents=prompt,
                config=config,
            )
            prompt_t, cand_t, total_t = self._extract_usage(response)
            raw_text = getattr(response, "text", None) or ""
            extraction = StructuredExtraction.model_validate_json(raw_text)
            return AgentTurnResult(
                extraction=extraction,
                model_name=self.model_name,
                prompt_tokens=prompt_t,
                completion_tokens=cand_t,
                total_tokens=total_t,
                status="ok",
            )
        except ValidationError:
            logger.warning(
                "Gemini output failed Pydantic validation",
                extra={"conversation_id": context.conversation_id, "model_name": self.model_name},
            )
            return AgentTurnResult(
                extraction=None,
                model_name=self.model_name,
                status="error",
                error_code="INVALID_STRUCTURED_OUTPUT",
            )
        except Exception as exc:
            http_status = getattr(exc, "code", None) or getattr(exc, "status_code", None)
            raw_msg = str(exc)
            if self._api_key:
                raw_msg = raw_msg.replace(self._api_key, "[REDACTED]")
            safe_summary = mask_pii_text(raw_msg)[:240]
            logger.warning(
                "Gemini call failed; caller may fall back to clarification/deterministic handling",
                extra={
                    "conversation_id": context.conversation_id,
                    "model_name": self.model_name,
                    "error_type": type(exc).__name__,
                    "http_status": http_status if isinstance(http_status, int) else None,
                    "error_summary": safe_summary,
                },
            )
            return AgentTurnResult(
                extraction=None,
                model_name=self.model_name,
                status="error",
                error_code=type(exc).__name__,
            )
