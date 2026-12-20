"""FastAPI application entry point for Frostwatch."""

from fastapi import FastAPI, Request, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.api.routes import health, scenario, shipments
from app.core.config import get_settings
from app.core.logging import configure_logging, get_logger
from app.repositories.interfaces import (
    DuplicateDecisionError,
    DuplicateReadingError,
    RepositoryError,
)

settings = get_settings()
configure_logging(settings.log_level)
logger = get_logger(__name__)


def create_app() -> FastAPI:
    """Construct and configure the FastAPI application."""
    app = FastAPI(
        title=settings.app_name,
        version=settings.app_version,
        description=(
            "Frostwatch AI-assisted winter vaccine cold-chain decision-support backend. "
            "Combines simulated fog delay telemetry (explicitly labelled SIMULATED), "
            "deterministic risk evaluation, human approval persistence, and a Strands Agents + "
            "Groq API decision-support integration."
        ),
        openapi_url=f"{settings.api_prefix}/openapi.json",
        docs_url=f"{settings.api_prefix}/docs",
        redoc_url=f"{settings.api_prefix}/redoc",
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origin_list,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    app.include_router(health.router, prefix=settings.api_prefix)
    app.include_router(scenario.router, prefix=settings.api_prefix)
    app.include_router(shipments.router, prefix=settings.api_prefix)

    @app.exception_handler(RepositoryError)
    async def _handle_repository_error(
        _request: Request, exc: RepositoryError
    ) -> JSONResponse:
        if isinstance(exc, (DuplicateReadingError, DuplicateDecisionError)):
            return JSONResponse(
                status_code=status.HTTP_409_CONFLICT,
                content={"detail": str(exc), "error_code": "duplicate_record"},
            )
        return JSONResponse(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            content={"detail": str(exc), "error_code": "database_unavailable"},
        )

    logger.info("Initialized %s API (env=%s, storage=%s)", settings.app_name, settings.env, settings.storage_backend)
    return app


app = create_app()
