"""Shipment domain model."""

from datetime import datetime
from pydantic import BaseModel, Field


class Shipment(BaseModel):
    """Represents a vaccine cold-chain shipment monitored by Frostwatch."""

    shipment_id: str = Field(..., min_length=1, description="Unique shipment identifier")
    vaccine_type: str = Field(..., min_length=1, description="Vaccine or shipment type label")
    min_temp: float = Field(..., description="Configured minimum storage temperature in Celsius")
    max_temp: float = Field(..., description="Configured maximum storage temperature in Celsius")
    status: str = Field(..., description="Current operational delivery status")
    eta: datetime = Field(..., description="Estimated time of arrival in UTC")
    destination: str = Field(..., min_length=1, description="Destination healthcare facility")
    created_at: datetime = Field(..., description="Record creation timestamp in UTC")
    active_replay_id: str | None = Field(
        default=None, description="Identifier of the currently active telemetry replay/session"
    )
    delay_minutes: int = Field(default=0, ge=0, description="Reported transport delay in minutes")
    is_simulated: bool = Field(
        default=True, description="Explicit indicator that current shipment telemetry is simulated"
    )
    storage_range_note: str = Field(
        default=(
            "2–8°C is configured for this illustrative shipment only. "
            "Actual vaccine storage requirements and freeze sensitivity are product-specific."
        ),
        description="Clinical disclaimer regarding product-specific storage requirements",
    )
