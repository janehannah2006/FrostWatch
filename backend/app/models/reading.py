"""Temperature reading domain model."""

from datetime import datetime
from pydantic import BaseModel, Field


class Reading(BaseModel):
    """Represents a single payload and ambient temperature observation."""

    reading_id: str = Field(..., min_length=1, description="Unique reading identifier")
    shipment_id: str = Field(..., min_length=1, description="Associated shipment ID")
    replay_id: str = Field(..., min_length=1, description="Associated scenario replay/session ID")
    timestamp: datetime = Field(..., description="Timezone-aware UTC observation timestamp")
    elapsed_minutes: int = Field(..., ge=0, description="Elapsed scenario minutes for this reading")
    temp_c: float = Field(..., description="Observed payload temperature in Celsius")
    ambient_c: float = Field(..., description="Observed ambient temperature in Celsius")
    reading_source: str = Field(
        ..., min_length=1, description="Source metadata explicitly noting simulated vs HARDWARE origin"
    )
    sensor_id: str | None = Field(
        default=None, description="Physical sensor identifier (e.g., ESP32-DS18B20-01) when HARDWARE sourced"
    )
