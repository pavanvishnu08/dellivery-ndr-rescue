"""Async HTTP client for Dellivery Sandbox/Production TMS API.

Enforces:
- Backend-only `Authorization: Bearer <key>` auth (never logged or exposed).
- Connect and request timeouts.
- Per-key sliding-window rate limit (<= 30 req/min).
- Exponential backoff with jitter for 5xx, timeouts, network errors, and 429 (honors Retry-After).
- NO retries for non-429 4xx responses (400/401/403/404/409/422).
- Mandatory `Idempotency-Key` header on every mutating shipment write.
- Safe pagination until `next_page` is null with loop protection.
"""

from __future__ import annotations

import asyncio
import logging
import random
import time
from collections.abc import AsyncIterator, Awaitable, Callable
from typing import Any, Literal

import httpx

from app.core.config import Settings
from app.core.logging import mask_pii_text
from app.integrations.rate_limiter import AsyncKeyedRateLimiter, hash_api_key
from app.integrations.tms_errors import (
    TMSAuthError,
    TMSConflictError,
    TMSError,
    TMSMissingIdempotencyKeyError,
    TMSNetworkError,
    TMSNotFoundError,
    TMSPaginationError,
    TMSRateLimitError,
    TMSServerError,
    TMSTimeoutError,
    TMSValidationError,
)
from app.schemas.tms import (
    TMSAddressUpdateRequest,
    TMSNDREvent,
    TMSNDRPage,
    TMSOptOutRequest,
    TMSPaymentModeRequest,
    TMSPincodeResponse,
    TMSReattemptRequest,
    TMSRTORequest,
    TMSSandboxNDRRequest,
    TMSSandboxTenantRequest,
    TMSSandboxTenantResponse,
    TMSShipment,
    TMSWebhookRegistrationRequest,
    TMSWebhookRegistrationResponse,
    TMSWriteResponse,
)

logger = logging.getLogger(__name__)


def _extract_error_details(response: httpx.Response) -> tuple[str, str, dict[str, object] | None]:
    """Parse observed TMS error envelope `{"error": {"code": ..., "message": ...}}` safely."""
    try:
        payload = response.json()
    except Exception:
        return f"HTTP_{response.status_code}", mask_pii_text(response.text[:300]), None

    if isinstance(payload, dict):
        err = payload.get("error")
        if isinstance(err, dict):
            code = str(err.get("code") or f"HTTP_{response.status_code}")
            msg = mask_pii_text(str(err.get("message") or f"TMS returned HTTP {response.status_code}"))
            return code, msg, payload
        msg = mask_pii_text(str(payload.get("message") or f"TMS returned HTTP {response.status_code}"))
        return f"HTTP_{response.status_code}", msg, payload
    return f"HTTP_{response.status_code}", f"TMS returned HTTP {response.status_code}", None


def _parse_retry_after(header_value: str | None) -> float | None:
    if not header_value:
        return None
    try:
        seconds = float(header_value.strip())
        return max(0.0, seconds)
    except ValueError:
        return None


class DelliveryTMSClient:
    """Reusable async client for Dellivery TMS API."""

    def __init__(
        self,
        *,
        base_url: str,
        api_key: str | None,
        rate_limit_per_min: int = 25,
        connect_timeout: float = 5.0,
        request_timeout: float = 15.0,
        max_retries: int = 3,
        retry_base_delay: float = 0.5,
        rate_limiter: AsyncKeyedRateLimiter | None = None,
        transport: httpx.AsyncBaseTransport | None = None,
        sleep_fn: Callable[[float], Awaitable[None]] = asyncio.sleep,
        jitter_fn: Callable[[float, float], float] = random.uniform,
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self._api_key = api_key.strip() if api_key and api_key.strip() else None
        self._key_hash = hash_api_key(self._api_key) if self._api_key else "anonymous"
        self.max_retries = max_retries
        self.retry_base_delay = retry_base_delay
        self._sleep = sleep_fn
        self._jitter = jitter_fn
        self._rate_limiter = rate_limiter or AsyncKeyedRateLimiter(
            max_requests=min(rate_limit_per_min, 30),
            window_seconds=60.0,
            sleep_fn=sleep_fn,
        )
        timeout = httpx.Timeout(request_timeout, connect=connect_timeout)
        self._client = httpx.AsyncClient(
            base_url=self.base_url,
            timeout=timeout,
            transport=transport,
            headers={"Accept": "application/json"},
        )

    @classmethod
    def from_settings(
        cls,
        settings: Settings,
        *,
        api_key_override: str | None = None,
        rate_limiter: AsyncKeyedRateLimiter | None = None,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> DelliveryTMSClient:
        key = api_key_override
        if key is None and settings.tms_api_key is not None:
            key = settings.tms_api_key.get_secret_value()
        return cls(
            base_url=settings.tms_base_url,
            api_key=key,
            rate_limit_per_min=settings.tms_rate_limit_per_min,
            connect_timeout=settings.tms_connect_timeout_seconds,
            request_timeout=settings.tms_timeout_seconds,
            max_retries=settings.tms_max_retries,
            retry_base_delay=settings.tms_retry_base_delay_seconds,
            rate_limiter=rate_limiter,
            transport=transport,
        )

    @property
    def key_hash_prefix(self) -> str:
        return self._key_hash[:12]

    async def aclose(self) -> None:
        await self._client.aclose()

    async def __aenter__(self) -> DelliveryTMSClient:
        return self

    async def __aexit__(self, *_exc: object) -> None:
        await self.aclose()

    def _compute_backoff(self, attempt: int, retry_after: float | None = None) -> float:
        if retry_after is not None:
            return max(retry_after, 0.0)
        exp_delay = self.retry_base_delay * (2**attempt)
        return self._jitter(exp_delay * 0.5, exp_delay * 1.25)

    def _classify_http_error(self, response: httpx.Response) -> TMSError:
        code, message, body = _extract_error_details(response)
        status = response.status_code
        if status in (401, 403):
            return TMSAuthError(message, status_code=status, error_code=code)
        if status == 404:
            return TMSNotFoundError(message, error_code=code)
        if status == 409:
            return TMSConflictError(message, error_code=code, response_body=body)
        if status == 429:
            retry_after = _parse_retry_after(response.headers.get("Retry-After"))
            return TMSRateLimitError(message, retry_after=retry_after, error_code=code)
        if 400 <= status < 500:
            return TMSValidationError(
                message, status_code=status, error_code=code, response_body=body
            )
        return TMSServerError(message, status_code=status, error_code=code)

    async def _request_json(
        self,
        method: str,
        path: str,
        *,
        params: dict[str, Any] | None = None,
        json_body: dict[str, Any] | None = None,
        idempotency_key: str | None = None,
        require_auth: bool = True,
        require_idempotency_key: bool = False,
        log_path: str | None = None,
    ) -> tuple[int, dict[str, Any]]:
        if require_idempotency_key and (not idempotency_key or not idempotency_key.strip()):
            raise TMSMissingIdempotencyKeyError()

        if require_auth and not self._api_key:
            raise TMSAuthError(
                "TMS API key is not configured.", status_code=401, error_code="MISSING_API_KEY"
            )

        headers: dict[str, str] = {}
        if require_auth and self._api_key:
            headers["Authorization"] = f"Bearer {self._api_key}"
        if idempotency_key:
            headers["Idempotency-Key"] = idempotency_key.strip()

        safe_path = log_path or path
        last_error: TMSError | None = None

        for attempt in range(self.max_retries + 1):
            await self._rate_limiter.acquire(self._key_hash)
            started = time.perf_counter()
            try:
                response = await self._client.request(
                    method=method,
                    url=path,
                    params=params,
                    json=json_body,
                    headers=headers,
                )
                duration_ms = round((time.perf_counter() - started) * 1000, 2)

                if 200 <= response.status_code < 300:
                    logger.info(
                        "TMS request succeeded",
                        extra={
                            "method": method,
                            "path": safe_path,
                            "status_code": response.status_code,
                            "attempt": attempt + 1,
                            "duration_ms": duration_ms,
                            "tenant_key_hash": self.key_hash_prefix,
                        },
                    )
                    data = response.json()
                    if not isinstance(data, dict):
                        raise TMSError(
                            "Unexpected non-object JSON response from TMS.",
                            status_code=response.status_code,
                            error_code="INVALID_RESPONSE",
                        )
                    return response.status_code, data

                error = self._classify_http_error(response)
                logger.warning(
                    "TMS request returned error",
                    extra={
                        "method": method,
                        "path": safe_path,
                        "status_code": response.status_code,
                        "error_code": error.error_code,
                        "retryable": error.retryable,
                        "attempt": attempt + 1,
                        "duration_ms": duration_ms,
                        "tenant_key_hash": self.key_hash_prefix,
                    },
                )
                if not error.retryable or attempt >= self.max_retries:
                    raise error

                last_error = error
                retry_after = error.retry_after if isinstance(error, TMSRateLimitError) else None
                delay = self._compute_backoff(attempt, retry_after=retry_after)
                await self._sleep(delay)

            except httpx.TimeoutException as exc:
                duration_ms = round((time.perf_counter() - started) * 1000, 2)
                last_error = TMSTimeoutError(f"TMS request timed out ({type(exc).__name__}).")
                logger.warning(
                    "TMS request timed out",
                    extra={
                        "method": method,
                        "path": safe_path,
                        "attempt": attempt + 1,
                        "duration_ms": duration_ms,
                        "tenant_key_hash": self.key_hash_prefix,
                    },
                )
                if attempt >= self.max_retries:
                    raise last_error from exc
                await self._sleep(self._compute_backoff(attempt))

            except httpx.TransportError as exc:
                duration_ms = round((time.perf_counter() - started) * 1000, 2)
                last_error = TMSNetworkError(f"TMS transport error ({type(exc).__name__}).")
                logger.warning(
                    "TMS transport error",
                    extra={
                        "method": method,
                        "path": safe_path,
                        "attempt": attempt + 1,
                        "duration_ms": duration_ms,
                        "tenant_key_hash": self.key_hash_prefix,
                    },
                )
                if attempt >= self.max_retries:
                    raise last_error from exc
                await self._sleep(self._compute_backoff(attempt))

        assert last_error is not None
        raise last_error

    # ------------------------------------------------------------------
    # Sandbox provisioning
    # ------------------------------------------------------------------
    async def create_sandbox_tenant(self, name: str) -> TMSSandboxTenantResponse:
        """POST /v1/sandbox/tenants {"name"} -> new isolated sandbox tenant API key."""
        payload = TMSSandboxTenantRequest(name=name).model_dump()
        _, data = await self._request_json(
            "POST",
            "/v1/sandbox/tenants",
            json_body=payload,
            require_auth=False,
        )
        return TMSSandboxTenantResponse.model_validate(data)

    async def create_sandbox_ndr(
        self, payload: TMSSandboxNDRRequest
    ) -> TMSNDREvent:
        """POST /v1/sandbox/ndr {"reason_code","language","customer_name"}."""
        _, data = await self._request_json(
            "POST",
            "/v1/sandbox/ndr",
            json_body=payload.model_dump(),
        )
        return TMSNDREvent.model_validate(data)

    # ------------------------------------------------------------------
    # NDR Feed & Lookup
    # ------------------------------------------------------------------
    async def list_ndr_page(
        self,
        *,
        status: Literal["open", "closed"] = "open",
        page: int = 1,
        per_page: int = 50,
    ) -> TMSNDRPage:
        """GET /v1/ndr?status=open|closed&page=1&per_page=50."""
        if page < 1:
            raise TMSPaginationError("page must be >= 1")
        if per_page < 1 or per_page > 50:
            raise TMSPaginationError("per_page must be between 1 and 50")
        _, data = await self._request_json(
            "GET",
            "/v1/ndr",
            params={"status": status, "page": page, "per_page": per_page},
            log_path="/v1/ndr",
        )
        return TMSNDRPage.model_validate(data)

    async def iter_ndr_pages(
        self,
        *,
        status: Literal["open", "closed"] = "open",
        per_page: int = 50,
        max_pages: int | None = None,
    ) -> AsyncIterator[TMSNDRPage]:
        """Yield NDR pages sequentially until `next_page` is null."""
        page = 1
        seen_pages: set[int] = set()
        fetched_pages = 0

        while True:
            if page in seen_pages:
                raise TMSPaginationError(f"Detected circular next_page reference: {page}")
            seen_pages.add(page)

            result = await self.list_ndr_page(status=status, page=page, per_page=per_page)
            fetched_pages += 1
            yield result

            if result.next_page is None:
                break
            if result.next_page <= 0:
                raise TMSPaginationError(f"Invalid next_page value: {result.next_page}")
            if max_pages is not None and fetched_pages >= max_pages:
                break
            page = result.next_page

    async def fetch_all_ndr_events(
        self,
        *,
        status: Literal["open", "closed"] = "open",
        per_page: int = 50,
        max_pages: int | None = None,
    ) -> list[TMSNDREvent]:
        """Collect all unique NDR events across paginated responses."""
        events: list[TMSNDREvent] = []
        seen_ids: set[str] = set()
        async for page in self.iter_ndr_pages(status=status, per_page=per_page, max_pages=max_pages):
            if not page.data:
                continue
            for item in page.data:
                if item.ndr_id in seen_ids:
                    continue
                seen_ids.add(item.ndr_id)
                events.append(item)
        return events

    async def get_ndr_by_awb(self, awb: str) -> TMSNDRPage:
        """GET /v1/ndr?awb={awb}."""
        _, data = await self._request_json(
            "GET",
            "/v1/ndr",
            params={"awb": awb},
            log_path="/v1/ndr?awb=*",
        )
        return TMSNDRPage.model_validate(data)

    # ------------------------------------------------------------------
    # Shipment & Pincode Lookups
    # ------------------------------------------------------------------
    async def get_shipment(self, awb: str) -> TMSShipment:
        """GET /v1/shipments/{awb}."""
        _, data = await self._request_json(
            "GET",
            f"/v1/shipments/{awb}",
            log_path="/v1/shipments/{awb}",
        )
        return TMSShipment.model_validate(data)

    async def check_pincode(self, pincode: str) -> TMSPincodeResponse:
        """GET /v1/pincodes/{pincode}."""
        _, data = await self._request_json(
            "GET",
            f"/v1/pincodes/{pincode}",
            log_path="/v1/pincodes/{pincode}",
        )
        return TMSPincodeResponse.model_validate(data)

    # ------------------------------------------------------------------
    # Idempotent Shipment Write Endpoints
    # ------------------------------------------------------------------
    async def schedule_reattempt(
        self, awb: str, payload: TMSReattemptRequest, *, idempotency_key: str
    ) -> tuple[int, TMSWriteResponse]:
        """POST /v1/shipments/{awb}/reattempt."""
        status, data = await self._request_json(
            "POST",
            f"/v1/shipments/{awb}/reattempt",
            json_body=payload.model_dump(),
            idempotency_key=idempotency_key,
            require_idempotency_key=True,
            log_path="/v1/shipments/{awb}/reattempt",
        )
        return status, TMSWriteResponse.model_validate(data)

    async def update_address(
        self, awb: str, payload: TMSAddressUpdateRequest, *, idempotency_key: str
    ) -> tuple[int, TMSWriteResponse]:
        """POST /v1/shipments/{awb}/address."""
        status, data = await self._request_json(
            "POST",
            f"/v1/shipments/{awb}/address",
            json_body=payload.model_dump(),
            idempotency_key=idempotency_key,
            require_idempotency_key=True,
            log_path="/v1/shipments/{awb}/address",
        )
        return status, TMSWriteResponse.model_validate(data)

    async def switch_payment_mode(
        self, awb: str, payload: TMSPaymentModeRequest, *, idempotency_key: str
    ) -> tuple[int, TMSWriteResponse]:
        """POST /v1/shipments/{awb}/payment-mode."""
        status, data = await self._request_json(
            "POST",
            f"/v1/shipments/{awb}/payment-mode",
            json_body=payload.model_dump(),
            idempotency_key=idempotency_key,
            require_idempotency_key=True,
            log_path="/v1/shipments/{awb}/payment-mode",
        )
        return status, TMSWriteResponse.model_validate(data)

    async def mark_rto(
        self, awb: str, payload: TMSRTORequest, *, idempotency_key: str
    ) -> tuple[int, TMSWriteResponse]:
        """POST /v1/shipments/{awb}/rto."""
        status, data = await self._request_json(
            "POST",
            f"/v1/shipments/{awb}/rto",
            json_body=payload.model_dump(),
            idempotency_key=idempotency_key,
            require_idempotency_key=True,
            log_path="/v1/shipments/{awb}/rto",
        )
        return status, TMSWriteResponse.model_validate(data)

    async def opt_out(
        self, awb: str, *, idempotency_key: str, payload: TMSOptOutRequest | None = None
    ) -> tuple[int, TMSWriteResponse]:
        """POST /v1/shipments/{awb}/opt-out {}."""
        body = (payload or TMSOptOutRequest()).model_dump()
        status, data = await self._request_json(
            "POST",
            f"/v1/shipments/{awb}/opt-out",
            json_body=body,
            idempotency_key=idempotency_key,
            require_idempotency_key=True,
            log_path="/v1/shipments/{awb}/opt-out",
        )
        return status, TMSWriteResponse.model_validate(data)

    # ------------------------------------------------------------------
    # Webhooks
    # ------------------------------------------------------------------
    async def register_webhook(self, url: str) -> TMSWebhookRegistrationResponse:
        """POST /v1/webhooks {"url"}."""
        payload = TMSWebhookRegistrationRequest(url=url).model_dump()
        _, data = await self._request_json(
            "POST",
            "/v1/webhooks",
            json_body=payload,
        )
        return TMSWebhookRegistrationResponse.model_validate(data)
