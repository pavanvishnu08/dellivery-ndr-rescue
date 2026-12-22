"""FastAPI dependency providers for DB sessions and backend-only TMS client."""

from __future__ import annotations

from collections.abc import AsyncIterator

from fastapi import Depends

from app.core.config import Settings, get_settings
from app.database.session import get_db
from app.integrations.tms_client import DelliveryTMSClient

__all__ = ["get_db", "get_tms_client"]


async def get_tms_client(
    settings: Settings = Depends(get_settings),
) -> AsyncIterator[DelliveryTMSClient]:
    """Yield a configured backend-only TMS client (API key never exposed)."""
    client = DelliveryTMSClient.from_settings(settings)
    try:
        yield client
    finally:
        await client.aclose()
