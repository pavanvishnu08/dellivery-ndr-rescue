"""Pincode serviceability check service."""

from __future__ import annotations

from app.integrations.tms_client import DelliveryTMSClient
from app.schemas.tms import TMSPincodeResponse


class PincodeService:
    """Validates pincodes against the live TMS serviceability endpoint."""

    def __init__(self, tms_client: DelliveryTMSClient) -> None:
        self._tms = tms_client

    async def check_serviceability(self, pincode: str) -> TMSPincodeResponse:
        cleaned = pincode.strip()
        return await self._tms.check_pincode(cleaned)
