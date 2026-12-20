"""Health check endpoint."""

from datetime import datetime, timezone
from fastapi import APIRouter, Depends

from app.core.config import Settings, get_settings
from app.schemas.api import HealthResponse

router = APIRouter(tags=["Health"])


@router.get("/health", response_model=HealthResponse, summary="Backend health check")
def health_check(settings: Settings = Depends(get_settings)) -> HealthResponse:
    """Return service status, configured storage backend, and UTC timestamp."""

    has_shipments_table = bool(settings.dynamodb_shipments_table)
    has_events_table = bool(settings.dynamodb_events_table)

    if has_shipments_table and has_events_table:
        storage = "dynamodb"
    elif has_shipments_table or has_events_table:
        storage = "mixed"
    else:
        storage = "sqlite"

    ai_model_id = (
        settings.groq_model_id
        if settings.ai_provider == "groq"
        else settings.bedrock_model_id
    )

    return HealthResponse(
        status="ok",
        service=settings.app_name,
        version=settings.app_version,
        storage_backend=storage,
        ai_enabled=settings.ai_enabled,
        ai_provider=settings.ai_provider,
        ai_model_id=ai_model_id,
        timestamp=datetime.now(timezone.utc),
    )
