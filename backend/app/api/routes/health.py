"""Health check endpoint."""

from datetime import datetime, timezone

from fastapi import APIRouter, Depends

from app.core.config import Settings, get_settings
from app.database.session import check_database_status
from app.schemas.health import HealthResponse

router = APIRouter(tags=["system"])


@router.get("/health", response_model=HealthResponse, summary="Service health check")
def health_check(settings: Settings = Depends(get_settings)) -> HealthResponse:
    """Return service metadata and honest database readiness state."""
    db_status = check_database_status()
    overall = "degraded" if db_status == "unreachable" else "ok"
    return HealthResponse(
        status=overall,
        service=settings.app_name,
        version=settings.app_version,
        environment=settings.app_env,
        database=db_status,
        timestamp=datetime.now(timezone.utc),
    )
