"""Mocked unit & integration tests for DelliveryTMSClient, retries, rate limits, and pagination."""

from __future__ import annotations

import json
import logging
from typing import Any

import httpx
import pytest

from app.integrations.rate_limiter import AsyncKeyedRateLimiter, hash_api_key
from app.integrations.tms_client import DelliveryTMSClient
from app.integrations.tms_errors import (
    TMSAuthError,
    TMSMissingIdempotencyKeyError,
    TMSNotFoundError,
    TMSPaginationError,
    TMSRateLimitError,
    TMSServerError,
    TMSTimeoutError,
    TMSValidationError,
)
from app.schemas.tms import (
    TMSAddressUpdateRequest,
    TMSPaymentModeRequest,
    TMSReattemptRequest,
    TMSRTORequest,
    TMSSandboxNDRRequest,
)


def _sample_ndr(ndr_id: str = "NDR001", awb: str = "DLV001", attempt_no: int = 1) -> dict[str, Any]:
    return {
        "ndr_id": ndr_id,
        "awb": awb,
        "brand": "boAt",
        "reason_code": "CUSTOMER_NOT_REACHABLE",
        "courier_remark": "Phone switched off, no answer at door",
        "attempt_no": attempt_no,
        "attempted_at": "2026-12-22T10:00:00Z",
        "payment_mode": "COD",
        "cod_amount": 649,
        "customer": {"name": "Test User", "phone": "9876543210", "preferred_language": "en"},
        "address": {"line1": "12 MG Road", "city": "Bengaluru", "pincode": "560038"},
        "items": [{"sku": "SKU1", "name": "Earbuds", "qty": 1}],
    }


def _sample_write_resp(awb: str = "DLV001", status: str = "REATTEMPT_SCHEDULED", **extra: Any) -> dict[str, Any]:
    body: dict[str, Any] = {
        "awb": awb,
        "status": status,
        "next_attempt": {"date": "2026-12-23", "slot": "evening"},
        "address": {"line1": "12 MG Road", "city": "Bengaluru", "pincode": "560038"},
        "payment_mode": "COD",
        "payment_link": None,
        "opted_out": False,
    }
    body.update(extra)
    return body


@pytest.mark.asyncio
async def test_all_documented_endpoints_succeed_with_bearer_auth() -> None:
    seen: list[tuple[str, str, str | None, str | None]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(
            (
                request.method,
                request.url.path,
                request.headers.get("authorization"),
                request.headers.get("idempotency-key"),
            )
        )
        path = request.url.path
        if path == "/v1/sandbox/tenants":
            return httpx.Response(201, json={"tenant_id": "t1", "api_key": "new-key", "ndr_events": 2000})
        if path == "/v1/sandbox/ndr":
            return httpx.Response(201, json=_sample_ndr("NDR_NEW", "DLV_NEW"))
        if path == "/v1/ndr":
            return httpx.Response(
                200,
                json={"data": [_sample_ndr()], "page": 1, "per_page": 50, "total": 1, "next_page": None},
            )
        if path == "/v1/shipments/DLV001":
            return httpx.Response(
                200,
                json={
                    "awb": "DLV001",
                    "brand": "boAt",
                    "status": "NDR",
                    "payment_mode": "COD",
                    "cod_amount": 649,
                    "address": {"line1": "12 MG Road", "city": "Bengaluru", "pincode": "560038"},
                    "next_attempt": None,
                    "opted_out": False,
                    "timeline": [{"at": "2026-12-22T10:00:00Z", "event": "DELIVERY_FAILED", "detail": "No answer"}],
                },
            )
        if path == "/v1/shipments/DLV001/reattempt":
            return httpx.Response(200, json=_sample_write_resp())
        if path == "/v1/shipments/DLV001/address":
            return httpx.Response(
                200,
                json=_sample_write_resp(
                    status="ADDRESS_UPDATED",
                    address={"line1": "Flat 1", "landmark": "Park", "city": "Bengaluru", "pincode": "560038"},
                ),
            )
        if path == "/v1/shipments/DLV001/payment-mode":
            return httpx.Response(
                200,
                json=_sample_write_resp(payment_mode="PREPAID", payment_link="https://pay.example/abc"),
            )
        if path == "/v1/shipments/DLV001/rto":
            return httpx.Response(200, json=_sample_write_resp(status="RTO_INITIATED", next_attempt=None))
        if path == "/v1/shipments/DLV001/opt-out":
            return httpx.Response(200, json=_sample_write_resp(opted_out=True))
        if path == "/v1/pincodes/560038":
            return httpx.Response(200, json={"pincode": "560038", "valid": True, "serviceable": True})
        if path == "/v1/webhooks":
            return httpx.Response(200, json={"url": "https://example.com/api/webhooks/tms"})
        return httpx.Response(404, json={"error": {"code": "NOT_FOUND", "message": "unknown"}})

    async def no_sleep(_: float) -> None:
        return None

    async with DelliveryTMSClient(
        base_url="https://tms.test",
        api_key="secret-tms-key",
        transport=httpx.MockTransport(handler),
        sleep_fn=no_sleep,
    ) as client:
        tenant = await client.create_sandbox_tenant("probe")
        assert tenant.tenant_id == "t1"
        assert (await client.create_sandbox_ndr(TMSSandboxNDRRequest(reason_code="CUSTOMER_NOT_REACHABLE", language="en", customer_name="Test"))).awb == "DLV_NEW"
        assert len((await client.list_ndr_page()).data) == 1
        assert len((await client.get_ndr_by_awb("DLV001")).data) == 1
        assert (await client.get_shipment("DLV001")).status == "NDR"
        assert (await client.schedule_reattempt("DLV001", TMSReattemptRequest(date="2026-12-23", slot="evening", note="ok"), idempotency_key="k1"))[0] == 200
        assert (await client.update_address("DLV001", TMSAddressUpdateRequest(line1="Flat 1", landmark="Park", city="Bengaluru", pincode="560038"), idempotency_key="k2"))[1].address.landmark == "Park"
        assert (await client.switch_payment_mode("DLV001", TMSPaymentModeRequest(mode="prepaid"), idempotency_key="k3"))[1].payment_link == "https://pay.example/abc"
        assert (await client.mark_rto("DLV001", TMSRTORequest(reason="Cancelled"), idempotency_key="k4"))[1].status == "RTO_INITIATED"
        assert (await client.opt_out("DLV001", idempotency_key="k5"))[1].opted_out is True
        assert (await client.check_pincode("560038")).serviceable is True
        assert (await client.register_webhook("https://example.com/api/webhooks/tms")).url == "https://example.com/api/webhooks/tms"

    # Auth header absent only on tenant creation; present everywhere else
    assert seen[0][2] is None
    assert all(auth == "Bearer secret-tms-key" for _, path, auth, _ in seen[1:])
    write_keys = [key for _, path, _, key in seen if path.startswith("/v1/shipments/DLV001/")]
    assert write_keys == ["k1", "k2", "k3", "k4", "k5"]


@pytest.mark.asyncio
async def test_auth_and_non_retryable_4xx_are_not_retried() -> None:
    calls = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        if request.url.path == "/v1/ndr":
            return httpx.Response(401, json={"error": {"code": "UNAUTHORIZED", "message": "Missing or invalid API key"}})
        if request.url.path == "/v1/shipments/MISSING":
            return httpx.Response(404, json={"error": {"code": "NOT_FOUND", "message": "No such shipment"}})
        return httpx.Response(422, json={"error": {"code": "INVALID_DATE", "message": "Sunday not allowed"}})

    async def no_sleep(_: float) -> None:
        return None

    async with DelliveryTMSClient(
        base_url="https://tms.test",
        api_key="bad-key",
        max_retries=3,
        transport=httpx.MockTransport(handler),
        sleep_fn=no_sleep,
    ) as client:
        with pytest.raises(TMSAuthError):
            await client.list_ndr_page()
        assert calls == 1

        with pytest.raises(TMSNotFoundError):
            await client.get_shipment("MISSING")
        assert calls == 2

        with pytest.raises(TMSValidationError):
            await client.schedule_reattempt(
                "DLV001",
                TMSReattemptRequest(date="2026-12-27", slot="morning"),
                idempotency_key="k-bad-date",
            )
        assert calls == 3


@pytest.mark.asyncio
async def test_429_respects_retry_after_header() -> None:
    calls = 0
    sleeps: list[float] = []

    def handler(_: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        if calls == 1:
            return httpx.Response(
                429,
                headers={"Retry-After": "2.5"},
                json={"error": {"code": "RATE_LIMITED", "message": "Slow down"}},
            )
        return httpx.Response(200, json={"pincode": "560038", "valid": True, "serviceable": True})

    async def record_sleep(seconds: float) -> None:
        sleeps.append(seconds)

    async with DelliveryTMSClient(
        base_url="https://tms.test",
        api_key="key",
        max_retries=2,
        transport=httpx.MockTransport(handler),
        sleep_fn=record_sleep,
    ) as client:
        result = await client.check_pincode("560038")

    assert result.serviceable is True
    assert calls == 2
    assert sleeps == [2.5]


@pytest.mark.asyncio
async def test_500_retries_with_backoff_and_exhaustion_raises_server_error() -> None:
    calls = 0
    sleeps: list[float] = []

    def handler_recover(_: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        if calls < 3:
            return httpx.Response(500, json={"error": {"code": "INTERNAL", "message": "flaky"}})
        return httpx.Response(200, json={"pincode": "560038", "valid": True, "serviceable": True})

    async def record_sleep(seconds: float) -> None:
        sleeps.append(seconds)

    async with DelliveryTMSClient(
        base_url="https://tms.test",
        api_key="key",
        max_retries=3,
        retry_base_delay=1.0,
        transport=httpx.MockTransport(handler_recover),
        sleep_fn=record_sleep,
        jitter_fn=lambda lo, _hi: lo,
    ) as client:
        resp = await client.check_pincode("560038")

    assert resp.valid is True
    assert calls == 3
    assert sleeps == [0.5, 1.0]

    def handler_always_503(_: httpx.Request) -> httpx.Response:
        return httpx.Response(503, json={"error": {"code": "DOWN", "message": "unavailable"}})

    async with DelliveryTMSClient(
        base_url="https://tms.test",
        api_key="key",
        max_retries=1,
        transport=httpx.MockTransport(handler_always_503),
        sleep_fn=record_sleep,
    ) as client:
        with pytest.raises(TMSServerError):
            await client.check_pincode("560038")


@pytest.mark.asyncio
async def test_timeout_classified_and_same_idempotency_key_sent_on_retries() -> None:
    sent_keys: list[str | None] = []

    def handler(request: httpx.Request) -> httpx.Response:
        sent_keys.append(request.headers.get("idempotency-key"))
        raise httpx.ReadTimeout("timed out", request=request)

    async def no_sleep(_: float) -> None:
        return None

    async with DelliveryTMSClient(
        base_url="https://tms.test",
        api_key="key",
        max_retries=2,
        transport=httpx.MockTransport(handler),
        sleep_fn=no_sleep,
    ) as client:
        with pytest.raises(TMSTimeoutError):
            await client.schedule_reattempt(
                "DLV001",
                TMSReattemptRequest(date="2026-12-23", slot="morning"),
                idempotency_key="fixed-idem-key",
            )

    assert sent_keys == ["fixed-idem-key", "fixed-idem-key", "fixed-idem-key"]


@pytest.mark.asyncio
async def test_missing_idempotency_key_blocked_before_http_call() -> None:
    called = False

    def handler(_: httpx.Request) -> httpx.Response:
        nonlocal called
        called = True
        return httpx.Response(200, json=_sample_write_resp())

    async with DelliveryTMSClient(
        base_url="https://tms.test",
        api_key="key",
        transport=httpx.MockTransport(handler),
    ) as client:
        with pytest.raises(TMSMissingIdempotencyKeyError):
            await client.opt_out("DLV001", idempotency_key="   ")

    assert called is False


@pytest.mark.asyncio
async def test_pagination_handles_multiple_empty_duplicates_and_loop() -> None:
    pages = {
        1: {"data": [_sample_ndr("N1", "A1"), _sample_ndr("N2", "A2")], "page": 1, "per_page": 2, "total": 3, "next_page": 2},
        2: {"data": [], "page": 2, "per_page": 2, "total": 3, "next_page": 3},
        3: {"data": [_sample_ndr("N2", "A2"), _sample_ndr("N3", "A3")], "page": 3, "per_page": 2, "total": 3, "next_page": None},
    }

    def handler(request: httpx.Request) -> httpx.Response:
        p = int(request.url.params["page"])
        return httpx.Response(200, json=pages[p])

    async with DelliveryTMSClient(
        base_url="https://tms.test",
        api_key="key",
        transport=httpx.MockTransport(handler),
    ) as client:
        events = await client.fetch_all_ndr_events(per_page=2)

    assert [e.ndr_id for e in events] == ["N1", "N2", "N3"]

    def loop_handler(_: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={"data": [_sample_ndr()], "page": 1, "per_page": 50, "total": 100, "next_page": 1},
        )

    async with DelliveryTMSClient(
        base_url="https://tms.test",
        api_key="key",
        transport=httpx.MockTransport(loop_handler),
    ) as client:
        with pytest.raises(TMSPaginationError):
            await client.fetch_all_ndr_events()


@pytest.mark.asyncio
async def test_rate_limiter_enforces_cap_per_key() -> None:
    now = 0.0
    slept: list[float] = []

    def clock() -> float:
        return now

    async def fake_sleep(seconds: float) -> None:
        nonlocal now
        slept.append(seconds)
        now += seconds

    limiter = AsyncKeyedRateLimiter(
        max_requests=2, window_seconds=60.0, clock=clock, sleep_fn=fake_sleep
    )
    k1 = hash_api_key("key-one")
    k2 = hash_api_key("key-two")

    assert await limiter.acquire(k1) == 0.0
    assert await limiter.acquire(k1) == 0.0
    assert await limiter.acquire(k2) == 0.0  # Separate bucket for key-two
    waited = await limiter.acquire(k1)
    assert waited == 60.0
    assert slept == [60.0]

    with pytest.raises(ValueError):
        AsyncKeyedRateLimiter(max_requests=31, window_seconds=60.0)


@pytest.mark.asyncio
async def test_tms_client_logs_never_leak_api_key_or_pii(caplog: pytest.LogCaptureFixture) -> None:
    caplog.set_level(logging.INFO)
    secret = "super-secret-bearer-token-999"

    def handler(_: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={"data": [_sample_ndr("N1", "A1")], "page": 1, "per_page": 50, "total": 1, "next_page": None},
        )

    async with DelliveryTMSClient(
        base_url="https://tms.test",
        api_key=secret,
        transport=httpx.MockTransport(handler),
    ) as client:
        await client.list_ndr_page()

    joined = json.dumps([r.__dict__ for r in caplog.records], default=str)
    assert secret not in joined
    assert "9876543210" not in joined
    assert "12 MG Road" not in joined
