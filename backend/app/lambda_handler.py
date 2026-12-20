"""AWS Lambda entry point for the Frostwatch FastAPI backend via Mangum."""

import asyncio
from typing import Any

from mangum import Mangum

from app.core.config import get_settings
from app.main import app

settings = get_settings()

# `lifespan="off"` avoids per-cold-start ASGI lifespan overhead because Frostwatch
# initializes routes and dependencies lazily without FastAPI startup/shutdown hooks.
_mangum_handler = Mangum(
    app,
    lifespan="off",
    api_gateway_base_path=settings.api_gateway_base_path or "/",
)


def handler(event: dict[str, Any], context: Any) -> dict[str, Any]:
    """Invoke the FastAPI application from AWS Lambda / API Gateway events."""
    try:
        asyncio.get_event_loop()
    except RuntimeError:
        asyncio.set_event_loop(asyncio.new_event_loop())
    return _mangum_handler(event, context)
