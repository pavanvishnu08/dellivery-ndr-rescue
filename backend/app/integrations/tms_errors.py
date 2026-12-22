"""Typed exception hierarchy for Dellivery TMS integration errors."""

from __future__ import annotations


class TMSError(Exception):
    """Base error for all TMS integration failures."""

    def __init__(
        self,
        message: str,
        *,
        status_code: int | None = None,
        error_code: str = "TMS_ERROR",
        retryable: bool = False,
        response_body: dict[str, object] | None = None,
    ) -> None:
        super().__init__(message)
        self.message = message
        self.status_code = status_code
        self.error_code = error_code
        self.retryable = retryable
        self.response_body = response_body


class TMSAuthError(TMSError):
    """401/403 authentication or authorization failure (never retried)."""

    def __init__(self, message: str, *, status_code: int, error_code: str = "UNAUTHORIZED") -> None:
        super().__init__(message, status_code=status_code, error_code=error_code, retryable=False)


class TMSNotFoundError(TMSError):
    """404 resource not found (never retried)."""

    def __init__(self, message: str, *, error_code: str = "NOT_FOUND") -> None:
        super().__init__(message, status_code=404, error_code=error_code, retryable=False)


class TMSValidationError(TMSError):
    """400/422 client validation error from TMS (never retried)."""

    def __init__(
        self,
        message: str,
        *,
        status_code: int = 400,
        error_code: str = "VALIDATION_ERROR",
        response_body: dict[str, object] | None = None,
    ) -> None:
        super().__init__(
            message,
            status_code=status_code,
            error_code=error_code,
            retryable=False,
            response_body=response_body,
        )


class TMSConflictError(TMSError):
    """409 conflict error (never retried)."""

    def __init__(
        self,
        message: str,
        *,
        error_code: str = "CONFLICT",
        response_body: dict[str, object] | None = None,
    ) -> None:
        super().__init__(
            message,
            status_code=409,
            error_code=error_code,
            retryable=False,
            response_body=response_body,
        )


class TMSRateLimitError(TMSError):
    """429 rate-limit exceeded (retryable honoring Retry-After)."""

    def __init__(
        self,
        message: str,
        *,
        retry_after: float | None = None,
        error_code: str = "RATE_LIMITED",
    ) -> None:
        super().__init__(message, status_code=429, error_code=error_code, retryable=True)
        self.retry_after = retry_after


class TMSServerError(TMSError):
    """5xx server error from flaky TMS (retryable with exponential backoff)."""

    def __init__(self, message: str, *, status_code: int, error_code: str = "SERVER_ERROR") -> None:
        super().__init__(message, status_code=status_code, error_code=error_code, retryable=True)


class TMSTimeoutError(TMSError):
    """Connect or read timeout communicating with TMS (outcome may be unknown for writes)."""

    def __init__(self, message: str = "TMS request timed out.") -> None:
        super().__init__(message, status_code=None, error_code="TIMEOUT", retryable=True)


class TMSNetworkError(TMSError):
    """Transport-level connection error (outcome may be unknown for writes)."""

    def __init__(self, message: str = "TMS network error.") -> None:
        super().__init__(message, status_code=None, error_code="NETWORK_ERROR", retryable=True)


class TMSMissingIdempotencyKeyError(TMSError):
    """Local guardrail blocking any mutating TMS call without an Idempotency-Key."""

    def __init__(self) -> None:
        super().__init__(
            "Idempotency-Key header is mandatory for all TMS write requests.",
            status_code=None,
            error_code="MISSING_IDEMPOTENCY_KEY",
            retryable=False,
        )


class TMSPaginationError(TMSError):
    """Invalid or looping pagination state returned by GET /v1/ndr."""

    def __init__(self, message: str) -> None:
        super().__init__(message, status_code=None, error_code="PAGINATION_ERROR", retryable=False)
