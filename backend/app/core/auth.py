"""Basic HTTP authentication guard for Operations Console APIs (`/api/ops/*`).

Security properties:
- Fail-closed when OPS_AUTH_ENABLED=true and OPS_ADMIN_USERNAME / OPS_ADMIN_PASSWORD are unset (returns 503).
- Uses constant-time `hmac.compare_digest` to prevent timing attacks.
- Zero hardcoded passwords or credentials in source code.
"""

from __future__ import annotations

import hmac

from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPBasic, HTTPBasicCredentials

from app.core.config import Settings, get_settings
from app.core.exceptions import AppError

_basic_scheme = HTTPBasic(auto_error=False)


def require_ops_auth(
    credentials: HTTPBasicCredentials | None = Depends(_basic_scheme),
    settings: Settings = Depends(get_settings),
) -> str:
    """Validate operator/evaluator Basic auth credentials and return username."""
    if not settings.ops_auth_enabled:
        return "auth-disabled"

    expected_user = (settings.ops_admin_username or "").strip()
    expected_pass = (
        settings.ops_admin_password.get_secret_value()
        if settings.ops_admin_password is not None
        else ""
    )
    if not expected_user or not expected_pass:
        raise AppError(
            code="OPS_AUTH_NOT_CONFIGURED",
            message="Operations API authentication is enabled but OPS_ADMIN_USERNAME / OPS_ADMIN_PASSWORD are not configured.",
            status_code=503,
        )

    if credentials is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication required for operations API.",
            headers={"WWW-Authenticate": 'Basic realm="Dellivery NDR Ops"'},
        )

    user_ok = hmac.compare_digest(credentials.username.encode("utf-8"), expected_user.encode("utf-8"))
    pass_ok = hmac.compare_digest(credentials.password.encode("utf-8"), expected_pass.encode("utf-8"))
    if not (user_ok and pass_ok):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid operations API credentials.",
            headers={"WWW-Authenticate": 'Basic realm="Dellivery NDR Ops"'},
        )
    return credentials.username
