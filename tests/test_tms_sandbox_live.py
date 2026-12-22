"""Opt-in non-destructive live TMS sandbox integration tests.

Run manually with:
  $env:RUN_LIVE_TMS_TESTS="1"
  $env:TMS_API_KEY="<your-sandbox-key>"
  pytest tests/test_tms_sandbox_live.py -v
"""

from __future__ import annotations

import os

import pytest

from app.core.config import get_settings
from app.integrations.tms_client import DelliveryTMSClient

pytestmark = pytest.mark.skipif(
    os.getenv("RUN_LIVE_TMS_TESTS") != "1" or not os.getenv("TMS_API_KEY"),
    reason="Set RUN_LIVE_TMS_TESTS=1 and TMS_API_KEY to run live sandbox tests.",
)


@pytest.mark.asyncio
async def test_live_sandbox_readonly_smoke() -> None:
    settings = get_settings()
    async with DelliveryTMSClient.from_settings(settings) as client:
        page = await client.list_ndr_page(status="open", page=1, per_page=5)
        assert page.page == 1
        assert page.total >= 0
        if page.data:
            awb = page.data[0].awb
            by_awb = await client.get_ndr_by_awb(awb)
            assert any(item.awb == awb for item in by_awb.data)
            shipment = await client.get_shipment(awb)
            assert shipment.awb == awb
            pin = await client.check_pincode(shipment.address.pincode)
            assert pin.pincode == shipment.address.pincode
        invalid_pin = await client.check_pincode("41102")
        assert invalid_pin.valid is False
        assert invalid_pin.serviceable is False
