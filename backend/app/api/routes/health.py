"""Health check endpoint."""

from datetime import datetime, timezone

from fastapi import APIRouter, Depends

from app.api.routes.eval import describe_ai_provider
from app.core.config import Settings, get_settings
from app.database.session import check_database_status
from app.schemas.health import HealthResponse

router = APIRouter(tags=["system"])


@router.get("/health", response_model=HealthResponse, summary="Service health check")
def health_check(settings: Settings = Depends(get_settings)) -> HealthResponse:
    """Return service metadata, database state, and live active AI/TMS configuration."""
    db_status = check_database_status()
    overall = "degraded" if db_status == "unreachable" else "ok"
    ai_info = describe_ai_provider(settings)
    tms_configured = settings.tms_api_key is not None and bool(
        settings.tms_api_key.get_secret_value().strip()
    )
    webhook_url_configured = bool(settings.tms_webhook_url and settings.tms_webhook_url.strip())
    return HealthResponse(
        status=overall,
        service=settings.app_name,
        version=settings.app_version,
        environment=settings.app_env,
        database=db_status,
        ai_mode=ai_info["ai_mode"],
        ai_provider=ai_info["ai_provider"],
        ai_model=ai_info["ai_model"],
        gemini_configured=ai_info["gemini_configured"],
        tms_configured=tms_configured,
        webhook_url_configured=webhook_url_configured,
        eval_endpoints_enabled=settings.enable_eval_endpoints,
        fallback_reason=ai_info["fallback_reason"],
        timestamp=datetime.now(timezone.utc),
    )
