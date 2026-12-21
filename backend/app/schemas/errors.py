"""Standardized API error schema."""

from typing import Any

from pydantic import BaseModel


class ErrorResponse(BaseModel):
    error_code: str
    message: str
    request_id: str | None = None
    details: Any | None = None
